"""Seguimiento prospectivo de probabilidades de totales finales; ejecutar desde Actions."""
import copy
from datetime import datetime, timedelta, timezone
import json
import math
import os
from pathlib import Path
import re
from zoneinfo import ZoneInfo

from audit_model_history import decode_document, git, instant
from build_goals_candidate import goal_dataset, registry_label_publications
from build_totals_candidate import current_candidate, totals_dataset
from build_model_candidate import identity, read_git
from model_base import finite
from model_totals import VERSION, SCOPE, LINE_KEYS, CLASS_LABELS, MIN_TRAIN, MIN_PER_CLASS, aggregate_scores, markets, predict, valid_markets
from update_lineups import atomic_json
from update_model_registry import same_fixture
from update_model_shadow import digest, valid_result

ROOT = Path(__file__).resolve().parents[1]
PATH = 'data/nhl/model_totals_shadow.json'
OUT = ROOT / 'diagnostics/totals-shadow'



def empty_ledger():
    return dict(schema_version=1, model_version=VERSION, scope=SCOPE, games={}, models={})


def close_markets(a,b):
    return valid_markets(a) and valid_markets(b) and all(math.isclose(a[k][side],b[k][side],rel_tol=0,abs_tol=1e-12) for k in LINE_KEYS for side in ('over','under'))


def valid_prediction(body):
    try:
        return (body['model_version']==VERSION and body['scope']==SCOPE and body['game_type']==2 and
            body['confidence'] is None and body['probability_interval'] is None and
            close_markets(body['totals_probabilities'],markets(body['class_probabilities'])) and
            all(0<body['totals_probabilities'][k][side]<1 for k in LINE_KEYS for side in ('over','under')) and
            valid_markets(body['baseline_uniform']) and valid_markets(body['baseline_constant']) and
            instant(body['input_available_at'])<instant(body['generated_at']) and
            instant(body['training_cutoff'])<=instant(body['generated_at'])<instant(body['start_time_utc'])-timedelta(seconds=90))
    except (KeyError,TypeError,ValueError):
        return False


def valid_model_reference(body,models):
    try:
        model=models[body['model_id']]
        if (digest(model)!=body['model_id'] or model['version']!=VERSION or model['scope']!=SCOPE or
            model['training_sha256']!=body['training_sha256'] or body['game_id'] in model['training_game_ids'] or
            len(set(model['training_game_ids']))!=model['training_games'] or model['training_games']<MIN_TRAIN or
            list(model['lines'])!=[4.5,5.5,6.5] or set(model['class_counts'])!=set(CLASS_LABELS) or
            not all(type(n) is int and n>=MIN_PER_CLASS for n in model['class_counts'].values()) or
            sum(model['class_counts'].values())!=model['training_games']):
            return False
        predicted=predict(model,body['features'])
        return (close_markets(predicted['totals_probabilities'],body['totals_probabilities']) and
            len(body['class_probabilities'])==4 and
            all(math.isclose(a,b,rel_tol=0,abs_tol=1e-12) for a,b in zip(predicted['class_probabilities'],body['class_probabilities'])) and
            body['baseline_uniform']==model['baseline_uniform'] and body['baseline_constant']==model['baseline_constant'] and
            body['extrapolation']==predicted['extrapolation'])
    except (KeyError,TypeError,ValueError,OverflowError):
        return False


def valid_publication(entry):
    body, publication = entry.get('prediction'), entry.get('publication')
    try:
        return bool(body and valid_prediction(body) and digest(body) == entry['prediction_sha256'] and publication and
            publication['prediction_sha256'] == entry['prediction_sha256'] and re.fullmatch(r'[0-9a-f]{40}', publication['commit']) and
            instant(body['generated_at']).replace(microsecond=0) <= instant(publication['committed_at']) and
            instant(publication['committed_at']) + timedelta(seconds=1) <= instant(body['start_time_utc']))
    except (KeyError, TypeError, ValueError):
        return False


def publication_evidence(previous):
    """Primera publicación exacta de cuerpos pendientes, no de la última edición del archivo."""
    pending = {gid: e['prediction_sha256'] for gid, e in previous['games'].items() if e.get('publication') is None}
    if not pending:
        return {}
    found = {}
    for gid, sha in pending.items():
        # El SHA del cuerpo es único por partido y versión. Git localiza sus cambios,
        # sin confundir una edición posterior de metadatos con la primera publicación.
        versions = git('log', '--first-parent', '--format=%H', '-S', sha, 'HEAD', '--', PATH).decode().splitlines()
        for commit in reversed(versions):
            document, _, stamp = read_git(commit, 'model_totals_shadow')
            saved = document.get('games', {}).get(gid, {})
            if saved.get('prediction_sha256') == sha and digest(saved.get('prediction')) == sha:
                found[gid] = dict(commit=commit, committed_at=stamp, prediction_sha256=sha)
                break
    return found


