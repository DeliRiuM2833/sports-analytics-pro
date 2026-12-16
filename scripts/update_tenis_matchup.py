"""Cara a cara histórico de tenis (fase 3).

Historia desde el archivo de Jeff Sackmann (espejo
Aneeshers/tennis-sackmann-archive, snapshot de junio de 2026, licencia
CC BY-NC-SA 4.0: atribución visible, uso no comercial y derivados con
la misma licencia) más lo reciente de TennisMyLife (año en curso y
anterior + torneos en curso, como en la fase 2). En el repo público se
guardan SOLO agregados derivados por pareja en
``data/tenis/matchup-{atp,wta}.json`` —serie total y por superficie y últimos 3
cruces con fecha, torneo, ronda y marcador—, nunca la base cruda.

Solo se guardan parejas donde ambos jugadores aparecen en TennisMyLife
en la temporada en curso o la anterior (jugadores actuales); el
archivo se lee desde START_YEAR, así que un cruce anterior a ese año
no aparece y la página lo declara. La fecha de cada partido es la de
INICIO de su torneo en ambas fuentes. Los W/O se excluyen; RET/DEF
cuentan con su marcador parcial. Duplicados entre archivo y
TennisMyLife se fusionan por (torneo, nº de partido, ganador,
perdedor).
"""
import argparse
import csv
import datetime as dt
import io
import json
import sys
from pathlib import Path
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
from update_tenis_performance import (  # noqa: E402
    MANIFEST_URL, ROUNDS, SURFACES, clean_score, file_names,
    normalize_name,
)

TOURS = ('atp', 'wta')
START_YEAR = 2005
ARCHIVE_BASE = ('https://raw.githubusercontent.com/Aneeshers/'
                'tennis-sackmann-archive/main')
SURFACE_KEYS = ('dura', 'arcilla', 'grama')
LAST_MEETINGS = 3


def archive_url(tour, year):
    return f'{ARCHIVE_BASE}/{tour}/{tour}_matches_{year}.csv'


def _date(value):
    try:
        return dt.datetime.strptime(str(value).strip(), '%Y%m%d').date()
    except (TypeError, ValueError):
        return None


def parse_meeting(row):
    """Fila CSV (Sackmann o TennisMyLife) -> cruce, o None si no sirve."""
    score = str(row.get('score') or '').strip()
    if 'W/O' in score:
        return None
    date = _date(row.get('tourney_date'))
    winner = str(row.get('winner_name') or '').strip()
    loser = str(row.get('loser_name') or '').strip()
    if not date or not winner or not loser:
        return None
    try:
        match_num = int(float(row.get('match_num')))
    except (TypeError, ValueError):
        match_num = 0
    return {
        'tourney_id': str(row.get('tourney_id') or ''),
        'tournament': str(row.get('tourney_name') or '').strip(),
        'surface': SURFACES.get(str(row.get('surface') or '').strip()),
        'date': date,
        'match_num': match_num,
        'score': clean_score(score),
        'round': ROUNDS.get(str(row.get('round') or '').strip(),
                            str(row.get('round') or '').strip()),
        'winner': winner,
        'loser': loser,
    }


def dedupe_meetings(meetings):
    by_key = {}
    for meeting in meetings:
        key = (meeting['tourney_id'], meeting['match_num'],
               normalize_name(meeting['winner']),
               normalize_name(meeting['loser']))
        # Sin tourney_id fiable, la fecha+torneo evita fusionar cruces
        # distintos del mismo par en años distintos.
        if not meeting['tourney_id']:
            key = (meeting['date'].isoformat(), meeting['tournament'],
                   key[2], key[3])
        current = by_key.get(key)
        if current is None or len(meeting['score']) > len(current['score']):
            by_key[key] = meeting
    ordered = sorted(by_key.values(),
                     key=lambda m: (m['date'], m['tourney_id'],
                                    m['match_num']))
    # Archivo y TennisMyLife fechan el mismo torneo con días distintos
    # y nombres de torneo distintos («Monte Carlo» vs «Monte Carlo
    # Masters»): mismo ganador, perdedor, marcador y ronda dentro de
    # 21 días es el mismo cruce, no dos.
    kept, seen = [], {}
    for meeting in ordered:
        fuzzy = (normalize_name(meeting['winner']),
                 normalize_name(meeting['loser']),
                 meeting['score'], meeting['round'])
        previous = seen.get(fuzzy)
        if (meeting['score'] and previous is not None
                and (meeting['date'] - previous).days <= 21):
            continue
        seen[fuzzy] = meeting['date']
        kept.append(meeting)
    return kept


def pair_key(key_a, key_b):
    return '|'.join(sorted((key_a, key_b)))


