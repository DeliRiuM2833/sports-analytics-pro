"""Conservar referencias exactas de entradas NHL y resultados, sin producir predicciones."""
import argparse
import copy
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
from zoneinfo import ZoneInfo

from audit_model_history import INPUTS, INPUT_DOCUMENT_MAX_BYTES, DEFAULT_DOCUMENT_MAX_BYTES, audit, decode_document, decode_source_document, final_result, git, instant, pregame_evidence
from player_sources import request_json
from update_lineups import atomic_json

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = 'data/nhl/model_registry.json'
STATUS = 'data/nhl/model_status.json'
OUT = ROOT / 'diagnostics/model-registry'


def fixture(game):
    return dict(game_id=str(game['id']), start_time_utc=game['startTimeUTC'], season=game.get('season'),
                game_type=game.get('gameType'), away_team_id=game['awayTeam']['id'], home_team_id=game['homeTeam']['id'])


def same_fixture(a, b):
    return all(a.get(k) == b.get(k) for k in ('game_id', 'start_time_utc', 'season', 'game_type', 'away_team_id', 'home_team_id'))


def recover_history(previous, report):
    result = copy.deepcopy(previous)
    for row in report['games']:
        gid = row['game_id']
        if gid in result['games']:
            continue
        evidence, label = row['input_evidence'], row['final_result']
        ref = label or next(iter(evidence.values()), None)
        if ref is None:
            continue
        keys = ('game_id', 'start_time_utc', 'season', 'game_type', 'away_team_id', 'home_team_id')
        result['games'][gid] = {**{key: ref[key] for key in keys}, 'kind': 'recovered_inputs', 'frozen': True,
                                'capture': None, 'recovered_input_evidence': copy.deepcopy(evidence),
                                'result': copy.deepcopy(label), 'prediction': None,
                                'review': 'Recuperado de Git: disponibilidad temporal; calidad y versiones pendientes.'}
    result['history_recovery'] = dict(updated_at=report['updated_at'], head=report['head'],
                                      complete_within_scope=report['history_scan_complete_within_scope'], counts=report['counts'])
    return result


def publication_valid(entry):
    capture, published = entry.get('capture'), entry.get('capture_publication')
    try:
        return bool(capture and published and published.get('commit') and
                    instant(capture['captured_at']) < instant(entry['start_time_utc']) and
                    instant(published['committed_at']) < instant(entry['start_time_utc']) and
                    instant(capture['captured_at']).replace(microsecond=0) <= instant(published['committed_at']))
    except (ValueError, KeyError, TypeError):
        return False


def advance(previous, schedule, evidence_by_game, now, previous_publication=None):
    """Las entradas congeladas no se regeneran con información posterior."""
    result = copy.deepcopy(previous)
    # Asocia cada captura de la ejecución anterior con el commit que realmente la contiene.
    for entry in result['games'].values():
        if entry.get('capture') and not entry.get('capture_publication'):
            entry['capture_publication'] = copy.deepcopy(previous_publication)
        if entry.get('kind') == 'prospective_inputs' and not entry.get('frozen') and now >= instant(entry['start_time_utc']):
            entry['frozen'] = True
            entry['publication_status'] = 'published_before_start' if publication_valid(entry) else 'late_or_unverified_publication'
    for game in schedule['games']:
        gid, ref = str(game['id']), fixture(game)
        old = result['games'].get(gid)
        if old and not same_fixture(old, ref):
            old['fixture_change_detected'] = True
            old['review'] = 'Cambio de horario o identidad: se conserva el registro y se requiere revisión.'
            continue
        early_live = game.get('gameState') not in {'FUT', 'PRE'} or game.get('gameScheduleState') == 'PPD'
        if now >= instant(ref['start_time_utc']) or early_live:
            if old and old.get('kind') == 'prospective_inputs' and not old.get('frozen'):
                old['frozen'] = True
                old['publication_status'] = 'published_before_start' if publication_valid(old) else 'late_or_unverified_publication'
            elif old is None:
                result['games'][gid] = {**ref, 'kind': 'no_pregame_capture', 'frozen': True, 'capture': None,
                                        'prediction': None, 'result': None, 'review': 'Sin captura previa; no se rellena después del inicio.'}
            continue
        # Reserva temporal: el registro publicado se verifica de nuevo en la ejecución siguiente.
        if now + timedelta(seconds=90) >= instant(ref['start_time_utc']):
            continue
        if old and old.get('frozen') and old.get('kind') != 'recovered_inputs':
            continue
        evidence, rejections = evidence_by_game.get(gid, ({}, {'capture': 'No se prepararon referencias'}))
        capture = dict(captured_at=now.isoformat(), inputs=copy.deepcopy(evidence), rejections=copy.deepcopy(rejections),
                       quality='Pendiente de revisión por variable; las referencias no certifican cobertura completa.')
        row = {**ref, 'kind': 'prospective_inputs', 'frozen': False, 'capture': capture, 'capture_publication': None,
               'publication_status': 'awaiting_commit_verification', 'prediction': None, 'result': None}
        if old:
            row['result'] = copy.deepcopy(old.get('result'))
            if old.get('recovered_input_evidence'):
                row['recovered_input_evidence'] = copy.deepcopy(old['recovered_input_evidence'])
        result['games'][gid] = row
    result['updated_at'] = now.isoformat()
    return result


