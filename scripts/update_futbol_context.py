"""Update a standalone, read-only football preview from ESPN's scoreboards."""
import argparse
import datetime as dt
import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import Request, urlopen

CODES = ('eng.1','esp.1','ita.1','ger.1','fra.1','uefa.champions',
         'uefa.europa','uefa.europa.conf','usa.1')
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
            rows.append(dict(team(e['team']), rank=stats.get('rank') or len(rows)+1,
                             points=stats.get('points'), played=stats.get('gamesPlayed'),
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
        for event in d['events']:
            if not event.get('competitions'): continue
            try: games.append(normalize(event))
            except (KeyError,IndexError,TypeError,ValueError): return code,day,'partial',games
        cal=(d.get('leagues') or [{}])[0].get('calendar') or []
        return code,day,'score', (games,[v[:10] for v in cal if isinstance(v,str)])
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
            if kind!='score': continue
            out[code]['source_ok']=True
            games,cal=payload; put(code,games)
            if as_of.isoformat() in cal: dates.append((code,as_of.isoformat(),False))
            after=sorted(set(v for v in cal if as_of.isoformat()<v<=(as_of+dt.timedelta(days=21)).isoformat()))[:6]
            before=sorted(set(v for v in cal if (as_of-dt.timedelta(days=80)).isoformat()<=v<as_of.isoformat()))[-14:]
            dates.extend((code,date,False) for date in before+after)
        for code,day,kind,payload in pool.map(attempt,[(c,None,True) for c in codes]+dates):
            if kind=='table':
                out[code]['standings']=payload
                out[code]['table_ok']=bool(payload)
            elif kind=='score':
                put(code,payload[0]); out[code]['fetched_days'].append(day)
            elif day:
                if kind=='partial': put(code,payload)
                out[code]['failed_days'].append(day)
    for c in codes: out[c]['games']=sorted(seen[c].values(),key=lambda g:(g['start'],g['id']))
    return {'schema_version':1, 'source':'ESPN', 'date':as_of.isoformat(),
            'updated_at':dt.datetime.now(dt.timezone.utc).isoformat(), 'competitions':out}

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--date',type=dt.date.fromisoformat,required=True)
    p.add_argument('--output',type=Path,default=Path('data/futbol/context.json'))
    p.add_argument('--pilot',action='store_true',help='Premier League, Champions League y MLS')
    args=p.parse_args()
    result=collect(args.date, ('eng.1','uefa.champions','usa.1') if args.pilot else CODES)
    if any(not v['source_ok'] or not v['games'] for v in result['competitions'].values()):
        raise SystemExit('No se reemplaza la captura: hay una competición sin partidos recuperados.')
    args.output.parent.mkdir(parents=True,exist_ok=True)
    tmp=args.output.with_suffix('.tmp')
    tmp.write_text(json.dumps(result,ensure_ascii=False,separators=(',',':'))+'\n',encoding='utf8')
    tmp.replace(args.output)
    for code,c in result['competitions'].items(): print(code,len(c['games']),len(c['standings']),c['failed_days'])
if __name__=='__main__': main()