def aggregate_pairs(meetings, current_keys):
    """Cruces -> {clave_pareja: serie} solo entre jugadores actuales."""
    pairs = {}
    for meeting in meetings:
        wkey = normalize_name(meeting['winner'])
        lkey = normalize_name(meeting['loser'])
        if wkey not in current_keys or lkey not in current_keys:
            continue
        key = pair_key(wkey, lkey)
        first, second = key.split('|')
        pair = pairs.setdefault(key, {
            'w': [0, 0],
            's': {surface: [0, 0] for surface in SURFACE_KEYS},
            'last': [],
        })
        winner_side = 0 if wkey == first else 1
        pair['w'][winner_side] += 1
        if meeting['surface'] in pair['s']:
            pair['s'][meeting['surface']][winner_side] += 1
        pair['last'].append({
            'd': meeting['date'].isoformat(),
            't': meeting['tournament'],
            's': meeting['surface'],
            'r': meeting['round'],
            'w': winner_side,
            'sc': meeting['score'],
        })
    for pair in pairs.values():
        pair['last'] = pair['last'][-LAST_MEETINGS:][::-1]
        pair['s'] = {s: rec for s, rec in pair['s'].items()
                     if rec[0] + rec[1] > 0}
    return pairs


def _fetch(url):
    req = Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    with urlopen(req, timeout=60) as response:
        return response.read().decode('utf-8-sig')


def _rows(fetch, url):
    return list(csv.DictReader(io.StringIO(fetch(url))))


def collect_tour(tour, season, manifest, fetch=_fetch,
                 start_year=START_YEAR, min_pairs=200):
    # Reciente (TennisMyLife): define jugadores actuales y suma los
    # cruces posteriores al techo del archivo Sackmann.
    by_name = {f.get('name'): f for f in manifest}
    recent, current = [], {}
    for name in file_names(tour, season):
        info = by_name.get(name)
        if not info or not info.get('url'):
            raise ValueError(f'{tour}: falta {name} en el manifiesto')
        for row in _rows(fetch, info['url']):
            meeting = parse_meeting(row)
            if meeting is None:
                continue
            recent.append(meeting)
            for display in (meeting['winner'], meeting['loser']):
                current[normalize_name(display)] = display
    # Historia (archivo Sackmann). Un año que falta en el espejo se
    # salta y se cuenta; si faltan demasiados, no se reemplaza.
    archive, missing_years = [], []
    for year in range(start_year, season + 1):
        try:
            rows = _rows(fetch, archive_url(tour, year))
        except Exception:
            missing_years.append(year)
            continue
        for row in rows:
            meeting = parse_meeting(row)
            if meeting is not None:
                archive.append(meeting)
    if len(missing_years) > 2 or not archive:
        raise ValueError(
            f'{tour}: archivo Sackmann incompleto {missing_years}')
    meetings = dedupe_meetings(archive + recent)
    pairs = aggregate_pairs(meetings, set(current))
    if len(pairs) < min_pairs:
        raise ValueError(
            f'{tour}: solo {len(pairs)} parejas; no se reemplaza')
    return {
        'archive_from': start_year,
        'archive_through': max(m['date'] for m in archive).isoformat(),
        'source_through': max(m['date'] for m in meetings).isoformat(),
        'coverage': {
            'players': len(current),
            'pairs': len(pairs),
            'meetings': sum(p['w'][0] + p['w'][1] for p in pairs.values()),
            'archive_meetings': len(archive),
            'recent_meetings': len(recent),
            'missing_years': missing_years,
        },
        'players': current,
        'pairs': pairs,
    }


def collect(season, fetch=_fetch, start_year=START_YEAR, min_pairs=200):
    manifest = json.loads(fetch(MANIFEST_URL)).get('files') or []
    if not manifest:
        raise ValueError('Manifiesto de TennisMyLife vacío')
    return {
        'schema_version': 1,
        'source': 'Archivo Jeff Sackmann + TennisMyLife',
        'attribution': (
            'Cara a cara derivado del archivo de Jeff Sackmann '
            '(espejo Aneeshers/tennis-sackmann-archive), licencia '
            'CC BY-NC-SA 4.0, y de TennisMyLife '
            '(stats.tennismylife.org), uso personal no comercial. '
            'Solo agregados derivados; no se publica la base cruda.'),
        'season': season,
        'updated_at': dt.datetime.now(dt.timezone.utc).isoformat(),
        'tours': {tour: collect_tour(tour, season, manifest, fetch,
                                     start_year, min_pairs)
                  for tour in TOURS},
    }


