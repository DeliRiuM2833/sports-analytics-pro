"""Forma, superficie y saque/resto de tenis desde TennisMyLife (fase 2).

Descarga el manifiesto de https://stats.tennismylife.org/api/data-files
y, por rama, los archivos del año en curso y del anterior más el de
torneos en curso (ATP: ``{año}.csv`` + ``ongoing_tourneys.csv``; WTA:
``{año}_wta.csv`` + ``wta_ongoing_tourneys.csv``). La licencia de la
fuente es de uso personal no comercial: en el repo público se guardan
SOLO agregados derivados por jugador en ``data/tenis/performance.json``,
nunca la base cruda.

Advertencias que la página declara: ``tourney_date`` es la fecha de
INICIO del torneo, no del partido, así que forma, carga y descanso son
aproximados; el cruce con la jornada de ESPN es por nombre normalizado
(con respaldo por conjunto de tokens en la página); WTA puede venir con
rezago de semanas y se muestra su fecha real, nunca como fresco.

Reglas de limpieza: duplicados por (tourney_id, match_num, ganador,
perdedor) se fusionan quedándose con la fila más completa; los W/O se
excluyen de todo; RET/DEF cuentan en forma y récord, pero sus
estadísticas solo si vienen pobladas y son coherentes; una fila con
quiebres imposibles (bpFaced - bpSaved > SvGms) se descarta solo para
hold/break de ese partido.
"""
import argparse
import csv
import datetime as dt
import io
import json
import re
import unicodedata
from pathlib import Path
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

TOURS = ('atp', 'wta')
MANIFEST_URL = 'https://stats.tennismylife.org/api/data-files'
SURFACES = {'Hard': 'dura', 'Clay': 'arcilla', 'Grass': 'grama'}
SURFACE_KEYS = ('dura', 'arcilla', 'grama')
ROUNDS = {
    'F': 'Final', 'SF': 'Semifinal', 'QF': 'Cuartos de final',
    'R16': 'Octavos de final', 'R32': 'Dieciseisavos de final',
    'R64': 'Ronda de 64', 'R128': 'Ronda de 128',
    'RR': 'Fase de grupos', 'BR': 'Partido por el bronce',
    'Q1': 'Clasificación 1', 'Q2': 'Clasificación 2',
    'Q3': 'Clasificación 3',
}
SET_RE = re.compile(r'^(\d+)-(\d+)(\(\d+\))?$')
# Letras que NFKD no descompone y aparecen en nombres de jugadores.
EXTRA_FOLD = {'ø': 'o', 'æ': 'ae', 'ß': 'ss', 'đ': 'd', 'ł': 'l',
              'þ': 'th', 'ð': 'd', 'œ': 'oe'}


def normalize_name(name):
    """Clave de cruce: minúsculas, sin acentos ni signos."""
    text = unicodedata.normalize('NFKD', str(name or ''))
    text = ''.join(c for c in text if not unicodedata.combining(c)).lower()
    text = ''.join(EXTRA_FOLD.get(c, c) for c in text)
    return re.sub(r'\s+', ' ', re.sub(r'[^a-z0-9]+', ' ', text)).strip()


def _int(value):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _date(value):
    try:
        return dt.datetime.strptime(str(value).strip(), '%Y%m%d').date()
    except (TypeError, ValueError):
        return None


def _ratio(num, den):
    if not den:
        return None
    return round(num / den, 3)


def parse_sets(score):
    """Sets (juegos ganador, juegos perdedor, tiebreak|None) del marcador.

    Ignora tokens RET/DEF/W/O y súper tiebreaks entre corchetes.
    """
    sets = []
    for token in str(score or '').split():
        match = SET_RE.match(token)
        if match:
            sets.append((int(match.group(1)), int(match.group(2)),
                         match.group(3)))
    return sets


def flip_score(score):
    """Marcador desde la perspectiva del perdedor."""
    out = []
    for token in str(score or '').split():
        match = SET_RE.match(token)
        if match:
            out.append(f'{match.group(2)}-{match.group(1)}'
                       f'{match.group(3) or ""}')
        elif token in ('RET', 'DEF'):
            out.append(token)
    return ' '.join(out)


def clean_score(score):
    return ' '.join(t for t in str(score or '').split()
                    if SET_RE.match(t) or t in ('RET', 'DEF'))


