"""Modelo Elo de tenis en evaluación (fase 4).

Elo propio general y por superficie. Semilla: archivo de Jeff
Sackmann (espejo Aneeshers/tennis-sackmann-archive, snapshot de junio
de 2026, licencia CC BY-NC-SA 4.0: atribución visible, uso no
comercial y derivados con la misma licencia) desde START_YEAR, más lo
reciente de TennisMyLife (año en curso y anterior + torneos en curso,
como en las fases 2 y 3). En el repo público se guardan SOLO
agregados derivados (ratings por jugador actual) y el registro de
pronósticos en ``data/tenis/elo.json``, nunca la base cruda.

Reglas del modelo (tenis-elo-superficie-v1):
- Todo jugador parte en 1500. K = 32 en el Elo general y en el de
  cada superficie (dura, arcilla, grama) por separado.
- La fecha de cada partido es la de INICIO de su torneo en ambas
  fuentes, así que el orden dentro de un torneo es aproximado
  (ronda y nº de partido desempatan). Los W/O se excluyen; RET/DEF
  cuentan con el ganador registrado.
- Probabilidad: rating efectivo = Elo general + w * (Elo de la
  superficie - Elo general), con w = n_superficie / (n_superficie +
  12); sin superficie confirmada se usa solo el Elo general y se
  declara. p = 1 / (1 + 10 ** (-(efectivo_a - efectivo_b) / 400)).
- Solo se captura un pronóstico si ambos jugadores cruzan por nombre
  y tienen al menos MIN_MATCHES partidos en el historial; si no, se
  declara sin Elo suficiente y no se inventa una probabilidad.

Registro prospectivo, como los demás modelos: cada pronóstico se
captura antes del partido (margen de 15 minutos, horizonte de 3 días
desde la jornada ESPN guardada), queda inmutable en el registro
(append-only: una captura existente nunca se reescribe) y la
publicación en Git es su prueba de fecha. Se evalúa con Brier contra
dos referencias simples capturadas al mismo tiempo: la moneda
(50/50) y el favorito por ranking (p según raíz del ranking; sin
ranking de uno de los dos, esa referencia no existe para ese
partido). Sin recomendaciones ni centro de decisiones activo hasta
que le gane consistentemente a la referencia.
"""
import argparse
import csv
import datetime as dt
import io
import json
import math
from collections import Counter
from pathlib import Path
from statistics import fmean
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from update_tenis_matchup import (  # noqa: E402
    ARCHIVE_BASE, archive_url, dedupe_meetings, parse_meeting,
)
from update_tenis_performance import (  # noqa: E402
    MANIFEST_URL, SURFACE_KEYS, file_names, normalize_name,
)

TOURS = ('atp', 'wta')
MODEL = 'tenis-elo-superficie-v1'
START_YEAR = 2015
BASE_ELO = 1500.0
K = 32.0
SURFACE_SHRINK = 12.0
MIN_MATCHES = 20
MARGIN = dt.timedelta(minutes=15)
HORIZON = dt.timedelta(days=3)
CONTEXT_MAX_AGE = dt.timedelta(hours=36)
CARACAS = ZoneInfo('America/Caracas')


def expected(elo_a, elo_b):
    return 1.0 / (1.0 + 10.0 ** (-(elo_a - elo_b) / 400.0))


def effective_elo(player, surface):
    """Rating efectivo para la superficie (o general si no hay)."""
    general = player['elo']
    if surface not in SURFACE_KEYS:
        return general, None, 0
    block = player['surfaces'].get(surface)
    if not block or not block['matches']:
        return general, None, 0
    weight = block['matches'] / (block['matches'] + SURFACE_SHRINK)
    return (general + weight * (block['elo'] - general),
            block['elo'], block['matches'])


def ranking_reference(rank_a, rank_b):
    """Referencia simple: favorito por ranking (raíz del ranking)."""
    if not rank_a or not rank_b:
        return None
    root_a, root_b = math.sqrt(rank_a), math.sqrt(rank_b)
    p_a = root_b / (root_a + root_b)
    return [round(p_a, 6), round(1.0 - p_a, 6)]


