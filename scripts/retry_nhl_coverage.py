"""Reintenta solo archivos incompletos; conserva las capturas ya iniciadas."""
import copy
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
FILES = {
    'advanced': 'update_advanced.py',
    'special_teams': 'update_special_teams.py',
    'goalies': 'update_goalies.py',
}
PERIODS = ('season', 'last10', 'last5')
SIDES = ('away', 'home')


def instant(value):
    parsed = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    if parsed.tzinfo is None:
        raise ValueError('La fecha debe incluir zona horaria')
    return parsed


def read_json(path):
    if not path.exists():
        return None
    if path.stat().st_size > 50_000_000:
        raise ValueError('Archivo de datos mayor de 50 MB')
    def invalid(value):
        raise ValueError('Valor JSON no finito: ' + value)
    return json.loads(path.read_text(encoding='utf-8'), parse_constant=invalid)


def write_atomic(path, data):
    encoded = (json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + '\n').encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
        handle.write(encoded)
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def validate_schedule(schedule, now):
    if not isinstance(schedule, dict) or schedule.get('date') != now.astimezone(ZoneInfo('America/Caracas')).date().isoformat():
        raise ValueError('El calendario no corresponde a hoy; revisar Actualizar calendario NHL')
    if not isinstance(schedule.get('games'), list):
        raise ValueError('Calendario sin lista de encuentros')
    seen = set()
    for game in schedule['games']:
        gid = str(game['id'])
        if not gid.isdigit() or len(gid) != 10 or gid in seen:
            raise ValueError('Identificador de encuentro inválido o duplicado')
        seen.add(gid)
        instant(game['startTimeUTC'])
        for side in SIDES:
            if not isinstance(game[f'{side}Team']['id'], int):
                raise ValueError('Equipo de calendario inválido')


def matches(name, pair, game):
    if not isinstance(pair, dict) or str(pair.get('game_id')) != str(game['id']):
        return False
    if any(not isinstance(pair.get(side), dict) or pair[side].get('team_id') != game[f'{side}Team']['id'] for side in SIDES):
        return False
    if pair.get('cutoff_exclusive') is not True:
        return False
    if name == 'special_teams':
        return pair.get('cutoff_start_time_utc') == game['startTimeUTC']
    cutoff = instant(game['startTimeUTC']).astimezone(ZoneInfo('America/New_York')).date().isoformat()
    if pair.get('cutoff_date') != cutoff:
        return False
    return name != 'goalies' or pair.get('reference_start_time_utc') == game['startTimeUTC']


def periods_complete(periods, goalie=False, require_danger=True):
    if not isinstance(periods, dict):
        return False
    for name in PERIODS:
        period = periods.get(name)
        if not isinstance(period, dict) or period.get('coverage_verified') is not True:
            return False
        if goalie and any(not isinstance(period.get('situations', {}).get(sit), dict) or
                          period['situations'][sit].get('coverage_verified') is not True
                          for sit in ('all', '5on5', '4on5')):
            return False
        if goalie and require_danger and any(
                period['situations'][sit].get('quality', {}).get('danger', {}).get('version') != 1 or
                period['situations'][sit].get('quality', {}).get('danger', {}).get('coverage_verified') is not True
                for sit in ('all', '5on5', '4on5')):
            return False
    return True


def complete(name, pair, game, require_danger=True):
    if not matches(name, pair, game):
        return False
    if name != 'goalies':
        return all(periods_complete(pair[side].get('periods')) for side in SIDES)
    if pair.get('status') != 'ok' or pair.get('coverage_verified') is not True:
        return False
    for side in SIDES:
        goalies = pair[side].get('goalies')
        if not isinstance(goalies, dict) or not goalies:
            return False
        if any(not isinstance(g, dict) or not periods_complete(g.get('periods'), goalie=True, require_danger=require_danger) for g in goalies.values()):
            return False
    return True


def document_matches(document, schedule):
    return isinstance(document, dict) and document.get('schema_version') == 1 and document.get('date') == schedule['date'] and isinstance(document.get('games'), dict)


def plan(schedule, documents, now):
    validate_schedule(schedule, now)
    pending = [g for g in schedule['games'] if instant(g['startTimeUTC']) > now]
    result = {}
    for name in FILES:
        document = documents.get(name)
        good_document = document_matches(document, schedule)
        missing = [str(g['id']) for g in pending if not good_document or not complete(name, document['games'].get(str(g['id'])), g)]
        result[name] = {'needed': bool(missing), 'game_ids': missing,
                        'reason': 'Cobertura incompleta en encuentros pendientes' if missing else
                                  'Sin encuentros pendientes' if not pending else 'Cobertura completa; sin descarga'}
    return result