def serve_stats(row, prefix):
    """Estadísticas de saque de un lado, o None si faltan o no cuadran."""
    svpt = _int(row.get(f'{prefix}_svpt'))
    first_in = _int(row.get(f'{prefix}_1stIn'))
    first_won = _int(row.get(f'{prefix}_1stWon'))
    second_won = _int(row.get(f'{prefix}_2ndWon'))
    if None in (svpt, first_in, first_won, second_won) or svpt <= 0:
        return None
    if not (0 <= first_won <= first_in <= svpt
            and 0 <= second_won <= svpt - first_in):
        return None
    games = _int(row.get(f'{prefix}_SvGms'))
    bp_saved = _int(row.get(f'{prefix}_bpSaved'))
    bp_faced = _int(row.get(f'{prefix}_bpFaced'))
    breaks = None
    if (games and games > 0 and bp_saved is not None
            and bp_faced is not None and 0 <= bp_saved <= bp_faced
            and bp_faced - bp_saved <= games):
        breaks = bp_faced - bp_saved
    return {
        'svpt': svpt, 'first_in': first_in, 'first_won': first_won,
        'second_won': second_won,
        'ace': _int(row.get(f'{prefix}_ace')),
        'df': _int(row.get(f'{prefix}_df')),
        'games': games, 'bp_saved': bp_saved, 'bp_faced': bp_faced,
        'breaks': breaks,
    }


def parse_match(row):
    """Fila CSV -> partido normalizado, o None si es W/O o no sirve."""
    score = str(row.get('score') or '').strip()
    if 'W/O' in score:
        return None
    date = _date(row.get('tourney_date'))
    winner = str(row.get('winner_name') or '').strip()
    loser = str(row.get('loser_name') or '').strip()
    if not date or not winner or not loser:
        return None
    return {
        'tourney_id': str(row.get('tourney_id') or ''),
        'tournament': str(row.get('tourney_name') or '').strip(),
        'surface': SURFACES.get(str(row.get('surface') or '').strip()),
        'date': date,
        'match_num': _int(row.get('match_num')) or 0,
        'score': score,
        'best_of': _int(row.get('best_of')),
        'round': ROUNDS.get(str(row.get('round') or '').strip(),
                            str(row.get('round') or '').strip()),
        'minutes': _int(row.get('minutes')),
        'retired': 'RET' in score or 'DEF' in score,
        'winner': {'name': winner,
                   'hand': str(row.get('winner_hand') or '').strip(),
                   'rank': _int(row.get('winner_rank')),
                   'serve': serve_stats(row, 'w')},
        'loser': {'name': loser,
                  'hand': str(row.get('loser_hand') or '').strip(),
                  'rank': _int(row.get('loser_rank')),
                  'serve': serve_stats(row, 'l')},
    }


def _completeness(match):
    score = 0
    for side in ('winner', 'loser'):
        serve = match[side]['serve']
        if serve:
            score += 2 + (serve['breaks'] is not None)
        score += match[side]['rank'] is not None
    return score + (match['minutes'] is not None)


def dedupe(matches):
    """Fusiona duplicados quedándose con la fila más completa."""
    by_key = {}
    removed = 0
    for match in matches:
        key = (match['tourney_id'], match['match_num'],
               match['winner']['name'], match['loser']['name'])
        if key in by_key:
            removed += 1
            if _completeness(match) < _completeness(by_key[key]):
                continue
        by_key[key] = match
    ordered = sorted(by_key.values(),
                     key=lambda m: (m['date'], m['tourney_id'],
                                    m['match_num']))
    return ordered, removed