def compute_ratings(meetings, current_keys):
    """Partidos ordenados -> ratings de jugadores actuales."""
    players = {}

    def entry(key, display):
        return players.setdefault(key, {
            'name': display, 'elo': BASE_ELO, 'matches': 0,
            'last': None,
            'surfaces': {s: {'elo': BASE_ELO, 'matches': 0}
                         for s in SURFACE_KEYS},
        })

    for meeting in meetings:
        wkey = normalize_name(meeting['winner'])
        lkey = normalize_name(meeting['loser'])
        if wkey == lkey:
            continue
        winner = entry(wkey, meeting['winner'])
        loser = entry(lkey, meeting['loser'])
        winner['name'] = meeting['winner']
        loser['name'] = meeting['loser']
        p_win = expected(winner['elo'], loser['elo'])
        winner['elo'] += K * (1.0 - p_win)
        loser['elo'] += K * (0.0 - (1.0 - p_win))
        winner['matches'] += 1
        loser['matches'] += 1
        surface = meeting['surface']
        if surface in SURFACE_KEYS:
            sw, sl = winner['surfaces'][surface], loser['surfaces'][surface]
            p_surf = expected(sw['elo'], sl['elo'])
            sw['elo'] += K * (1.0 - p_surf)
            sl['elo'] += K * (0.0 - (1.0 - p_surf))
            sw['matches'] += 1
            sl['matches'] += 1
        day = meeting['date'].isoformat()
        winner['last'] = loser['last'] = day
    current = {}
    for key in sorted(current_keys):
        player = players.get(key)
        if player is None:
            continue
        current[key] = {
            'name': player['name'],
            'elo': round(player['elo'], 1),
            'matches': player['matches'],
            'last': player['last'],
            'surfaces': {
                s: {'elo': round(b['elo'], 1), 'matches': b['matches']}
                for s, b in player['surfaces'].items() if b['matches']
            },
        }
    return current


def _fetch(url):
    req = Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    with urlopen(req, timeout=60) as response:
        return response.read().decode('utf-8-sig')


def _rows(fetch, url):
    return list(csv.DictReader(io.StringIO(fetch(url))))


def collect_tour(tour, season, manifest, fetch=_fetch,
                 start_year=START_YEAR, min_players=200):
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
    ratings = compute_ratings(meetings, set(current))
    if len(ratings) < min_players:
        raise ValueError(
            f'{tour}: solo {len(ratings)} jugadores con Elo; '
            'no se reemplaza')
    return {
        'archive_from': start_year,
        'archive_through': max(m['date'] for m in archive).isoformat(),
        'source_through': max(m['date'] for m in meetings).isoformat(),
        'coverage': {
            'players': len(ratings),
            'meetings': len(meetings),
            'archive_meetings': len(archive),
            'recent_meetings': len(recent),
            'missing_years': missing_years,
            'with_min_matches': sum(
                1 for p in ratings.values()
                if p['matches'] >= MIN_MATCHES),
        },
        'players': ratings,
    }


def collect_ratings(season, fetch=_fetch, start_year=START_YEAR,
                    min_players=200):
    manifest = json.loads(fetch(MANIFEST_URL)).get('files') or []
    if not manifest:
        raise ValueError('Manifiesto de TennisMyLife vacío')
    return {tour: collect_tour(tour, season, manifest, fetch,
                               start_year, min_players)
            for tour in TOURS}


def _moment(value):
    try:
        moment = dt.datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except (TypeError, ValueError):
        return None
    return moment.astimezone(dt.timezone.utc) if moment.tzinfo else None


def forecast_key(tour, match):
    start = _moment(match.get('start'))
    if not start or not str(match.get('id') or ''):
        return None
    return f"{tour}:{match['id']}:{int(start.timestamp())}"


