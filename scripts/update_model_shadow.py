"""Pronósticos experimentales congelados para evaluación prospectiva, sin recomendaciones."""
import copy
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
from zoneinfo import ZoneInfo

from audit_model_history import decode_document, git, instant
from build_model_candidate import current_candidate, dataset
from model_base import VERSION, aggregate_scores, finite, predict
from update_lineups import atomic_json
from update_model_registry import same_fixture, status as registry_status

ROOT = Path(__file__).resolve().parents[1]
PATH = 'data/nhl/model_shadow.json'
OUT = ROOT / 'diagnostics/model-shadow'


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def valid_prediction(prediction):
    try:
        values = [prediction[k] for k in ('p_home', 'p_away', 'baseline_equal', 'baseline_home_only')]
        return (prediction['version'] == VERSION and prediction['scope'] == 'final_including_ot_so' and
                prediction['game_type'] == 2 and prediction['confidence'] is None and
                all(finite(v) and 0 <= v <= 1 for v in values) and
                abs(prediction['p_home'] + prediction['p_away'] - 1) < 1e-12 and prediction['baseline_equal'] == .5 and
                instant(prediction['training_cutoff']) <= instant(prediction['generated_at']) < instant(prediction['start_time_utc']) and
                instant(prediction['input_available_at']) < instant(prediction['generated_at']))
    except (KeyError, TypeError, ValueError):
        return False


def valid_publication(entry):
    body, publication = entry.get('prediction'), entry.get('publication')
    try:
        return bool(body and valid_prediction(body) and entry['prediction_sha256'] == digest(body) and
                    publication and re.fullmatch(r'[0-9a-f]{40}', publication['commit']) and
                    instant(body['generated_at']).replace(microsecond=0) <= instant(publication['committed_at']) < instant(body['start_time_utc']))
    except (KeyError, TypeError, ValueError):
        return False


def valid_result(body, result):
    try:
        home, away, y = result['home_final_score'], result['away_final_score'], result['home_win_including_ot_so']
        return (same_fixture(body, result) and type(home) is int and type(away) is int and min(home, away) >= 0 and
                home != away and type(y) is int and y == int(home > away) and
                instant(result['document_updated_at']) >= instant(body['start_time_utc']) and
                instant(result['committed_at']) >= instant(body['start_time_utc']))
    except (KeyError, TypeError, ValueError):
        return False


def valid_model_reference(body, models):
    try:
        model = models[body['model_id']]
        return (digest(model) == body['model_id'] and model['version'] == body['version'] and
                model['training_sha256'] == body['training_sha256'] and body['game_id'] not in model['training_game_ids'] and
                abs(predict(model, body['features']) - body['p_home']) < 1e-12 and
                abs(model['baseline_home_only'] - body['baseline_home_only']) < 1e-12)
    except (KeyError, TypeError, ValueError):
        return False