def evidence_for_current(schedule):
    output = {str(g['id']): ({}, {}) for g in schedule['games']}
    for name in INPUTS:
        path = 'data/nhl/' + name + '.json'
        raw = git('show', 'HEAD:' + path, optional=True)
        try:
            doc = decode_source_document(name, raw)
        except (ValueError, TypeError) as error:
            for evidence, rejected in output.values():
                rejected[name] = 'unreadable_published_input: ' + str(error)
            continue
        provenance = git('log', '-1', '--format=%H%x09%cI', 'HEAD', '--', path).decode().strip()
        file_sha256 = hashlib.sha256(raw).hexdigest() if raw is not None else None
        for game in schedule['games']:
            evidence, rejected = output[str(game['id'])]
            if doc is None or not provenance:
                rejected[name] = 'missing_published_input'
                continue
            try:
                commit, committed_at = provenance.split('\t')
                value, reason = pregame_evidence(name, doc, game, committed_at)
                if value:
                    value.update(commit=commit, file_sha256=file_sha256,
                                 git_path=path, json_pointer='/games/' + str(game['id']))
                    evidence[name] = value
                else:
                    rejected[name] = reason
            except (ValueError, KeyError, TypeError, AttributeError) as error:
                rejected[name] = type(error).__name__ + ': ' + str(error)
    return output


def clear_resolved_result_error(entry, now):
    """Archivar un aviso de consulta solo si ya existe un resultado final válido.

    No cambia el resultado ni sus fechas, capturas, fuentes o predicciones.
    Una discrepancia o una etiqueta incompleta conserva su aviso activo.
    """
    label = entry.get('result')
    message = entry.get('result_error')
    if not isinstance(message, str) or not message or not isinstance(label, dict):
        return False
    if entry.get('result_discrepancy') or entry.get('fixture_change_detected'):
        return False
    history = entry.get('result_error_history', [])
    if not isinstance(history, list):
        return False
    try:
        if not same_fixture(entry, label):
            return False
        home, away, winner = label['home_final_score'], label['away_final_score'], label['home_win_including_ot_so']
        if (type(home) is not int or type(away) is not int or min(home, away) < 0 or home == away or
                type(winner) is not int or winner != int(home > away)):
            return False
        if label.get('finish') in {'OT', 'SO'} and abs(home - away) != 1:
            return False
        if label.get('source') not in {'NHL schedule', 'https://api-web.nhle.com/v1/gamecenter/' + entry['game_id'] + '/boxscore'}:
            return False
        times = [instant(label['document_updated_at']), instant(label['committed_at'])]
        if label.get('observed_at'):
            times.append(instant(label['observed_at']))
        if min(times) < instant(entry['start_time_utc']) or max(times) > now + timedelta(seconds=5):
            return False
    except (KeyError, ValueError, TypeError):
        return False
    entry['result_error_history'] = history + [dict(message=message, last_check=entry.get('last_result_check'),
        resolved_at=now.isoformat(), resolution='accepted_final_result_already_present')]
    entry.pop('result_error')
    return True


def accept_result(entry, game, checked_at, source):
    if str(game.get('id')) != entry['game_id'] or not same_fixture(entry, fixture(game)):
        raise ValueError('Resultado de otro encuentro, temporada o inicio')
    label = final_result(game, {'updated_at': checked_at}, checked_at)
    if label is None:
        return False
    label['source'] = source
    label['observed_at'] = checked_at
    old = entry.get('result')
    if old and any(old.get(k) != label.get(k) for k in ('home_final_score', 'away_final_score', 'home_win_including_ot_so')):
        entry['result_discrepancy'] = dict(previous=copy.deepcopy(old), later_observation=label)
        return False
    entry['result'] = label
    clear_resolved_result_error(entry, instant(checked_at))
    return True


def resolve_results(registry, schedule, now, fetch=request_json, limit=10):
    current = {str(g['id']): g for g in schedule['games']}
    for gid, entry in registry['games'].items():
        if entry.get('result'):
            clear_resolved_result_error(entry, now)
            continue
        if entry.get('fixture_change_detected'):
            continue
        game = current.get(gid)
        if game and game.get('gameState') in {'OFF', 'FINAL'}:
            try:
                accept_result(entry, game, schedule['updated_at'], 'NHL schedule')
            except (ValueError, KeyError, TypeError) as error:
                entry['result_error'] = str(error)
    pending = [e for e in registry['games'].values() if not e.get('result') and not e.get('fixture_change_detected') and
               now >= instant(e['start_time_utc']) + timedelta(hours=2) and
               (not e.get('last_result_check') or now - instant(e['last_result_check']) >= timedelta(hours=2))]
    pending.sort(key=lambda e: (e.get('last_result_check') or '', e['start_time_utc']))
    for entry in pending[:limit]:
        url = 'https://api-web.nhle.com/v1/gamecenter/' + entry['game_id'] + '/boxscore'
        entry['last_result_check'] = now.isoformat()
        try:
            game, meta = fetch(url)
            checked_at = meta['checked_at']
            if accept_result(entry, game, checked_at, url):
                entry.pop('result_error', None)
            else:
                entry['result_error'] = 'Resultado final aún no disponible o discrepante; permanece pendiente.'
        except Exception as error:
            entry['result_error'] = type(error).__name__ + ': ' + str(error)