class Period:
    """Acumulador saque/resto de un periodo (temporada, últimos 10…)."""

    def __init__(self):
        self.serve_matches = 0
        self.return_matches = 0
        self.svpt = self.first_in = self.first_won = self.second_won = 0
        self.ace = self.ace_matches = self.df = self.df_matches = 0
        self.hold_games = self.holds = 0
        self.bp_saved = self.bp_faced = 0
        self.opp_svpt = self.opp_first_in = 0
        self.opp_first_won = self.opp_second_won = 0
        self.break_games = self.breaks = 0
        self.bp_converted = self.bp_chances = 0

    def add(self, own, opp):
        if own:
            self.serve_matches += 1
            self.svpt += own['svpt']
            self.first_in += own['first_in']
            self.first_won += own['first_won']
            self.second_won += own['second_won']
            if own['ace'] is not None:
                self.ace += own['ace']
                self.ace_matches += 1
            if own['df'] is not None:
                self.df += own['df']
                self.df_matches += 1
            if own['breaks'] is not None:
                self.hold_games += own['games']
                self.holds += own['games'] - own['breaks']
            if (own['bp_saved'] is not None and own['bp_faced'] is not None
                    and 0 <= own['bp_saved'] <= own['bp_faced']):
                self.bp_saved += own['bp_saved']
                self.bp_faced += own['bp_faced']
        if opp:
            self.return_matches += 1
            self.opp_svpt += opp['svpt']
            self.opp_first_in += opp['first_in']
            self.opp_first_won += opp['first_won']
            self.opp_second_won += opp['second_won']
            if opp['breaks'] is not None:
                self.break_games += opp['games']
                self.breaks += opp['breaks']
            if (opp['bp_saved'] is not None and opp['bp_faced'] is not None
                    and 0 <= opp['bp_saved'] <= opp['bp_faced']):
                self.bp_converted += opp['bp_faced'] - opp['bp_saved']
                self.bp_chances += opp['bp_faced']

    def serve(self):
        if not self.serve_matches:
            return None
        return {
            'm': self.serve_matches,
            'fp': _ratio(self.first_in, self.svpt),
            'fw': _ratio(self.first_won, self.first_in),
            'sw': _ratio(self.second_won, self.svpt - self.first_in),
            'sp': _ratio(self.first_won + self.second_won, self.svpt),
            'hold': _ratio(self.holds, self.hold_games),
            'ace': _ratio(self.ace, self.ace_matches),
            'df': _ratio(self.df, self.df_matches),
            'bps': _ratio(self.bp_saved, self.bp_faced),
        }

    def returning(self):
        if not self.return_matches:
            return None
        opp_won = self.opp_first_won + self.opp_second_won
        return {
            'm': self.return_matches,
            'rp': _ratio(self.opp_svpt - opp_won, self.opp_svpt),
            'r1': _ratio(self.opp_first_in - self.opp_first_won,
                         self.opp_first_in),
            'r2': _ratio((self.opp_svpt - self.opp_first_in)
                         - self.opp_second_won,
                         self.opp_svpt - self.opp_first_in),
            'brk': _ratio(self.breaks, self.break_games),
            'bpc': _ratio(self.bp_converted, self.bp_chances),
        }


def _player_matches(matches):
    """Nombre normalizado -> lista cronológica de actuaciones."""
    players = {}
    for match in matches:
        for side, other, won in (('winner', 'loser', True),
                                 ('loser', 'winner', False)):
            me, opp = match[side], match[other]
            entry = {'match': match, 'me': me, 'opp': opp, 'won': won}
            players.setdefault(normalize_name(me['name']), []).append(entry)
    return players


def _record(entries):
    wins = sum(1 for e in entries if e['won'])
    return [wins, len(entries) - wins]


def _vs_types(season_entries):
    vs = {key: [0, 0] for key in
          ('top10', 'zurdos', 'tb', 'decisivo', 'remonta', 'cierra')}
    for entry in season_entries:
        match, won = entry['match'], entry['won']
        slot = 0 if won else 1
        if entry['opp']['rank'] is not None and entry['opp']['rank'] <= 10:
            vs['top10'][slot] += 1
        if entry['opp']['hand'] == 'L':
            vs['zurdos'][slot] += 1
        sets = parse_sets(match['score'])
        for games_w, games_l, _tb in sets:
            if {games_w, games_l} == {7, 6}:
                set_won = (games_w == 7) == won
                vs['tb'][0 if set_won else 1] += 1
        if (not match['retired'] and match['best_of']
                and len(sets) == match['best_of']):
            vs['decisivo'][slot] += 1
        if sets and not match['retired']:
            first_won = (sets[0][0] > sets[0][1]) == won
            vs['cierra' if first_won else 'remonta'][slot] += 1
    return vs