def advance(previous, registry, candidate, rows, schedule, now, publication, source_head):
    ledger = copy.deepcopy(previous)
    lookup = {row['game_id']: row for row in rows}
    games = {str(game['id']): game for game in schedule['games']}
    for gid, entry in ledger['games'].items():
        body = entry['prediction']
        if not valid_prediction(body) or digest(body) != entry['prediction_sha256'] or not valid_model_reference(body, ledger['models']):
            raise ValueError('Predicción guardada incompatible o modificada: ' + gid)
        if entry.get('publication') is None:
            entry['publication'] = copy.deepcopy(publication)
        current = games.get(gid)
        ref = registry['games'].get(gid)
        if ref and (not same_fixture(ref, body) or ref.get('fixture_change_detected')):
            entry['timing_review'] = 'Cambio de horario o identidad; se conserva el pronóstico original.'
        early_live = current and current.get('gameState') in {'LIVE', 'CRIT', 'FINAL', 'OFF'} and now < instant(body['start_time_utc'])
        if early_live:
            entry['timing_review'] = 'Inicio anterior al programado; requiere comprobar el corte real.'
        if now >= instant(body['start_time_utc']) or early_live or entry.get('timing_review'):
            entry['frozen'] = True
            entry.setdefault('frozen_at', now.isoformat())
            entry['publication_status'] = 'published_before_start' if valid_publication(entry) else 'late_or_unverified_publication'
    for forecast in candidate['predictions']:
        gid = forecast['game_id']
        old, record, row, game = ledger['games'].get(gid), registry['games'].get(gid), lookup.get(gid), games.get(gid)
        if old and (old.get('frozen') or old.get('timing_review')):
            continue
        if not all((record, row, game)) or record.get('fixture_change_detected') or record.get('result') is not None:
            continue
        start = instant(record['start_time_utc'])
        if (game.get('gameState') not in {'FUT', 'PRE'} or game.get('gameScheduleState') == 'PPD' or
                now + timedelta(seconds=90) >= start or instant(forecast['start_time_utc']) != start):
            continue
        matching = [model for model in candidate['models'] if model['training_sha256'] == forecast['training_sha256']]
        if len(matching) != 1:
            raise ValueError('No existe un modelo único para el candidato: ' + gid)
        model = matching[0]
        if gid in model['training_game_ids'] or len(set(model['training_game_ids'])) != model['training_games']:
            raise ValueError('El objetivo figura en el entrenamiento o hay duplicados')
        stable_model = {key: value for key, value in model.items() if key not in {'trained_at', 'training_cutoff'}}
        model_id = digest(stable_model)
        ledger['models'][model_id] = stable_model
        body = copy.deepcopy(forecast)
        body.update({key: record[key] for key in ('season', 'game_type', 'away_team_id', 'home_team_id')})
        body.update(model_id=model_id, training_cutoff=model['training_cutoff'], input_available_at=row['input_available_at'],
                    features=row['x'], feature_names=row['feature_names'], sources=copy.deepcopy(row['sources']),
                    source_head=source_head, status='experimental_shadow_prediction')
        if not valid_prediction(body) or instant(body['generated_at']) > now or not valid_model_reference(body, ledger['models']):
            raise ValueError('Candidato sin corte, probabilidades o formato válido: ' + gid)
        ledger['games'][gid] = dict(prediction=body, prediction_sha256=digest(body), publication=None,
                                    publication_status='awaiting_commit_verification', frozen=False, result=None)
    # Adjuntar resultados nunca altera el cuerpo ni el hash del pronóstico.
    for gid, entry in ledger['games'].items():
        record = registry['games'].get(gid)
        result = record.get('result') if record else None
        if not result or not entry.get('frozen'):
            continue
        if record.get('result_discrepancy') or not valid_result(entry['prediction'], result):
            entry['result_review'] = 'Resultado o identidad pendientes de revisión'
            continue
        y = result.get('home_win_including_ot_so')
        if type(y) is not int or y not in (0, 1):
            entry['result_review'] = 'Etiqueta final no válida'
            continue
        if entry.get('result') and entry['result']['home_win_including_ot_so'] != y:
            entry['result_review'] = 'El resultado cambió; se conserva el anterior'
            continue
        entry['result'] = copy.deepcopy(result)
    ledger.update(updated_at=now.isoformat(), latest_candidate_issues=candidate['issues'],
                  latest_candidate_generated_at=candidate['generated_at'],
                  latest_training_games=max((model['training_games'] for model in candidate['models']), default=None))
    return ledger


def evaluate(ledger):
    rows = []
    for gid, entry in ledger['games'].items():
        if (not entry.get('frozen') or not valid_publication(entry) or entry.get('timing_review') or
                entry.get('result_review') or entry.get('result') is None):
            continue
        body, result = entry['prediction'], entry['result']
        if not valid_result(body, result) or not valid_model_reference(body, ledger['models']):
            continue
        rows.append(dict(game_id=gid, target_day=instant(body['start_time_utc']).astimezone(ZoneInfo('America/Caracas')).date().isoformat(),
                         p_home=body['p_home'], baseline_equal=body['baseline_equal'], baseline_home_only=body['baseline_home_only'],
                         y=result['home_win_including_ot_so'], kind='frozen_prospective_shadow_prediction'))
    return dict(kind='prospective_published_predictions_only', observations=rows, metrics=aggregate_scores(rows),
                note='No incluye simulaciones retrospectivas, candidatos de artefactos antiguos ni ajustes de entrenamiento.')