def status(registry, schedule, now):
    rows = list(registry['games'].values())
    def inputs(e):
        return (e.get('capture') or {}).get('inputs', e.get('recovered_input_evidence', {}))
    return dict(schema_version=1, registry_version=1, date=schedule['date'], updated_at=now.isoformat(),
                phase='history_accumulation', target='winner_including_ot_so', validation_status='Validación pendiente',
                model_version=None, brier_score=None, mae=None, calibration=None, confidence=None,
                counts=dict(registered_games=len(rows), with_final_result=sum(e.get('result') is not None for e in rows),
                            recovered_games=sum(e.get('kind') == 'recovered_inputs' for e in rows),
                            prospective_frozen=sum(e.get('kind') == 'prospective_inputs' and e.get('frozen') and publication_valid(e) for e in rows),
                            all_input_refs_and_result=sum(set(inputs(e)) == set(INPUTS) and e.get('result') is not None and
                                                          all(same_fixture(e, ref) for ref in inputs(e).values()) for e in rows),
                            result_errors=sum(bool(e.get('result_error')) for e in rows),
                            input_read_errors=sum(any(str(reason).startswith('unreadable_published_input:') for reason in
                                (e.get('capture') or {}).get('rejections', {}).values()) for e in rows),
                            fixture_changes=sum(bool(e.get('fixture_change_detected')) for e in rows),
                            unverified_publications=sum(e.get('publication_status') == 'late_or_unverified_publication' for e in rows),
                            predictions_evaluated=None),
                freshness_minutes=90, registry_updated_at=registry['updated_at'],
                input_read_policy=dict(default_max_bytes=DEFAULT_DOCUMENT_MAX_BYTES,
                    source_max_bytes=INPUT_DOCUMENT_MAX_BYTES, on_error='retain_rejection_and_other_valid_sources'),
                note='Referencias exactas a datos en Git; calidad por variable pendiente. Capturas recuperadas y nuevas se distinguen. No existen probabilidades modeladas en esta fase.')


def main():
    if os.environ.get('GITHUB_ACTIONS') != 'true':
        raise SystemExit('Ejecutar el registro y sus pruebas desde GitHub Actions.')
    parser = argparse.ArgumentParser()
    parser.add_argument('--recover-history', action='store_true')
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    schedule = decode_document(git('show', 'HEAD:data/nhl/schedule.json'))
    if schedule['date'] != now.astimezone(ZoneInfo('America/Caracas')).date().isoformat():
        raise ValueError('Actualizar primero el calendario de Caracas; se conserva el registro anterior.')
    age = now - instant(schedule['updated_at'])
    if age < -timedelta(seconds=5) or age > timedelta(hours=3):
        raise ValueError('Calendario futuro o sin renovar durante más de tres horas; se conserva el registro anterior.')
    previous = decode_document(git('show', 'HEAD:' + REGISTRY, optional=True))
    if previous is None:
        previous = dict(schema_version=1, registry_version=1, games={})
    if previous.get('schema_version') != 1 or previous.get('registry_version') != 1:
        raise ValueError('Formato de registro no compatible; no se sobrescribe.')
    previous_commit = git('log', '-1', '--format=%H%x09%cI', 'HEAD', '--', REGISTRY).decode().strip()
    publication = None
    if previous_commit:
        sha, timestamp = previous_commit.split('\t')
        publication = dict(commit=sha, committed_at=timestamp)
    OUT.mkdir(parents=True, exist_ok=True)
    if args.recover_history:
        report = audit(1000)
        atomic_json(OUT / 'history-recovery.json', report)
        previous = recover_history(previous, report)
    now = datetime.now(timezone.utc)
    registry = advance(previous, schedule, evidence_for_current(schedule), now, publication)
    resolve_results(registry, schedule, now)
    registry['updated_at'] = datetime.now(timezone.utc).isoformat()
    registry['predictions_status'] = 'Not implemented; input records only'
    view = status(registry, schedule, datetime.now(timezone.utc))
    atomic_json(ROOT / REGISTRY, registry)
    atomic_json(ROOT / STATUS, view)
    atomic_json(OUT / 'status.json', view)
    text = '# Registro del modelo NHL\n\nValidación pendiente. Victoria final con OT/SO.\n\n' + '\n'.join(
        '- ' + key + ': ' + ('—' if value is None else str(value)) for key, value in view['counts'].items()) + '\n\nBrier: — · MAE: — · Calibración: pendiente.\n'
    (OUT / 'summary.md').write_text(text, encoding='utf-8')
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as stream:
            stream.write(text)
    print(json.dumps(view['counts'], ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
