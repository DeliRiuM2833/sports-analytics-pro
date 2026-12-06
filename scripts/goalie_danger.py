"""SV% por peligro desde disparos MoneyPuck; jamás desde intentos sin bloqueo."""
import csv
import hashlib
import io
import tempfile
import zipfile
from decimal import Decimal, InvalidOperation
from urllib.request import Request

from goalie_metrics import number
from goalie_sources import stamp
from moneypuck_download import open_moneypuck

VERSION = 1
TIERS = ('low', 'medium', 'high')
REQUIRED = {'shotID', 'season', 'game_id', 'goalieIdForShot', 'event', 'goal',
            'shotWasOnGoal', 'shotOnEmptyNet', 'xGoal', 'homeSkatersOnIce',
            'awaySkatersOnIce', 'isHomeTeam', 'period', 'isPlayoffGame'}
DICTIONARY = 'https://peter-tanner.com/moneypuck/downloads/MoneyPuck_Shot_Data_Dictionary.csv'


def integer(value, minimum=0, maximum=None):
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ValueError(f'Contador de disparos inválido: {value}') from None
    if not parsed.is_finite() or parsed != parsed.to_integral_value() or parsed < minimum or maximum is not None and parsed > maximum:
        raise ValueError(f'Contador de disparos fuera de rango: {value}')
    return int(parsed)


def danger_tier(value):
    try:
        xg = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ValueError('xGoal de disparo inválido') from None
    if not xg.is_finite() or not 0 <= xg <= 1:
        raise ValueError('xGoal de disparo fuera de rango')
    return 'low' if xg < Decimal('.08') else 'medium' if xg < Decimal('.20') else 'high'


def game_id(value, season):
    text = str(value)
    if not text.isdigit() or len(text) > 10:
        raise ValueError('game_id de disparo inválido')
    gid = text if len(text) == 10 else str(season) + text.zfill(6)
    if gid[:4] != str(season) or gid[4:6] not in ('02', '03'):
        raise ValueError('El disparo mezcla temporada o fase')
    return gid


def empty_bucket():
    return {tier: {'attempts': 0, 'shots_on_goal': 0, 'goals_against': 0} for tier in TIERS}


def index_shots(rows, season, wanted_pairs):
    """Únicamente IDs históricos solicitados; sin tiros vacíos ni shootout."""
    wanted_pairs = {(str(pid), str(gid)) for pid, gid in wanted_pairs}
    wanted_games = {gid for _, gid in wanted_pairs}
    indexed, seen = {}, set()
    for row in rows:
        row_season = integer(row.get('season'), 2007, 2200)
        if row_season != int(season):
            raise ValueError('Archivo de disparos de otra temporada')
        gid = game_id(row.get('game_id'), row_season)
        if gid not in wanted_games:
            continue
        if integer(row.get('isPlayoffGame'), 0, 1) != int(gid[4:6] == '03'):
            raise ValueError('Fase de disparo inconsistente')
        period = integer(row.get('period'), 1, 20)
        if gid[4:6] == '02' and period >= 5:
            continue
        if integer(row.get('shotOnEmptyNet'), 0, 1):
            continue
        raw_pid = row.get('goalieIdForShot', '')
        # Sin una identidad NHL no se puede atribuir este disparo de forma segura.
        if str(raw_pid).strip() in ('', 'NA', 'NaN', 'nan'):
            raise ValueError('Disparo sin portero identificado y sin portería vacía')
        # MoneyPuck sometimes logs an unattributed miss with ID 0 and no empty-net flag.
        # Never assign it to a goalie. Per-goalie attempts, shots and goals still have to
        # reconcile against that goalie's summary before publishing any rates.
        if (str(raw_pid).strip() == '0' and row.get('event') == 'MISS'
                and integer(row.get('shotWasOnGoal'), 0, 1) == 0
                and integer(row.get('goal'), 0, 1) == 0):
            continue
        pid = str(integer(raw_pid, 1))
        if (pid, gid) not in wanted_pairs:
            continue
        shot = str(integer(row.get('shotID')))
        if (gid, shot) in seen:
            raise ValueError('Disparo MoneyPuck duplicado')
        seen.add((gid, shot))
        event = row.get('event')
        if event not in ('SHOT', 'GOAL', 'MISS'):
            raise ValueError('Evento de disparo inesperado')
        on_goal = integer(row.get('shotWasOnGoal'), 0, 1)
        goal = integer(row.get('goal'), 0, 1)
        if on_goal != int(event in ('SHOT', 'GOAL')) or goal != int(event == 'GOAL'):
            raise ValueError('Evento, gol y tiro a puerta inconsistentes')
        is_home = integer(row.get('isHomeTeam'), 0, 1)
        home = integer(row.get('homeSkatersOnIce'), 3, 6)
        away = integer(row.get('awaySkatersOnIce'), 3, 6)
        attackers, defenders = (home, away) if is_home else (away, home)
        situations = ['all']
        if attackers == defenders == 5:
            situations.append('5on5')
        if defenders == 4 and attackers == 5:
            situations.append('4on5')
        tier = danger_tier(row.get('xGoal'))
        for situation in situations:
            bucket = indexed.setdefault((pid, gid, situation), empty_bucket())[tier]
            bucket['attempts'] += 1
            bucket['shots_on_goal'] += on_goal
            bucket['goals_against'] += goal
    return indexed


