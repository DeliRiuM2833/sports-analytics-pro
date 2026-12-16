"""Actualiza la jornada y el contexto de tenis desde ESPN (ATP y WTA).

Primera fase de la sección de tenis (maqueta aprobada por Jesus el
2026-12-15): partidos de singles del torneo en curso y del siguiente,
torneo, ronda, cancha, hora de inicio, marcador por sets y ranking
(top 150) cruzado por id ESPN. ESPN no trae la superficie: sale de una
tabla propia torneo -> superficie y un torneo desconocido queda como
«sin confirmar», nunca adivinado. La foto del jugador solo viene en el
payload de rankings (cobertura parcial verificada el 2026-12-15:
50/150 ATP y 31/150 WTA); sin foto, la página muestra iniciales.
"""
import argparse
import datetime as dt
import json
import re
import unicodedata
from pathlib import Path
from zoneinfo import ZoneInfo
from urllib.request import Request, urlopen

TOURS = ('atp', 'wta')
API = 'https://site.api.espn.com/apis/site/v2/sports/tennis'
HEADSHOT = re.compile(
    r'https://a\.espncdn\.com/i/headshots/tennis/players/full/[0-9]+\.png')
FLAG = re.compile(
    r'https://a\.espncdn\.com/i/teamlogos/countries/500/[a-z]+\.png')

# Tabla propia torneo -> (superficie, indoor). Solo torneos cuya
# superficie es pública y estable; lo demás queda sin confirmar.
SURFACES = {
    'australian open': ('dura', False),
    'roland garros': ('arcilla', False),
    'french open': ('arcilla', False),
    'wimbledon': ('grama', False),
    'us open': ('dura', False),
    'indian wells': ('dura', False),
    'miami open': ('dura', False),
    'monte-carlo': ('arcilla', False),
    'monte carlo': ('arcilla', False),
    'madrid open': ('arcilla', False),
    'italian open': ('arcilla', False),
    'canadian open': ('dura', False),
    'cincinnati open': ('dura', False),
    'shanghai masters': ('dura', False),
    'paris masters': ('dura', True),
    'atp finals': ('dura', True),
    'wta finals': ('dura', True),
    'brisbane international': ('dura', False),
    'asb classic': ('dura', False),
    'hong kong tennis open': ('dura', False),
    'canberra international': ('dura', False),
    # WTA 125; dura bajo techo según la ficha oficial WTA del torneo
    # (verificado el 2026-12-16).
    'open bls de limoges': ('dura', True),
}

ROUNDS = {
    'Final': 'Final',
    'Semifinal': 'Semifinal',
    'Quarterfinal': 'Cuartos de final',
    'Round of 16': 'Octavos de final',
    'Round of 32': 'Dieciseisavos de final',
    'Round 1': 'Primera ronda',
    'Round 2': 'Segunda ronda',
    'Round 3': 'Tercera ronda',
    'Round 4': 'Cuarta ronda',
    'Group Stage': 'Fase de grupos',
    'Qualifying Final': 'Final de clasificación',
    'Qualifying Round 1': 'Clasificación, primera ronda',
    'Qualifying Round 2': 'Clasificación, segunda ronda',
    'Qualifying Round 3': 'Clasificación, tercera ronda',
}


def read(path):
    req = Request(API + path, headers={
        'User-Agent': 'Mozilla/5.0', 'Accept': 'application/json'})
    with urlopen(req, timeout=20) as response:
        return json.load(response)


def _plain(text):
    text = unicodedata.normalize('NFKD', text or '')
    return ''.join(c for c in text if not unicodedata.combining(c)).lower()


def surface_for(name):
    plain = _plain(name)
    for key, (surface, indoor) in SURFACES.items():
        if key in plain:
            return {'type': surface, 'indoor': indoor,
                    'source': 'tabla propia'}
    return None


def rankings(payload):
    """Mapa id ESPN -> ranking. Solo top 150; sin fecha en la fuente."""
    out = {}
    for group in payload.get('rankings') or []:
        for row in group.get('ranks') or []:
            athlete = row.get('athlete') or {}
            pid = str(athlete.get('id') or '')
            if not pid or not isinstance(row.get('current'), int):
                continue
            headshot = athlete.get('headshot') or ''
            out[pid] = {
                'rank': row['current'],
                'points': row.get('points'),
                'trend': row.get('trend'),
                'photo': headshot if HEADSHOT.fullmatch(headshot) else None,
                'age': athlete.get('age'),
                'country': athlete.get('citizenshipCountry'),
            }
    return out