def resolve_player(players, name):
    """Cruce por nombre normalizado, con respaldo por tokens único."""
    key = normalize_name(name)
    if key in players:
        return key, players[key]
    tokens = ' '.join(sorted(key.split()))
    matches = [k for k in players
               if ' '.join(sorted(k.split())) == tokens]
    if len(matches) == 1:
        return matches[0], players[matches[0]]
    return None, None


def predict(tour, match, tournament, ratings):
    """Captura de un partido o (None, motivo) si no hay Elo suficiente."""
    surface = ((tournament or {}).get('surface') or {}).get('type')
    sides = []
    for player in match['players']:
        key, rating = resolve_player(ratings['players'], player['name'])
        if rating is None:
            return None, 'sin_cruce'
        if rating['matches'] < MIN_MATCHES:
            return None, 'elo_insuficiente'
        eff, surf_elo, surf_matches = effective_elo(rating, surface)
        sides.append({
            'id': player['id'], 'name': player['name'],
            'key': key, 'ranking': player.get('ranking'),
            'elo': rating['elo'], 'matches': rating['matches'],
            'elo_surface': surf_elo, 'surface_matches': surf_matches,
            'elo_effective': round(eff, 1),
        })
    p_a = expected(sides[0]['elo_effective'], sides[1]['elo_effective'])
    return {
        'model': MODEL,
        'tour': tour,
        'match_id': str(match['id']),
        'tournament': (tournament or {}).get('name') or '',
        'surface': surface if surface in SURFACE_KEYS else None,
        'players': sides,
        'p': [round(p_a, 6), round(1.0 - p_a, 6)],
        'reference': {
            'coin': [0.5, 0.5],
            'ranking': ranking_reference(sides[0]['ranking'],
                                         sides[1]['ranking']),
        },
    }, None


def evaluation(forecasts, results):
    pools = {scope: [] for scope in ('overall',) + TOURS}
    for key, result in results.items():
        forecast = forecasts[key]
        pools['overall'].append((forecast, result))
        pools[forecast['tour']].append((forecast, result))

    def assess(rows):
        n = len(rows)
        days = len({_moment(f['start']).astimezone(CARACAS).date()
                    for f, _ in rows})
        out = {'n': n, 'days': days,
               'first_review': n >= 50 and days >= 10}
        if not n:
            return out

        def brier(prob_of, subset):
            return round(fmean(
                sum((p - (i == r['winner'])) ** 2
                    for i, p in enumerate(prob_of(f)))
                for f, r in subset), 6)

        out['model_brier'] = brier(lambda f: f['p'], rows)
        out['coin_brier'] = brier(lambda f: f['reference']['coin'], rows)
        ranked = [(f, r) for f, r in rows
                  if f['reference'].get('ranking')]
        out['ranking'] = {'n': len(ranked)}
        if ranked:
            out['ranking']['model_brier'] = brier(lambda f: f['p'], ranked)
            out['ranking']['reference_brier'] = brier(
                lambda f: f['reference']['ranking'], ranked)
        return out

    return {scope: assess(rows) for scope, rows in pools.items()}