def advance(previous, registry, candidate, rows, schedule, now, publications, source_head):
    ledger = copy.deepcopy(previous)
    if ledger.get('schema_version') != 1 or ledger.get('model_version') != VERSION or ledger.get('scope') != SCOPE:
        raise ValueError('Versión del seguimiento de totales incompatible; requiere migración explícita')
    games = {str(g['id']): g for g in schedule['games']}
    lookup = {r['game_id']: r for r in rows}
    for gid, entry in ledger['games'].items():
        body = entry['prediction']
        if (body['game_id'] != gid or not valid_prediction(body) or digest(body) != entry['prediction_sha256'] or
                not valid_model_reference(body, ledger['models'])):
            raise ValueError('Proyección de totales modificada o incompatible: ' + gid)
        if entry.get('publication') is None:
            entry['publication'] = copy.deepcopy(publications.get(gid))
        record, game = registry['games'].get(gid), games.get(gid)
        if record and (not same_fixture(record, body) or record.get('fixture_change_detected')):
            entry['timing_review'] = 'Horario o identidad cambiados; se conserva la proyección original.'
        if game and (not same_fixture(identity(game), body) or game.get('gameScheduleState') == 'PPD'):
            entry['timing_review'] = 'El calendario cambió o aplazó el encuentro; requiere revisión.'
        early_live = game and game.get('gameState') in {'LIVE', 'CRIT', 'FINAL', 'OFF'} and now < instant(body['start_time_utc'])
        if early_live:
            entry['timing_review'] = 'Inicio anterior al programado; corte real pendiente de comprobar.'
        if now >= instant(body['start_time_utc']) or early_live or entry.get('timing_review'):
            entry['frozen'] = True
            entry.setdefault('frozen_at', now.isoformat())
        entry['publication_status'] = ('published_before_start' if valid_publication(entry) else
            'late_or_unverified_publication' if entry.get('frozen') or entry.get('publication') else 'awaiting_commit_verification')

    for forecast in candidate['predictions']:
        gid = forecast['game_id']
        # Primera proyección elegible por encuentro y versión; nunca se reemplaza.
        if gid in ledger['games']:
            continue
        record, row, game = registry['games'].get(gid), lookup.get(gid), games.get(gid)
        if not all((record, row, game)) or record.get('fixture_change_detected') or record.get('result') is not None:
            continue
        if (not same_fixture(identity(game), record) or forecast['start_time_utc'] != record['start_time_utc'] or
            game.get('gameType') != 2 or game.get('neutralSite') is True or game.get('gameState') not in {'FUT', 'PRE'} or
            game.get('gameScheduleState') == 'PPD' or now + timedelta(seconds=90) >= instant(record['start_time_utc'])):
            continue
        models = [m for m in candidate['models'] if m['training_sha256'] == forecast['training_sha256']]
        if len(models) != 1:
            raise ValueError('No hay un modelo único para la proyección de totales: ' + gid)
        model = models[0]
        stable = {k: v for k, v in model.items() if k not in {'training_cutoff', 'trained_at'}}
        model_id = digest(stable)
        ledger['models'][model_id] = stable
        body = copy.deepcopy(forecast)
        body.update({k: record[k] for k in ('season', 'game_type', 'home_team_id', 'away_team_id')})
        body.update(model_id=model_id, training_cutoff=model['training_cutoff'], input_available_at=row['input_available_at'],
                    features=copy.deepcopy(row['x_totals']), sources=copy.deepcopy(row['sources']), source_head=source_head,
                    baseline_uniform=copy.deepcopy(model['baseline_uniform']), baseline_constant=copy.deepcopy(model['baseline_constant']),
                    status='experimental_shadow_prediction')
        if not valid_prediction(body) or instant(body['generated_at']) > now or not valid_model_reference(body, ledger['models']):
            raise ValueError('Proyección de totales sin formato, modelo o corte válidos: ' + gid)
        ledger['games'][gid] = dict(prediction=body, prediction_sha256=digest(body), publication=None,
            publication_status='awaiting_commit_verification', frozen=False, result=None)

    for gid, entry in ledger['games'].items():
        record = registry['games'].get(gid)
        result = record.get('result') if record else None
        if result is None or not entry.get('frozen'):
            continue
        if (record.get('result_discrepancy') or not valid_result(entry['prediction'], result) or
            instant(result['document_updated_at']) > now + timedelta(seconds=5) or
            instant(result['committed_at']) > now + timedelta(seconds=5) or
            (result.get('finish') in {'OT', 'SO'} and abs(result['home_final_score'] - result['away_final_score']) != 1)):
            entry['result_review'] = 'Resultado final o identidad pendientes de revisión.'
            continue
        old = entry.get('result')
        if old and any(old[k] != result[k] for k in ('home_final_score', 'away_final_score')):
            entry['result_review'] = 'El marcador cambió; se conserva el resultado anterior.'
            continue
        if old is None:
            entry['result'] = copy.deepcopy(result)
    ledger.update(updated_at=now.isoformat(), latest_candidate_issues=candidate['issues'],
        latest_candidate_generated_at=candidate['generated_at'],
        latest_training_games=max((m['training_games'] for m in candidate['models']), default=None))
    ledger['latest_training_coverage']=copy.deepcopy(candidate.get('training_coverage',[]))
    return ledger