def download_shots(season, wanted_pairs):
    year = str(season)
    if len(year) != 4 or not year.isdigit():
        raise ValueError('Temporada de disparos inválida')
    url = f'https://peter-tanner.com/moneypuck/downloads/shots_{year}.zip'
    request = Request(url, headers={'User-Agent': 'SportsAnalyticsPro/1.0', 'Accept': 'application/zip'})
    digest = hashlib.sha256(); size = 0
    # No se guarda el ZIP ni sus columnas ajenas al cálculo en el repositorio.
    with tempfile.SpooledTemporaryFile(max_size=8_000_000) as temporary:
        with open_moneypuck(request, timeout=90) as response:
            while chunk := response.read(1_000_000):
                size += len(chunk)
                if size > 150_000_000:
                    raise ValueError('ZIP de disparos supera 150 MB')
                temporary.write(chunk); digest.update(chunk)
            metadata = {'url': response.geturl(), 'checked_at': stamp(), 'available': True,
                        'last_modified': response.headers.get('Last-Modified'),
                        'sha256': digest.hexdigest(), 'dictionary': DICTIONARY}
        temporary.seek(0)
        with zipfile.ZipFile(temporary) as archive:
            member = archive.getinfo(f'shots_{year}.csv')
            if member.file_size > 600_000_000:
                raise ValueError('CSV de disparos supera 600 MB')
            with archive.open(member) as handle:
                reader = csv.DictReader(io.TextIOWrapper(handle, encoding='utf-8-sig'))
                if not REQUIRED.issubset(reader.fieldnames or []):
                    raise ValueError('Faltan columnas documentadas del archivo de disparos')
                indexed = index_shots(reader, year, wanted_pairs)
    metadata['indexed_goalie_game_situations'] = len(indexed)
    print(f"Disparos MoneyPuck: archivo {year}; {size} bytes; consulta={metadata['checked_at']}; Last-Modified={metadata['last_modified']}", flush=True)
    return indexed, metadata


def summarize_danger(pid, ids, situation, summaries, shots):
    result = {'version': VERSION, 'coverage_verified': False, 'status': 'unavailable',
              'game_ids': list(ids), 'situation': situation, 'issues': {},
              'definition': 'MoneyPuck xGoal: bajo <0.08; medio >=0.08 y <0.20; alto >=0.20',
              'denominator': 'shotWasOnGoal=1: SHOT o GOAL; excluye MISS, portería vacía y shootout',
              'source': 'MoneyPuck shot data', 'tiers': {tier: {
                  'attempts': None, 'shots_on_goal': None, 'goals_against': None,
                  'saves': None, 'sv_pct': None} for tier in TIERS}}
    if not ids:
        result.update(coverage_verified=True, status='no_appearances')
        for bucket in result['tiers'].values():
            bucket.update(attempts=0, shots_on_goal=0, goals_against=0, saves=0)
        return result
    if shots is None:
        result['issues'] = {'source': ['Archivo de disparos no disponible']}
        return result
    totals = empty_bucket()
    for gid in ids:
        row = summaries.get((gid, situation))
        raw = shots.get((str(pid), gid, situation), empty_bucket())
        issues = []
        if row is None:
            issues.append('missing_summary')
        else:
            for tier in TIERS:
                prefix = tier + 'Danger'
                for field, summary_field in (('attempts', prefix + 'Shots'), ('goals_against', prefix + 'Goals')):
                    expected = number(row, summary_field)
                    if expected is None or expected != raw[tier][field]:
                        issues.append(summary_field)
            for field, summary_field in (('shots_on_goal', 'ongoal'), ('goals_against', 'goals')):
                expected = number(row, summary_field)
                if expected is None or expected != sum(raw[t][field] for t in TIERS):
                    issues.append(summary_field)
        if issues:
            result['issues'][gid] = sorted(set(issues))
        for tier in TIERS:
            for field in totals[tier]:
                totals[tier][field] += raw[tier][field]
    if result['issues']:
        result['status'] = 'coverage_mismatch'
        return result
    result.update(coverage_verified=True, status='ok')
    for tier, bucket in totals.items():
        shots_on_goal, goals = bucket['shots_on_goal'], bucket['goals_against']
        if not 0 <= goals <= shots_on_goal <= bucket['attempts']:
            raise ValueError('Contadores de peligro incompatibles')
        result['tiers'][tier] = {**bucket, 'saves': shots_on_goal - goals,
                                'sv_pct': round((shots_on_goal - goals) / shots_on_goal * 100, 6) if shots_on_goal else None}
    if sum(bucket['attempts'] for bucket in totals.values()) == 0:
        result['status'] = 'no_attempts'
    return result
