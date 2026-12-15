"""Update a standalone, read-only football preview from ESPN's scoreboards."""
import argparse
import datetime as dt
import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from zoneinfo import ZoneInfo
from urllib.request import Request, urlopen

CODES = ('eng.1','esp.1','ita.1','ger.1','fra.1','uefa.champions',
         'uefa.europa','uefa.europa.conf','usa.1')
# Official UEFA 2026/27 league-stage dates. ESPN's date index may omit
# historic cup matchdays; request these as candidates, never invent matches.
UEFA_LEAGUE_DAYS = {
    'uefa.champions': '2026-09-08 2026-09-09 2026-09-10 2026-10-13 2026-10-14 2026-10-20 2026-10-21 2026-11-03 2026-11-04 2026-11-24 2026-11-25 2026-12-08 2026-12-09 2027-01-19 2027-01-20 2027-01-27'.split(),
    'uefa.europa': '2026-09-16 2026-09-17 2026-10-15 2026-10-22 2026-11-05 2026-11-26 2026-12-10 2027-01-21 2027-01-28'.split(),
    'uefa.europa.conf': '2026-10-15 2026-10-22 2026-11-05 2026-11-26 2026-12-10 2026-12-17'.split(),
}
API = 'https://site.api.espn.com/apis'
CREST = re.compile(r'https://a\.espncdn\.com/i/teamlogos/soccer/500/[0-9]+\.png')
def read(path):
    req = Request(API + path, headers={'User-Agent':'Mozilla/5.0','Accept':'application/json'})
    with urlopen(req, timeout=12) as response:
        return json.load(response)

def team(t):
    logos = t.get('logos') or [{}]
    url = t.get('logo') or logos[0].get('href') or ''
    return {'id':str(t['id']), 'name':t.get('shortDisplayName') or t['displayName'],
            'abbr':t.get('abbreviation') or '', 'crest':url if CREST.fullmatch(url) else None}

def normalize(e):
    c = e['competitions'][0]
    sides = {p['homeAway']:p for p in c['competitors']}
    if set(sides) != {'home','away'}: raise ValueError('Invalid competitors')
    typ = c['status']['type']
    state = 'cancelled' if any(word in typ['name'] for word in ('POSTPON','CANCEL','ABANDON','SUSPEND')) else typ['state']
    def side(which):
        p = sides[which]
        v = p.get('score')
        agg = p.get('aggregateScore')
        return dict(team(p['team']),
                    score=int(v) if state in ('post','in') and str(v).isdigit() else None,
                    aggregate=int(agg) if agg is not None and str(agg).isdigit() else None)
    return {'id':str(e['id']), 'start':c['date'], 'timeValid':c.get('timeValid') is not False,
            'state':state, 'complete':state=='post' and typ.get('completed') is True,
            'phase':c.get('altGameNote',''), 'venue':c.get('venue',{}).get('fullName'),
            'neutral':c.get('neutralSite') is True,
            'dateTBD':c.get('dateTBD') is True,
            'notes':[n['headline'] for n in c.get('notes',[]) if n.get('headline')],
            'home':side('home'), 'away':side('away')}

def groups(node):
    entries = node.get('standings',{}).get('entries',[])
    if entries:
        rows=[]
        for e in entries:
            stats={s['name']:s.get('value') for s in e.get('stats',[])}
            # ESPN nombra los empates «ties» y los goles pointsFor/Against.
            # Si una competición no trae algún campo queda None y la página
            # lo muestra como no disponible, sin inventarlo.
            rows.append(dict(team(e['team']), rank=stats.get('rank') or len(rows)+1,
                             points=stats.get('points'), played=stats.get('gamesPlayed'),
                             won=stats.get('wins'),
                             drawn=stats.get('ties', stats.get('draws')),
                             lost=stats.get('losses'),
                             gf=stats.get('pointsFor', stats.get('goalsFor')),
                             ga=stats.get('pointsAgainst', stats.get('goalsAgainst')),
                             gd=stats.get('pointDifferential')))
        yield {'name':node.get('name','') or 'Clasificación','rows':rows}
    for child in node.get('children',[]): yield from groups(child)

def attempt(params):
    code, day, table = params
    try:
        base=f'/site/v2/sports/soccer/{code}/scoreboard'
        if table: return code,day,'table',list(groups(read(f'/v2/sports/soccer/{code}/standings')))
        d=read(base+('?dates='+day.replace('-','') if day else ''))
        if 'events' not in d: raise ValueError('Missing events')
        games=[]
        incomplete=False
        for event in d['events']:
            if not event.get('competitions'): continue
            try: games.append(normalize(event))
            except (KeyError,IndexError,TypeError,ValueError): incomplete=True
        cal=(d.get('leagues') or [{}])[0].get('calendar') or []
        return code,day,('partial' if incomplete else 'score'), (games,[v[:10] for v in cal if isinstance(v,str)])
    except (OSError,ValueError,TypeError,KeyError,IndexError):
        return code,day,'error',None