def player(competitor, ranks):
    athlete = competitor.get('athlete') or {}
    pid = str(competitor.get('id') or '')
    if not pid or not athlete.get('displayName'):
        raise ValueError('Competidor sin id o sin nombre')
    flag = athlete.get('flag') or {}
    flag_url = flag.get('href') or ''
    rank = ranks.get(pid)
    seed = (competitor.get('curatedRank') or {}).get('current')
    sets = []
    for line in competitor.get('linescores') or []:
        value = line.get('value')
        sets.append({
            'games': int(value) if isinstance(value, (int, float)) else None,
            'tiebreak': line.get('tiebreak'),
            'won': line.get('winner') is True,
        })
    return {
        'id': pid,
        'name': athlete['displayName'],
        'short_name': athlete.get('shortName') or athlete['displayName'],
        'country': (rank or {}).get('country') or flag.get('alt'),
        'flag': flag_url if FLAG.fullmatch(flag_url) else None,
        'seed': seed if isinstance(seed, int) else None,
        'ranking': rank['rank'] if rank else None,
        'ranking_points': rank['points'] if rank else None,
        'photo': rank['photo'] if rank else None,
        'age': rank['age'] if rank else None,
        'winner': competitor.get('winner') is True,
        'sets': sets,
    }


def normalize_match(comp, tournament, ranks):
    competitors = comp.get('competitors') or []
    if len(competitors) != 2:
        raise ValueError('Partido sin dos competidores')
    # ESPN marca home/away aunque en tenis no haya local: se conserva
    # el orden home primero solo para un orden estable en la página.
    competitors = sorted(
        competitors, key=lambda c: 0 if c.get('homeAway') == 'home' else 1)
    players = [player(c, ranks) for c in competitors]
    if players[0]['id'] == players[1]['id']:
        raise ValueError('Jugadores duplicados')
    status = (comp.get('status') or {}).get('type') or {}
    name = status.get('name') or ''
    state = status.get('state')
    if state not in ('pre', 'in', 'post'):
        state = 'pre'
    start = comp.get('startDate') or comp.get('date')
    moment = dt.datetime.fromisoformat(str(start).replace('Z', '+00:00'))
    if moment.tzinfo is None:
        raise ValueError('Falta zona horaria')
    round_en = (comp.get('round') or {}).get('displayName') or ''
    venue = comp.get('venue') or {}
    periods = ((comp.get('format') or {}).get('regulation') or {}).get('periods')
    return {
        'id': str(comp['id']),
        'tournament_id': tournament['id'],
        'start': moment.astimezone(dt.timezone.utc).isoformat(),
        'time_valid': comp.get('timeValid') is not False,
        'state': state,
        'complete': state == 'post' and status.get('completed') is True,
        'status': status.get('detail') or status.get('description') or '',
        'retired': 'RETIRED' in name or 'WALKOVER' in name,
        'round': ROUNDS.get(round_en, round_en),
        'round_en': round_en,
        'court': venue.get('court'),
        'venue': venue.get('fullName'),
        'best_of': periods if isinstance(periods, int) else None,
        'players': players,
    }


def normalize_tournament(event):
    venue = event.get('venue') or {}
    return {
        'id': str(event['id']),
        'name': event.get('name') or '',
        'start': event.get('date'),
        'end': event.get('endDate'),
        'venue': venue.get('displayName'),
        'major': event.get('major') is True,
        'surface': surface_for(event.get('name')),
    }