def aggregate_player(entries, season, as_of):
    entries = sorted(entries, key=lambda e: (
        e['match']['date'], e['match']['tourney_id'],
        e['match']['match_num']))
    season_entries = [e for e in entries
                      if e['match']['date'].year == season]
    last10 = entries[-10:]
    periods = {'season': season_entries, 'l10': last10}
    for surface in SURFACE_KEYS:
        periods[surface] = [e for e in season_entries
                            if e['match']['surface'] == surface]
    serve, returning = {}, {}
    for key, period_entries in periods.items():
        acc = Period()
        for entry in period_entries:
            acc.add(entry['me']['serve'], entry['opp']['serve'])
        if acc.serve():
            serve[key] = acc.serve()
        if acc.returning():
            returning[key] = acc.returning()
    form = []
    for entry in reversed(last10):
        match = entry['match']
        item = {
            'd': match['date'].isoformat(),
            't': match['tournament'],
            's': match['surface'],
            'r': match['round'],
            'o': entry['opp']['name'],
            'sc': (clean_score(match['score']) if entry['won']
                   else flip_score(match['score'])),
            'w': 1 if entry['won'] else 0,
        }
        if match['minutes']:
            item['min'] = match['minutes']
        form.append(item)
    rec = {'season': _record(season_entries)}
    for surface in SURFACE_KEYS:
        if periods[surface]:
            rec[surface] = _record(periods[surface])
    latest = entries[-1]
    rank = next((e['me']['rank'] for e in reversed(entries)
                 if e['me']['rank'] is not None), None)
    hand = next((e['me']['hand'] for e in reversed(entries)
                 if e['me']['hand'] in ('R', 'L')),
                latest['me']['hand'] or None)
    window_start = as_of - dt.timedelta(days=13)
    recent = [e for e in entries
              if window_start <= e['match']['date'] <= as_of]
    return {
        'n': latest['me']['name'],
        'hand': hand,
        'rank': rank,
        'last': latest['match']['date'].isoformat(),
        'form': form,
        'rec': rec,
        'srv': serve,
        'ret': returning,
        'vs': _vs_types(season_entries),
        'load': {
            'dias': max(0, (as_of - latest['match']['date']).days),
            'm14': len(recent),
            'min14': sum(e['match']['minutes'] or 0 for e in recent),
        },
    }


def aggregate(matches, season, as_of):
    """Partidos deduplicados -> agregados por jugador."""
    return {key: aggregate_player(entries, season, as_of)
            for key, entries in _player_matches(matches).items()}


def _fetch(url):
    req = Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    with urlopen(req, timeout=60) as response:
        return response.read().decode('utf-8-sig')


def file_names(tour, season):
    if tour == 'atp':
        return [f'{season - 1}.csv', f'{season}.csv',
                'ongoing_tourneys.csv']
    return [f'{season - 1}_wta.csv', f'{season}_wta.csv',
            'wta_ongoing_tourneys.csv']


def collect_tour(tour, season, as_of, manifest, fetch=_fetch,
                 min_matches=500):
    by_name = {f.get('name'): f for f in manifest}
    files, raw, wo = [], [], 0
    for name in file_names(tour, season):
        info = by_name.get(name)
        if not info or not info.get('url'):
            raise ValueError(f'{tour}: falta {name} en el manifiesto')
        rows = list(csv.DictReader(io.StringIO(fetch(info['url']))))
        files.append({'name': name, 'mtime': info.get('mtime'),
                      'size': info.get('size'), 'rows': len(rows)})
        for row in rows:
            match = parse_match(row)
            if match is None:
                if 'W/O' in str(row.get('score') or ''):
                    wo += 1
                continue
            raw.append(match)
    matches, duplicates = dedupe(raw)
    if len(matches) < min_matches:
        raise ValueError(
            f'{tour}: solo {len(matches)} partidos; no se reemplaza')
    players = aggregate(matches, season, as_of)
    serve_matches = sum(
        1 for m in matches
        if m['winner']['serve'] and m['loser']['serve'])
    invalid_hold = sum(
        1 for m in matches for side in ('winner', 'loser')
        if m[side]['serve'] and m[side]['serve']['breaks'] is None
        and m[side]['serve']['games'])
    return {
        'files': files,
        'source_mtime': max((f['mtime'] for f in files if f['mtime']),
                            default=None),
        'source_through': max(m['date'] for m in matches).isoformat(),
        'coverage': {
            'matches': len(matches),
            'season_matches': sum(1 for m in matches
                                  if m['date'].year == season),
            'players': len(players),
            'serve_matches': serve_matches,
            'serve_pct': _ratio(serve_matches, len(matches)),
            'wo_excluded': wo,
            'duplicates_removed': duplicates,
            'invalid_hold_rows': invalid_hold,
        },
        'players': players,
    }