def collect(as_of, codes):
    out={c:{'games':[], 'standings':[], 'failed_days':[], 'fetched_days':[], 'source_ok':False,'table_ok':False} for c in codes}
    seen={c:{} for c in codes}
    def put(code,games):
        for game in games: seen[code][game['id']]=game
    with ThreadPoolExecutor(max_workers=8) as pool:
        dates=[]
        for code,_,kind,payload in pool.map(attempt,[(c,None,False) for c in codes]):
            if kind not in ('score','partial'): continue
            out[code]['source_ok']=True
            games,cal=payload; put(code,games)
            cal=cal+UEFA_LEAGUE_DAYS.get(code,[])
            edges={as_of.isoformat(),(as_of+dt.timedelta(days=1)).isoformat()}
            after=sorted(set(v for v in cal if as_of.isoformat()<v<=(as_of+dt.timedelta(days=21)).isoformat()))[:6]
            before=sorted(set(v for v in cal if (as_of-dt.timedelta(days=100)).isoformat()<=v<as_of.isoformat()))[-14:]
            dates.extend((code,date,False) for date in sorted(set(before+after)|edges))
        for code,day,kind,payload in pool.map(attempt,[(c,None,True) for c in codes]+dates):
            if kind=='table':
                out[code]['standings']=payload
                out[code]['table_ok']=bool(payload)
            elif kind=='score':
                put(code,payload[0]); out[code]['fetched_days'].append(day)
            elif day:
                if kind=='partial': put(code,payload[0])
                out[code]['failed_days'].append(day)
    for c in codes: out[c]['games']=sorted(seen[c].values(),key=lambda g:(g['start'],g['id']))
    return {'schema_version':1, 'source':'ESPN', 'date':as_of.isoformat(),
            'updated_at':dt.datetime.now(dt.timezone.utc).isoformat(), 'competitions':out}

def verify(d, codes=CODES):
    if d.get('schema_version')!=1 or set(d.get('competitions',{}))!=set(codes):
        raise ValueError('La captura no contiene todas las competiciones solicitadas.')
    if not isinstance(d.get('updated_at'),str): raise ValueError('Falta la fecha de actualización.')
    report=[]
    for code in codes:
        c=d['competitions'][code]
        games=c['games']
        if not c['source_ok'] or not games or not c['standings']:
            raise ValueError(f'{code}: faltan calendario o clasificación.')
        if len({g['id'] for g in games}) != len(games): raise ValueError(f'{code}: partidos duplicados.')
        for g in games:
            if g['home']['id']==g['away']['id']: raise ValueError(f'{code}: equipos duplicados.')
            kickoff=dt.datetime.fromisoformat(g['start'])
            if kickoff.tzinfo is None: raise ValueError(f'{code}: falta zona horaria.')
        crest_total=sum(bool(g[side]['crest']) for g in games for side in ('home','away'))
        report.append((code,len(games),len(c['standings']),crest_total,len(c['failed_days'])))
    return report

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--date',type=dt.date.fromisoformat)
    p.add_argument('--verify',type=Path,help='Validar una captura existente sin consultar la fuente')
    p.add_argument('--output',type=Path,default=Path('data/futbol/context.json'))
    p.add_argument('--pilot',action='store_true',help='Premier League, Champions League y MLS')
    args=p.parse_args()
    codes=('eng.1','uefa.champions','usa.1') if args.pilot else CODES
    if args.verify:
        report=verify(json.loads(args.verify.read_text(encoding='utf8')),codes)
        print('| Competición | Partidos | Tablas | Referencias de escudo | Días con error |')
        print('| --- | ---: | ---: | ---: | ---: |')
        for row in report: print('| ' + ' | '.join(map(str,row)) + ' |')
        return
    date=args.date or dt.datetime.now(ZoneInfo('America/Caracas')).date()
    result=collect(date,codes)
    try:
        verify(result,codes)
    except ValueError as e:
        raise SystemExit(f'No se reemplaza la captura: {e}') from e
    args.output.parent.mkdir(parents=True,exist_ok=True)
    tmp=args.output.with_suffix('.tmp')
    tmp.write_text(json.dumps(result,ensure_ascii=False,separators=(',',':'))+'\n',encoding='utf8')
    tmp.replace(args.output)
    for code,c in result['competitions'].items(): print(code,len(c['games']),len(c['standings']),c['failed_days'])
if __name__=='__main__': main()