def evaluate(ledger):
    observations = []
    for gid, entry in ledger['games'].items():
        body, result = entry['prediction'], entry.get('result')
        if (not entry.get('frozen') or not valid_publication(entry) or entry.get('timing_review') or entry.get('result_review') or
            result is None or not valid_result(body, result) or not valid_model_reference(body, ledger['models'])):
            continue
        observations.append(dict(game_id=gid, target_day=instant(body['start_time_utc']).astimezone(ZoneInfo('America/Caracas')).date().isoformat(),
            total_goals=result['home_final_score']+result['away_final_score'], totals_probabilities=body['totals_probabilities'],
            baseline_uniform=body['baseline_uniform'], baseline_constant=body['baseline_constant'], kind='frozen_prospective_shadow_prediction'))
    return dict(kind='prospective_published_predictions_only', observations=observations, metrics=aggregate_scores(observations))


def make_status(ledger,schedule,now):
    evaluation=evaluate(ledger);entries=list(ledger['games'].values())
    state=dict(schema_version=1,phase='shadow_totals_evaluation',model_version=VERSION,scope=SCOPE,lines=[4.5,5.5,6.5],
        date=schedule['date'],updated_at=now.isoformat(),validation_status='Validación pendiente',
        evaluation_kind='prospective_published_predictions_only',
        counts=dict(registered=len(entries),frozen=sum(e.get('frozen') is True for e in entries),evaluated=len(evaluation['observations']),
            publication_errors=sum(e.get('publication_status')=='late_or_unverified_publication' for e in entries),
            review_cases=sum(bool(e.get('timing_review') or e.get('result_review')) for e in entries)),
        evaluation=evaluation['metrics'],latest_training_games=ledger.get('latest_training_games'),
        training_coverage=ledger.get('latest_training_coverage',[]),confidence=None,probability_interval=None,
        note='Probabilidades experimentales de totales finales con OT/SO; tres líneas no triplican los partidos.')
    return state,evaluation


def main():
    if os.environ.get('GITHUB_ACTIONS') != 'true':
        raise SystemExit('Ejecutar seguimiento y pruebas únicamente desde GitHub Actions.')
    registry = decode_document((ROOT / 'data/nhl/model_registry.json').read_bytes())
    if registry.get('schema_version') != 1 or registry.get('registry_version') != 1:
        raise ValueError('Registro no compatible')
    schedule = decode_document(git('show', 'HEAD:data/nhl/schedule.json'))
    previous = decode_document(git('show', 'HEAD:' + PATH, optional=True))
    if previous is None:
        previous = empty_ledger()
    built = totals_dataset(goal_dataset(registry, registry_label_publications(registry)))
    now = datetime.now(timezone.utc)
    candidate = current_candidate(built['rows'], schedule, now)
    ledger = advance(previous, registry, candidate, built['rows'], schedule, datetime.now(timezone.utc),
                     publication_evidence(previous), git('rev-parse', 'HEAD').decode().strip())
    state, evaluation = make_status(ledger, schedule, datetime.now(timezone.utc))
    atomic_json(ROOT / PATH, ledger)
    atomic_json(ROOT / 'data/nhl/model_totals_status.json', state)
    atomic_json(OUT / 'report.json', dict(status=state, evaluation=evaluation, dataset_rejections=built['rejected'],
        candidate_issues=candidate['issues']))
    text = '# Seguimiento experimental de totales NHL\n\nValidación pendiente.\n\n' + '\n'.join(
        '- ' + k + ': ' + str(v) for k, v in state['counts'].items()) + '\n\nSolo proyecciones guardadas antes del partido, congeladas y con publicación comprobada.\n'
    (OUT / 'summary.md').write_text(text, encoding='utf-8')
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as stream:
            stream.write(text)
    print(json.dumps(state['counts'], ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