def build(context, ratings, previous, now):
    if context.get('source') != 'ESPN' \
            or context.get('schema_version') != 1:
        raise ValueError('Jornada ESPN no reconocida.')
    context_as_of = _moment(context.get('updated_at'))
    if not context_as_of or not now - CONTEXT_MAX_AGE <= context_as_of <= now:
        raise ValueError('Jornada ESPN desactualizada; no se captura.')
    if previous:
        verify(previous, now)
    forecasts = dict(previous.get('forecasts', {})) if previous else {}
    results = dict(previous.get('results', {})) if previous else {}
    eligible, written, issues = 0, 0, Counter()
    matches_by_key = {}
    for tour in TOURS:
        block = context['tours'][tour]
        tournaments = {t['id']: t for t in block['tournaments']}
        for match in block['matches']:
            key = forecast_key(tour, match)
            if not key:
                continue
            matches_by_key[key] = match
            start = _moment(match['start'])
            if match.get('state') != 'pre' or match.get('complete'):
                continue
            if not now + MARGIN <= start <= now + HORIZON:
                continue
            eligible += 1
            if key in forecasts:
                continue
            pred, reason = predict(
                tour, match, tournaments.get(match['tournament_id']),
                ratings[tour])
            if not pred:
                issues[reason] += 1
                continue
            forecasts[key] = {
                **pred,
                'start': start.isoformat(),
                'captured_at': now.isoformat(),
                'context_as_of': context_as_of.isoformat(),
                'ratings_through': ratings[tour]['source_through'],
            }
            written += 1
    for key, forecast in forecasts.items():
        if key in results:
            continue
        match = matches_by_key.get(key)
        if not match or not match.get('complete') or match.get('retired'):
            continue
        if [p['id'] for p in match['players']] != \
                [p['id'] for p in forecast['players']]:
            continue
        winners = [i for i, p in enumerate(match['players'])
                   if p.get('winner')]
        if len(winners) != 1:
            continue
        if _moment(match['start']) + dt.timedelta(hours=1) > now:
            continue
        results[key] = {'winner': winners[0],
                        'recorded_at': now.isoformat()}
    return {
        'schema_version': 1,
        'source': 'model',
        'model': MODEL,
        'attribution': (
            'Elo derivado del archivo de Jeff Sackmann (espejo '
            'Aneeshers/tennis-sackmann-archive), licencia '
            'CC BY-NC-SA 4.0, y de TennisMyLife '
            '(stats.tennismylife.org), uso personal no comercial. '
            'Solo agregados derivados; no se publica la base cruda.'),
        'updated_at': now.isoformat(),
        'tours': ratings,
        'forecasts': forecasts,
        'results': results,
        'coverage': {'eligible': eligible, 'new': written,
                     'skipped': dict(issues)},
        'evaluation': evaluation(forecasts, results),
    }