def make_status(ledger, registry, schedule, now):
    state = registry_status(registry, schedule, now)
    evaluation = evaluate(ledger)
    entries = list(ledger['games'].values())
    state.update(phase='shadow_evaluation', model_version=VERSION, shadow_schema_version=1,
                 brier_score=evaluation['metrics']['brier_model'], calibration=evaluation['metrics']['calibration'],
                 validation_status='Validación pendiente', evaluation=evaluation['metrics'],
                 note='Seguimiento experimental de victoria final con OT/SO; no se han activado recomendaciones ni pronósticos en la ficha.')
    state['counts'].update(shadow_predictions=len(entries), shadow_frozen=sum(e.get('frozen') is True for e in entries),
                           shadow_scored=len(evaluation['observations']), predictions_evaluated=len(evaluation['observations']),
                           shadow_publication_errors=sum(e.get('publication_status') == 'late_or_unverified_publication' for e in entries),
                           shadow_review_cases=sum(bool(e.get('timing_review') or e.get('result_review')) for e in entries))
    return state, evaluation


def main():
    if os.environ.get('GITHUB_ACTIONS') != 'true':
        raise SystemExit('Ejecutar seguimiento y pruebas desde GitHub Actions.')
    registry_path = ROOT / 'data/nhl/model_registry.json'
    registry = decode_document(registry_path.read_bytes())
    if registry.get('registry_version') != 1:
        raise ValueError('Registro no compatible')
    schedule = decode_document(git('show', 'HEAD:data/nhl/schedule.json'))
    previous = decode_document(git('show', 'HEAD:' + PATH, optional=True))
    if previous is None:
        previous = dict(schema_version=1, model_version=VERSION, games={}, models={})
    if previous.get('schema_version') != 1 or previous.get('model_version') != VERSION:
        raise ValueError('El seguimiento pertenece a otra versión: requiere migración explícita')
    stamp = git('log', '-1', '--format=%H%x09%cI', 'HEAD', '--', PATH).decode().strip()
    publication = None
    if stamp:
        sha, time = stamp.split('\t')
        publication = dict(commit=sha, committed_at=time)
    built = dataset(registry)
    candidate = current_candidate(built['rows'], schedule, datetime.now(timezone.utc))
    ledger = advance(previous, registry, candidate, built['rows'], schedule, datetime.now(timezone.utc), publication,
                     git('rev-parse', 'HEAD').decode().strip())
    state, evaluation = make_status(ledger, registry, schedule, datetime.now(timezone.utc))
    for gid in ledger['games']:
        if gid in registry['games']:
            registry['games'][gid]['prediction_ref'] = dict(path=PATH, game_id=gid, version=VERSION)
    registry['predictions_status'] = 'Experimental predictions stored separately in model_shadow.json'
    registry['prediction_registry_path'] = PATH
    atomic_json(ROOT / PATH, ledger)
    atomic_json(registry_path, registry)
    atomic_json(ROOT / 'data/nhl/model_status.json', state)
    atomic_json(OUT / 'report.json', dict(status=state, evaluation=evaluation, dataset_rejections=built['rejected'],
                                         candidate_issues=candidate['issues']))
    text = '# Seguimiento experimental del modelo NHL\n\nValidación pendiente.\n\n' + '\n'.join(
        '- ' + key + ': ' + str(value) for key, value in state['counts'].items() if key.startswith('shadow_')) + '\n\nSolo se evalúan pronósticos congelados y publicados antes del inicio.\n'
    (OUT / 'summary.md').write_text(text, encoding='utf-8')
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as stream:
            stream.write(text)
    print(json.dumps(state['counts'], ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