def collect_tour(tour, as_of, fetch=read):
    ranks = rankings(fetch(f'/{tour}/rankings'))
    if len(ranks) < 100:
        raise ValueError(f'{tour}: ranking incompleto ({len(ranks)})')
    tournaments = {}
    matches = {}
    doubles = set()
    tbd = set()
    partial = 0
    # Torneo en curso y las tres semanas siguientes, para que la
    # jornada no quede vacía entre torneos ni en temporada baja.
    # Duplicados se fusionan por id.
    for offset in (0, 7, 14, 21):
        day = as_of + dt.timedelta(days=offset)
        payload = fetch(f'/{tour}/scoreboard?dates={day:%Y%m%d}')
        if 'events' not in payload:
            raise ValueError(f'{tour}: scoreboard sin events')
        for event in payload['events']:
            tournament = normalize_tournament(event)
            tournaments[tournament['id']] = tournament
            for grouping in event.get('groupings') or []:
                label = (grouping.get('grouping') or {}).get('displayName') or ''
                for comp in grouping.get('competitions') or []:
                    if 'Singles' not in label:
                        doubles.add(str(comp.get('id')))
                        continue
                    # Cuadros futuros sin sortear: ESPN los rellena con
                    # competidores TBD; no son partidos de la jornada.
                    if any((c.get('athlete') or {}).get('displayName') == 'TBD'
                           or str(c.get('id', '')).startswith('-')
                           for c in comp.get('competitors') or []):
                        tbd.add(str(comp.get('id')))
                        continue
                    try:
                        match = normalize_match(comp, tournament, ranks)
                    except (KeyError, TypeError, ValueError):
                        partial += 1
                        continue
                    matches[match['id']] = match
    ordered = sorted(matches.values(), key=lambda m: (m['start'], m['id']))
    return {
        'source_ok': True,
        'tournaments': [tournaments[k] for k in sorted(tournaments)],
        'matches': ordered,
        'rankings_count': len(ranks),
        'coverage': {
            'singles': len(ordered),
            'doubles_excluded': len(doubles),
            'tbd_excluded': len(tbd),
            'partial_skipped': partial,
            'with_ranking': sum(
                1 for m in ordered for p in m['players']
                if p['ranking'] is not None),
            'players_total': 2 * len(ordered),
            'with_photo': sum(
                1 for m in ordered for p in m['players'] if p['photo']),
        },
    }


def collect(as_of, fetch=read):
    return {
        'schema_version': 1,
        'source': 'ESPN',
        'date': as_of.isoformat(),
        'updated_at': dt.datetime.now(dt.timezone.utc).isoformat(),
        'tours': {tour: collect_tour(tour, as_of, fetch) for tour in TOURS},
    }


def verify(data):
    if data.get('schema_version') != 1 or set(data.get('tours', {})) != set(TOURS):
        raise ValueError('La captura no contiene ATP y WTA.')
    if not isinstance(data.get('updated_at'), str):
        raise ValueError('Falta la fecha de actualización.')
    report = []
    for tour in TOURS:
        block = data['tours'][tour]
        if not block.get('source_ok') or block.get('rankings_count', 0) < 100:
            raise ValueError(f'{tour}: fuente o ranking incompleto.')
        matches = block['matches']
        if len({m['id'] for m in matches}) != len(matches):
            raise ValueError(f'{tour}: partidos duplicados.')
        known = {t['id'] for t in block['tournaments']}
        for match in matches:
            if match['tournament_id'] not in known:
                raise ValueError(f'{tour}: torneo desconocido en un partido.')
            if match['players'][0]['id'] == match['players'][1]['id']:
                raise ValueError(f'{tour}: jugadores duplicados.')
            moment = dt.datetime.fromisoformat(match['start'])
            if moment.tzinfo is None:
                raise ValueError(f'{tour}: falta zona horaria.')
            for p in match['players']:
                if p['photo'] and not HEADSHOT.fullmatch(p['photo']):
                    raise ValueError(f'{tour}: foto fuera del patrón ESPN.')
        report.append((tour, len(block['tournaments']), len(matches),
                       block['coverage']['with_ranking'],
                       block['coverage']['with_photo']))
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--date', type=dt.date.fromisoformat)
    parser.add_argument('--verify', type=Path,
                        help='Validar una captura existente sin consultar la fuente')
    parser.add_argument('--output', type=Path,
                        default=Path('data/tenis/context.json'))
    args = parser.parse_args()
    if args.verify:
        report = verify(json.loads(args.verify.read_text(encoding='utf8')))
        print('| Rama | Torneos | Partidos singles | Con ranking | Con foto |')
        print('| --- | ---: | ---: | ---: | ---: |')
        for row in report:
            print('| ' + ' | '.join(map(str, row)) + ' |')
        return
    date = args.date or dt.datetime.now(ZoneInfo('America/Caracas')).date()
    result = collect(date)
    try:
        verify(result)
    except ValueError as error:
        raise SystemExit(f'No se reemplaza la captura: {error}') from error
    args.output.parent.mkdir(parents=True, exist_ok=True)
    tmp = args.output.with_suffix('.tmp')
    tmp.write_text(json.dumps(result, ensure_ascii=False,
                              separators=(',', ':')) + '\n', encoding='utf8')
    tmp.replace(args.output)
    for tour in TOURS:
        block = result['tours'][tour]
        print(tour, len(block['tournaments']), len(block['matches']),
              block['coverage'])


if __name__ == '__main__':
    main()