def verify(data, now=None):
    now = now or dt.datetime.now(dt.timezone.utc)
    if data.get('schema_version') != 1 or data.get('model') != MODEL:
        raise ValueError('Registro Elo no reconocido.')
    if 'CC BY-NC-SA' not in str(data.get('attribution') or ''):
        raise ValueError('Falta la atribución CC BY-NC-SA.')
    updated = _moment(data.get('updated_at'))
    if not updated or updated > now + dt.timedelta(minutes=5):
        raise ValueError('Fecha de actualización inválida.')
    if set(data.get('tours', {})) != set(TOURS):
        raise ValueError('La captura no contiene ATP y WTA.')
    for tour in TOURS:
        block = data['tours'][tour]
        players = block.get('players') or {}
        if block.get('coverage', {}).get('players') != len(players) \
                or not players:
            raise ValueError(f'{tour}: conteo de jugadores no cuadra.')
        dt.date.fromisoformat(block['archive_through'])
        dt.date.fromisoformat(block['source_through'])
        for key, player in players.items():
            if normalize_name(player['name']) != key:
                raise ValueError(f'{tour}: clave no normalizada ({key}).')
            if not 1000 <= player['elo'] <= 3000 \
                    or player['matches'] < 1:
                raise ValueError(f'{tour}: Elo inválido ({key}).')
            for surface, surf in player['surfaces'].items():
                if surface not in SURFACE_KEYS \
                        or not 1000 <= surf['elo'] <= 3000 \
                        or surf['matches'] < 1 \
                        or surf['matches'] > player['matches']:
                    raise ValueError(
                        f'{tour}: Elo de superficie inválido ({key}).')
    forecasts = data.get('forecasts') or {}
    results = data.get('results') or {}
    for key, forecast in forecasts.items():
        start = _moment(forecast['start'])
        captured = _moment(forecast['captured_at'])
        if not start or not captured or captured > updated \
                or captured + MARGIN > start:
            raise ValueError(f'{key}: captura no es prepartido.')
        if key != forecast_key(forecast['tour'],
                               {'id': forecast['match_id'],
                                'start': forecast['start']}):
            raise ValueError(f'{key}: clave no cuadra.')
        if forecast['model'] != MODEL or len(forecast['players']) != 2:
            raise ValueError(f'{key}: pronóstico inválido.')
        for side in forecast['players']:
            if side['matches'] < MIN_MATCHES:
                raise ValueError(f'{key}: Elo insuficiente capturado.')
        p_a = expected(forecast['players'][0]['elo_effective'],
                       forecast['players'][1]['elo_effective'])
        if abs(forecast['p'][0] - p_a) > 1e-6 \
                or abs(sum(forecast['p']) - 1) > 1e-9:
            raise ValueError(f'{key}: probabilidad no cuadra con el Elo.')
        reference = forecast['reference']
        if reference['coin'] != [0.5, 0.5]:
            raise ValueError(f'{key}: referencia moneda inválida.')
        if reference['ranking'] != ranking_reference(
                forecast['players'][0]['ranking'],
                forecast['players'][1]['ranking']):
            raise ValueError(f'{key}: referencia ranking no cuadra.')
        context_as_of = _moment(forecast['context_as_of'])
        if not context_as_of or context_as_of > captured:
            raise ValueError(f'{key}: contexto posterior a la captura.')
    for key, result in results.items():
        if key not in forecasts or result['winner'] not in (0, 1):
            raise ValueError(f'{key}: resultado sin pronóstico.')
        recorded = _moment(result['recorded_at'])
        start = _moment(forecasts[key]['start'])
        if not recorded or recorded < start or recorded > updated:
            raise ValueError(f'{key}: resultado fuera de fecha.')
    if data.get('evaluation') != evaluation(forecasts, results):
        raise ValueError('Evaluación no cuadra con el registro.')
    return [
        (tour, data['tours'][tour]['coverage']['players'],
         data['tours'][tour]['archive_through'],
         data['tours'][tour]['source_through'])
        for tour in TOURS
    ]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--context', type=Path,
                        default=Path('data/tenis/context.json'))
    parser.add_argument('--previous', type=Path,
                        default=Path('data/tenis/elo.json'))
    parser.add_argument('--output', type=Path,
                        default=Path('data/tenis/elo.json'))
    parser.add_argument('--verify', type=Path,
                        help='Validar una captura existente sin red')
    args = parser.parse_args()
    now = dt.datetime.now(dt.timezone.utc)
    if args.verify:
        report = verify(json.loads(args.verify.read_text('utf8')), now)
        print('| Rama | Jugadores con Elo | Archivo hasta* '
              '| Datos hasta* |')
        print('| --- | ---: | --- | --- |')
        for tour, players, archive, through in report:
            print(f'| {tour} | {players} | {archive} | {through} |')
        print('* Fecha de inicio del último torneo con partidos.')
        return
    context = json.loads(args.context.read_text('utf8'))
    previous = None
    if args.previous and args.previous.is_file():
        previous = json.loads(args.previous.read_text('utf8'))
    season = dt.datetime.now(CARACAS).year
    ratings = collect_ratings(season)
    result = build(context, ratings, previous, now)
    # Append-only: ninguna captura anterior puede cambiar.
    if previous:
        for key, forecast in previous.get('forecasts', {}).items():
            if result['forecasts'].get(key) != forecast:
                raise SystemExit(
                    f'La captura {key} cambiaría; no se reemplaza.')
        for key, res in previous.get('results', {}).items():
            if result['results'].get(key) != res:
                raise SystemExit(
                    f'El resultado {key} cambiaría; no se reemplaza.')
    try:
        verify(result, now)
    except ValueError as error:
        raise SystemExit(f'No se reemplaza la captura: {error}') from error
    args.output.parent.mkdir(parents=True, exist_ok=True)
    tmp = args.output.with_suffix('.tmp')
    tmp.write_text(json.dumps(result, ensure_ascii=False,
                              separators=(',', ':')) + '\n',
                   encoding='utf8')
    tmp.replace(args.output)
    for tour in TOURS:
        print(tour, ratings[tour]['coverage'], 'datos hasta',
              ratings[tour]['source_through'])
    print('Pronósticos:', result['coverage'],
          'evaluación:', result['evaluation']['overall'])


if __name__ == '__main__':
    main()