def verify(data):
    if data.get('schema_version') != 1 or set(data.get('tours', {})) != set(TOURS):
        raise ValueError('La captura no contiene ATP y WTA.')
    if 'CC BY-NC-SA' not in str(data.get('attribution') or ''):
        raise ValueError('Falta la atribución CC BY-NC-SA.')
    report = []
    for tour in TOURS:
        block = data['tours'][tour]
        players = block.get('players') or {}
        pairs = block.get('pairs') or {}
        coverage = block.get('coverage') or {}
        if coverage.get('pairs') != len(pairs) or not pairs:
            raise ValueError(f'{tour}: conteo de parejas no cuadra.')
        if coverage.get('players') != len(players) or not players:
            raise ValueError(f'{tour}: conteo de jugadores no cuadra.')
        for field in ('archive_through', 'source_through'):
            dt.date.fromisoformat(block[field])
        for key, display in players.items():
            if normalize_name(display) != key:
                raise ValueError(f'{tour}: clave no normalizada ({key}).')
        meetings = 0
        for key, pair in pairs.items():
            first, _, second = key.partition('|')
            if key != pair_key(first, second):
                raise ValueError(f'{tour}: clave de pareja inválida.')
            if first not in players or second not in players:
                raise ValueError(f'{tour}: pareja con jugador desconocido.')
            total = pair['w'][0] + pair['w'][1]
            if total < 1:
                raise ValueError(f'{tour}: pareja sin cruces.')
            meetings += total
            surface_total = sum(r[0] + r[1] for r in pair['s'].values())
            if surface_total > total:
                raise ValueError(f'{tour}: superficies superan el total.')
            if len(pair['last']) > LAST_MEETINGS:
                raise ValueError(f'{tour}: demasiados últimos cruces.')
            for meeting in pair['last']:
                dt.date.fromisoformat(meeting['d'])
                if meeting['w'] not in (0, 1):
                    raise ValueError(f'{tour}: ganador inválido.')
        if coverage.get('meetings') != meetings:
            raise ValueError(f'{tour}: conteo de cruces no cuadra.')
        report.append((tour, len(players), len(pairs), meetings,
                       block['archive_through'], block['source_through']))
    return report


def split_tours(data):
    """Captura completa -> {rama: documento publicable por rama}."""
    return {tour: {
        'schema_version': data['schema_version'],
        'source': data['source'],
        'attribution': data['attribution'],
        'season': data['season'],
        'updated_at': data['updated_at'],
        'tour': tour,
        **data['tours'][tour],
    } for tour in TOURS}


def verify_path(path):
    """Verifica un directorio con matchup-{atp,wta}.json o un archivo."""
    path = Path(path)
    if path.is_dir():
        docs = {}
        for tour in TOURS:
            file = path / f'matchup-{tour}.json'
            if not file.exists():
                raise ValueError(f'Falta {file.name}.')
            docs[tour] = json.loads(file.read_text(encoding='utf8'))
        combined = {
            'schema_version': docs['atp'].get('schema_version'),
            'attribution': docs['atp'].get('attribution'),
            'tours': {tour: {k: v for k, v in docs[tour].items()
                             if k not in ('schema_version', 'source',
                                          'attribution', 'season',
                                          'updated_at', 'tour')}
                      for tour in TOURS},
        }
        for tour in TOURS:
            if docs[tour].get('tour') != tour:
                raise ValueError(f'{tour}: documento de otra rama.')
        return verify(combined)
    return verify(json.loads(path.read_text(encoding='utf8')))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--verify', type=Path,
                        help='Validar una captura existente sin red '
                             '(directorio con matchup-{atp,wta}.json)')
    parser.add_argument('--output-dir', type=Path,
                        default=Path('data/tenis'))
    args = parser.parse_args()
    if args.verify:
        report = verify_path(args.verify)
        print('| Rama | Jugadores | Parejas | Cruces | Archivo hasta* '
              '| Datos hasta* |')
        print('| --- | ---: | ---: | ---: | --- | --- |')
        for tour, players, pairs, meetings, archive, through in report:
            print(f'| {tour} | {players} | {pairs} | {meetings} '
                  f'| {archive} | {through} |')
        print('* Fecha de inicio del último torneo con cruces.')
        return
    season = dt.datetime.now(ZoneInfo('America/Caracas')).year
    result = collect(season)
    try:
        verify(result)
    except ValueError as error:
        raise SystemExit(f'No se reemplaza la captura: {error}') from error
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for tour, doc in split_tours(result).items():
        target = args.output_dir / f'matchup-{tour}.json'
        tmp = target.with_suffix('.tmp')
        tmp.write_text(json.dumps(doc, ensure_ascii=False,
                                  separators=(',', ':')) + '\n',
                       encoding='utf8')
        tmp.replace(target)
        block = result['tours'][tour]
        print(tour, block['coverage'], 'archivo hasta',
              block['archive_through'], 'datos hasta',
              block['source_through'])


if __name__ == '__main__':
    main()
