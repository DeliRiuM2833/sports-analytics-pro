"""Official gamecenter fallback. Never feeds the model or replaces full sources."""
import json
import os
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1] / 'data/nhl'
URL = 'https://api-web.nhle.com/v1/gamecenter/{}/boxscore'
FINAL = {'OFF', 'FINAL'}
WINDOW = 5


def instant(value):
    dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if dt.utcoffset() is None:
        raise ValueError('timestamp without offset')
    return dt


def counter(value):
    if type(value) is not int or value < 0:
        raise ValueError('invalid counter')
    return value


def seconds(value):
    m, s = map(int, value.split(':'))
    if m < 0 or not 0 <= s < 60:
        raise ValueError('invalid TOI')
    return 60*m+s


def read_box(gid):
    with urlopen(Request(URL.format(gid), headers={'User-Agent': 'SportsAnalyticsPro/1.0',
                                                   'Accept': 'application/json'}), timeout=8) as res:
        raw = res.read(1_000_001)
    if len(raw) > 1_000_000:
        raise ValueError('oversized boxscore')
    return json.loads(raw)


def sample(box, gid, team, date, cutoff):
    if (str(box['id']) != gid or box['gameState'] not in FINAL
        or box['gameDate'] != date or instant(box['startTimeUTC']) >= cutoff
        or box['gameType'] != 2):
        raise ValueError('ineligible boxscore')
    sides = [s for s in ('awayTeam', 'homeTeam') if box[s]['id'] == team['id']
             and box[s]['abbrev'] == team['abbrev']]
    if len(sides) != 1:
        raise ValueError('wrong team')
    stats = box['playerByGameStats'][sides[0]]
    if not all(isinstance(stats.get(k), list) and stats[k] for k in ('forwards','defense','goalies')):
        raise ValueError('missing roster categories')
    seen = set()
    rows = []
    for pos, players in stats.items():
        if pos not in ('forwards', 'defense', 'goalies'):
            continue
        for p in players:
            pid = counter(p['playerId'])
            if pid in seen:
                raise ValueError('duplicate player')
            seen.add(pid)
            toi = seconds(p['toi'])
            if pos == 'goalies':
                fields = {k: counter(p[k]) for k in ('saves','shotsAgainst','goalsAgainst')}
                if fields['saves'] + fields['goalsAgainst'] != fields['shotsAgainst']:
                    raise ValueError('inconsistent goalie counters')
            else:
                fields = {k: counter(p[k]) for k in ('goals','assists','points','sog')}
                if fields['points'] != fields['goals'] + fields['assists']:
                    raise ValueError('inconsistent scoring')
            if not toi:
                if any(fields.values()):
                    raise ValueError('production without TOI')
                continue
            rows.append(dict(id=pid, name=p['name']['default'], seconds=toi,
                             goalie=pos == 'goalies', **fields))
    return rows


def build(schedule, context, fetch=read_box, clock=lambda: datetime.now(timezone.utc)):
    if (schedule['date'] != context['date'] or
        schedule['date'] != clock().astimezone(ZoneInfo('America/Caracas')).date().isoformat()):
        raise ValueError('stale or mismatched date')
    jobs = []
    for game in schedule['games']:
        target = str(game['id'])
        if game['gameType'] != 2 or instant(game['startTimeUTC']) <= clock():
            continue
        for side in ('away','home'):
            team = game[side+'Team']
            own = context['games'][target][side]
            form = own['form']
            history = form['recent_games'][:WINDOW]
            ids = [str(p['id']) for p in history]
            if (team['id'] != own['team_id'] or team['abbrev'] != own['abbrev']
                or str(form['reference_game_id']) != target
                or instant(form['reference_start_time_utc']) != instant(game['startTimeUTC'])
                or ids != list(map(str, form['game_ids'][:-(WINDOW+1):-1]))
                or len(set(ids)) != len(ids) or target in ids
                or any(len(i) != 10 or not i.isdigit() or i[:6] != target[:6] for i in ids)):
                raise ValueError('unverified recent schedule')
            jobs.append((game, side, team, history))
    def safe(gid):
        try:
            return fetch(gid)
        except (OSError, ValueError):
            return None
    ids = sorted({str(p['id']) for _,_,_,h in jobs for p in h})
    with ThreadPoolExecutor(max_workers=6) as pool:
        boxes = dict(zip(ids, pool.map(safe, ids)))
    finish = clock()
    games = {}
    for game, side, team, history in jobs:
        gid, cutoff = str(game['id']), instant(game['startTimeUTC'])
        if finish >= cutoff:
            continue
        totals, valid = {}, []
        for ref in history:
            i = str(ref['id'])
            if boxes[i] is None:
                continue
            try:
                rows = sample(boxes[i], i, team, ref['date'], cutoff)
            except (ValueError, TypeError, KeyError, AttributeError):
                continue
            valid.append(i)
            for row in rows:
                result = totals.setdefault(row['id'], {'name': row['name'], 'goalie': row['goalie'], 'games': 0})
                result['games'] += 1
                for k,v in row.items():
                    if k not in ('id','name','goalie'):
                        result[k] = result.get(k,0) + v
        pair = games.setdefault(gid, {'start':game['startTimeUTC']})
        pair[side] = {'team_id':team['id'], 'team':team['abbrev'], 'verified_games': valid,
                      'expected':len(history), 'players':list(totals.values())}
    return {'schema_version':1, 'source':'NHL Gamecenter boxscore', 'date':schedule['date'],
            'updated_at':finish.isoformat(), 'games':games}


def main():
    schedule, context = [json.loads((ROOT / (n+'.json')).read_text()) for n in ('schedule','context')]
    value = build(schedule, context)
    if not any(side.get('verified_games') for p in value['games'].values()
               for side in (p['away'],p['home'])):
        raise SystemExit('Sin fichas verificadas; no se reemplaza el respaldo.')
    out = ROOT / 'basic_backup.json'
    if out.exists():
        old = json.loads(out.read_text())
        if old.get('date') == value['date']:
            for gid, pair in old['games'].items():
                if gid not in value['games']:
                    if instant(pair['start']) <= instant(value['updated_at']):
                        value['games'][gid] = pair
                elif pair['start'] == value['games'][gid]['start']:
                    for side in ('away','home'):
                        previous, fresh = pair[side], value['games'][gid][side]
                        if previous['team_id'] == fresh['team_id'] and not set(previous['verified_games']) <= set(fresh['verified_games']):
                            value['games'][gid][side] = previous
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=ROOT, delete=False) as f:
        json.dump(value, f, ensure_ascii=False, separators=(',',':'),allow_nan=False)
    os.replace(f.name, out)
    print(value['date'], len(value['games']), 'partidos con respaldo prepartido')


if __name__ == '__main__':
    main()