def preserve_started(name, old, new, schedule, finished):
    if not document_matches(new, schedule):
        raise ValueError('El actualizador devolvió otra jornada o un formato inesperado')
    if instant(new.get('updated_at')) > finished + timedelta(minutes=5):
        raise ValueError('El actualizador devolvió una fecha futura')
    new = copy.deepcopy(new)
    preserved = dict(old.get('coverage_retry_preserved', {})) if document_matches(old, schedule) else {}
    for game in schedule['games']:
        if instant(game['startTimeUTC']) > finished:
            if not matches(name, new['games'].get(str(game['id'])), game):
                raise ValueError('El actualizador devolvió un encuentro pendiente sin correspondencia')
            continue
        gid = str(game['id'])
        pair = old['games'].get(gid) if document_matches(old, schedule) else None
        if matches(name, pair, game):
            new['games'][gid] = copy.deepcopy(pair)
            if name == 'goalies':
                new['games'][gid]['frozen'] = True
            if gid not in preserved:
                preserved[gid] = {'observed_at': pair.get('observed_at') or old.get('updated_at'),
                                  'source': old.get('source'), 'sources': pair.get('sources') or old.get('sources')}
        else:
            # Una descarga posterior al inicio no reconstruye una captura ausente.
            new['games'].pop(gid, None)
    new['coverage_verified'] = all(complete(name, new['games'].get(str(g['id'])), g, require_danger=False) for g in schedule['games'])
    if name == 'goalies':
        new['danger_coverage_verified'] = all(complete(name, new['games'].get(str(g['id'])), g) for g in schedule['games'])
    if preserved:
        new['coverage_retry_preserved'] = preserved
    new['coverage_retry_checked_at'] = finished.isoformat()
    return new


def invoke(root, script):
    subprocess.run([sys.executable, str(root / 'scripts' / script)], cwd=root, check=True, timeout=150)


def retry(root, clock=None, runner=None):
    clock = clock or (lambda: datetime.now(timezone.utc))
    runner = runner or invoke
    schedule = read_json(root / 'data/nhl/schedule.json')
    documents = {}
    for name in FILES:
        try:
            documents[name] = read_json(root / f'data/nhl/{name}.json')
        except (ValueError, OSError):
            documents[name] = None
            print(f'::warning::{name}: archivo no legible; se evaluará su recuperación', flush=True)
    first = plan(schedule, documents, clock())
    report = {'checked_at': clock().isoformat(), 'date': schedule['date'], 'plan': first, 'results': {}}
    failures = []
    for name, script in FILES.items():
        pending = plan(schedule, documents, clock())[name]
        if not pending['needed']:
            report['results'][name] = {'status': 'skipped', 'reason': pending['reason']}
            print(f"{name}: {pending['reason']}", flush=True)
            continue
        path = root / f'data/nhl/{name}.json'
        original = path.read_bytes() if path.exists() else None
        try:
            print(f"{name}: reintento para {', '.join(pending['game_ids'])}", flush=True)
            # El hijo puede escribir su archivo. Se restaura primero la copia anterior,
            # incluso si el hijo falla; solo se publica después de validar y congelar.
            try:
                runner(root, script)
                candidate = read_json(path)
            finally:
                if original is None:
                    path.unlink(missing_ok=True)
                else:
                    path.write_bytes(original)
            finished = clock()
            result = preserve_started(name, documents[name], candidate, schedule, finished)
            write_atomic(path, result)
            documents[name] = result
            remaining = plan(schedule, documents, finished)[name]
            report['results'][name] = {'status': 'updated', 'pending_game_ids': remaining['game_ids'],
                                        'coverage_verified': result['coverage_verified']}
            if remaining['needed']:
                print(f"::warning::{name}: la fuente sigue incompleta; se conserva la advertencia y se revisará en el siguiente horario", flush=True)
            else:
                print(f"{name}: cobertura completa para los encuentros pendientes", flush=True)
        except Exception as error:
            failures.append(name)
            report['results'][name] = {'status': 'error', 'error': str(error)[:350]}
            print(f"::error::{name}: {type(error).__name__}: {error}", flush=True)
    report['finished_at'] = clock().isoformat()
    report['failures'] = failures
    write_atomic(root / 'diagnostics/nhl-coverage-retry.json', report)
    return 1 if failures else 0


def main():
    if os.environ.get('GITHUB_ACTIONS') != 'true':
        raise SystemExit('Ejecutar Reintentar cobertura estadística NHL desde GitHub Actions.')
    return retry(ROOT)


if __name__ == '__main__':
    raise SystemExit(main())