def collect(season, as_of, fetch=_fetch, min_matches=500):
    manifest = json.loads(fetch(MANIFEST_URL)).get('files') or []
    if not manifest:
        raise ValueError('Manifiesto de TennisMyLife vacío')
    return {
        'schema_version': 1,
        'source': 'TennisMyLife',
        'attribution': ('Agregados derivados de TennisMyLife '
                        '(stats.tennismylife.org), uso personal no '
                        'comercial; no se publica la base cruda.'),
        'season': season,
        'date': as_of.isoformat(),
        'updated_at': dt.datetime.now(dt.timezone.utc).isoformat(),
        'tours': {tour: collect_tour(tour, season, as_of, manifest,
                                     fetch, min_matches)
                  for tour in TOURS},
    }


def verify(data):
    if data.get('schema_version') != 1 or set(data.get('tours', {})) != set(TOURS):
        raise ValueError('La captura no contiene ATP y WTA.')
    if not isinstance(data.get('season'), int):
        raise ValueError('Falta la temporada.')
    if not isinstance(data.get('updated_at'), str):
        raise ValueError('Falta la fecha de actualización.')
    report = []
    for tour in TOURS:
        block = data['tours'][tour]
        players = block.get('players') or {}
        coverage = block.get('coverage') or {}
        if not players or coverage.get('players') != len(players):
            raise ValueError(f'{tour}: conteo de jugadores no cuadra.')
        if not coverage.get('matches') or not block.get('source_through'):
            raise ValueError(f'{tour}: falta cobertura o fecha de la fuente.')
        dt.date.fromisoformat(block['source_through'])
        for key, player in players.items():
            if normalize_name(player.get('n')) != key:
                raise ValueError(f'{tour}: clave no normalizada ({key}).')
            if len(player.get('form') or []) > 10:
                raise ValueError(f'{tour}: forma con más de 10 partidos.')
            rec = (player.get('rec') or {}).get('season')
            if not (isinstance(rec, list) and len(rec) == 2
                    and all(isinstance(x, int) and x >= 0 for x in rec)):
                raise ValueError(f'{tour}: récord de temporada inválido.')
            for group in ('srv', 'ret'):
                for period in (player.get(group) or {}).values():
                    if not isinstance(period.get('m'), int) or period['m'] < 1:
                        raise ValueError(f'{tour}: muestra inválida.')
                    for field, value in period.items():
                        if field == 'm' or value is None:
                            continue
                        if field in ('ace', 'df'):
                            if value < 0:
                                raise ValueError(f'{tour}: {field} negativo.')
                        elif not 0 <= value <= 1:
                            raise ValueError(
                                f'{tour}: {field} fuera de [0,1].')
        report.append((tour, len(players), coverage['matches'],
                       block['source_through'], coverage.get('serve_pct')))
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--date', type=dt.date.fromisoformat)
    parser.add_argument('--verify', type=Path,
                        help='Validar una captura existente sin red')
    parser.add_argument('--output', type=Path,
                        default=Path('data/tenis/performance.json'))
    args = parser.parse_args()
    if args.verify:
        report = verify(json.loads(args.verify.read_text(encoding='utf8')))
        print('| Rama | Jugadores | Partidos | Datos hasta* | Saque % |')
        print('| --- | ---: | ---: | --- | ---: |')
        for tour, players, matches, through, pct in report:
            print(f'| {tour} | {players} | {matches} | {through} | '
                  f'{pct * 100:.1f} % |' if pct is not None else
                  f'| {tour} | {players} | {matches} | {through} | — |')
        print('* Fecha de inicio del último torneo con partidos.')
        return
    as_of = args.date or dt.datetime.now(ZoneInfo('America/Caracas')).date()
    result = collect(as_of.year, as_of)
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
        print(tour, block['coverage'], 'hasta', block['source_through'])


if __name__ == '__main__':
    main()
