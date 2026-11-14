"""Diagnóstico manual de goles: solo escribe diagnostics/goals-candidate/."""
from collections import Counter
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
from zoneinfo import ZoneInfo

from audit_model_history import decode_document, git, instant
from build_model_candidate import assert_fixture, checked_source, dataset as winner_dataset, identity, read_git
from model_base import MIN_TRAIN, training_before
from model_goals import VERSION, fingerprint, fit, predict, temporal_evaluation
from update_lineups import atomic_json

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'diagnostics/goals-candidate'


def registry_label_publications(registry):
    """Disponibilidad real del resultado consultado por API, sin retrofecharlo."""
    needed = {gid: fingerprint(e['result']) for gid, e in registry['games'].items()
              if e.get('result') is not None and not e['result'].get('commit')}
    if not needed:
        return {}
    found = {}
    cache_path = ROOT / 'data/nhl/model_label_proofs.json'
    cache = decode_document(cache_path.read_bytes()) if cache_path.exists() else {}
    # El índice acelera la búsqueda; cada prueba se vuelve a contrastar con su commit.
    for gid, wanted in needed.items():
        proof = (cache or {}).get('results', {}).get(gid)
        if not proof or proof.get('label_sha256') != wanted:
            continue
        document, sha, stamp = read_git(proof['commit'], 'model_registry')
        label = document.get('games', {}).get(gid, {}).get('result')
        if label is None or fingerprint(label) != wanted or sha != proof['file_sha256']:
            raise ValueError('Índice de publicación incompatible con Git: ' + gid)
        found[gid] = dict(kind='archived_registry_result', commit=proof['commit'], file_sha256=sha,
            label_sha256=wanted, available_at=max(instant(stamp)+timedelta(seconds=1), instant(document['updated_at'])).isoformat())
    unresolved = {gid: sha for gid, sha in needed.items() if gid not in found}
    if not unresolved:
        return found
    # Sin truncar en 1000 revisiones: el índice conserva los resultados ya comprobados.
    versions = git('log', '--first-parent', '--format=%H%x09%cI', 'HEAD', '--',
                   'data/nhl/model_registry.json').decode().splitlines()
    earliest = min(instant(registry['games'][gid]['result'].get('observed_at') or
                           registry['games'][gid]['result'].get('document_updated_at'))
                   for gid in unresolved).replace(microsecond=0)
    for revision in reversed(versions):
        parts = revision.split('\t')
        commit = parts[0]
        if len(parts) == 2 and instant(parts[1]) < earliest:
            continue
        document, sha, stamp = read_git(commit, 'model_registry')
        for gid, wanted in unresolved.items():
            entry = document.get('games', {}).get(gid, {})
            label = entry.get('result')
            if gid not in found and label is not None and fingerprint(label) == wanted:
                found[gid] = dict(kind='archived_registry_result', commit=commit, file_sha256=sha,
                                  label_sha256=wanted,
                                  available_at=max(instant(stamp) + timedelta(seconds=1), instant(document['updated_at'])).isoformat())
        if all(gid in found for gid in unresolved):
            break
    return found


def goal_dataset(registry, publications, reader=read_git):
    original = winner_dataset(registry, reader)
    rows, rejected = [], list(original['rejected'])
    for row in original['rows']:
        gid = row['game_id']
        entry = registry['games'][gid]
        try:
            refs = (entry.get('capture') or {}).get('inputs', entry.get('recovered_input_evidence', {}))
            advanced, pair, _ = checked_source(entry, 'advanced', refs['advanced'], reader)
            metrics = {s: pair[s]['periods']['season']['metrics'] for s in ('home', 'away')}
            own_home = .5 * (metrics['home']['xgf_per60'] + metrics['away']['xga_per60'])
            own_away = .5 * (metrics['away']['xgf_per60'] + metrics['home']['xga_per60'])
            if instant(row['input_available_at']) >= instant(row['start_time_utc']) - timedelta(seconds=90):
                raise ValueError('Variables sin margen prepartido de 90 segundos')
            label = entry.get('result')
            goals, evidence = None, None
            label_available = row['label_available_at']
            if label is not None:
                # winner_dataset ya verificó identidad, marcador, ganador y sello de la etiqueta.
                goals = dict(home=label['home_final_score'], away=label['away_final_score'])
                if label.get('finish') in {'OT', 'SO'} and abs(goals['home'] - goals['away']) != 1:
                    raise ValueError('Final OT/SO incompatible con diferencia de un gol')
                if label.get('commit'):
                    evidence = dict(kind='archived_schedule_result', commit=label['commit'], label_sha256=fingerprint(label))
                else:
                    evidence = publications.get(gid)
                    if not evidence or evidence.get('label_sha256') != fingerprint(label):
                        raise ValueError('Resultado consultado sin publicación archivada verificable')
                    if not (label.get('source') == 'NHL schedule' or
                            label.get('source') == 'https://api-web.nhle.com/v1/gamecenter/' + gid + '/boxscore'):
                        raise ValueError('Origen del resultado no verificado')
                    label_available = max(instant(label_available), instant(evidence['available_at'])).isoformat()
            rows.append({**row, 'x_goals': {'home': [own_home, row['x'][1]], 'away': [own_away, -row['x'][1]]},
                         'goals': goals, 'label_available_at': label_available, 'label_evidence': evidence,
                         'home_team_id': entry['home_team_id'], 'away_team_id': entry['away_team_id'],
                         'goals_definition': 'official_final_score_including_ot_so'})
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            rejected.append(dict(game_id=gid, reason=type(error).__name__ + ': ' + str(error),
                                 result_present=entry.get('result') is not None,
                                 note='El registro original se conserva; los datos ausentes no son ceros.'))
    return dict(rows=rows, rejected=rejected, model_version=VERSION,
                note='Mismos controles de contexto y 5v5, más goles finales y disponibilidad publicada de sus etiquetas.')


def current_candidate(rows, schedule, now):
    day = now.astimezone(ZoneInfo('America/Caracas')).date().isoformat()
    report = dict(status='experimental_unvalidated_artifact_only', generated_at=now.isoformat(), models=[],
                  predictions=[], issues=[], model_version=VERSION)
    if schedule.get('date') != day or not (-timedelta(seconds=5) <= now - instant(schedule['updated_at']) <= timedelta(hours=3)):
        report['issues'].append('Calendario no vigente; no se generan candidatos actuales.')
        return report
    active = {str(g['id']): g for g in schedule['games'] if g.get('gameState') in {'FUT', 'PRE'} and
              g.get('gameScheduleState') != 'PPD' and g.get('gameType') == 2 and g.get('neutralSite') is not True and
              instant(g['startTimeUTC']) > now + timedelta(seconds=90)}
    seasons = {g['season'] for g in active.values()} or {r['season'] for r in rows if r['game_type'] == 2}
    models = {}
    for season in sorted(seasons):
        try:
            model = fit(training_before(rows, now, day, season))
            model.update(season=season, training_cutoff=now.isoformat(), trained_at=now.isoformat())
            models[season] = model
            report['models'].append(model)
        except ValueError as error:
            report['issues'].append(str(season) + ': ' + str(error))
    for row in rows:
        gid = row['game_id']
        if gid not in active or row.get('goals') is not None or row['season'] not in models:
            continue
        try:
            assert_fixture(row, identity(active[gid]))
            if instant(row['input_available_at']) >= now:
                raise ValueError('Variables todavía no disponibles')
            model = models[row['season']]
            if gid in model['training_game_ids']:
                raise ValueError('El objetivo aparece en entrenamiento')
            result = predict(model, row['x_goals'])
            report['predictions'].append(dict(game_id=gid, start_time_utc=row['start_time_utc'], **result,
                model_version=VERSION, training_sha256=model['training_sha256'], generated_at=now.isoformat(),
                status='experimental_unvalidated_artifact_only', scope='official_final_score_including_ot_so',
                sources=row['sources'], samples=row['samples'],
                caveats=['Sin porteros, PP/PK, bajas ni alineaciones.',
                         'No equivale a marcador exacto, distribución ni probabilidad de over/under.']))
        except ValueError as error:
            report['issues'].append(gid + ': ' + str(error))
    if not active:
        report['issues'].append('No hay encuentros vigentes con más de 90 segundos hasta el inicio.')
    return report


def main():
    if os.environ.get('GITHUB_ACTIONS') != 'true':
        raise SystemExit('Ejecutar el candidato y sus pruebas únicamente desde GitHub Actions.')
    registry = decode_document(git('show', 'HEAD:data/nhl/model_registry.json'))
    if registry.get('schema_version') != 1 or registry.get('registry_version') != 1:
        raise ValueError('Registro no compatible')
    schedule = decode_document(git('show', 'HEAD:data/nhl/schedule.json'))
    built = goal_dataset(registry, registry_label_publications(registry))
    atomic_json(OUT / 'dataset.json', built)
    evaluated = temporal_evaluation(built['rows'])
    atomic_json(OUT / 'temporal-validation.json', evaluated)
    candidate = current_candidate(built['rows'], schedule, datetime.now(timezone.utc))
    atomic_json(OUT / 'candidate.json', candidate)
    report = dict(model_version=VERSION, status='candidate_requires_review', head=git('rev-parse', 'HEAD').decode().strip(),
        updated_at=datetime.now(timezone.utc).isoformat(), registered_games=len(registry['games']),
        feature_verified_games=len(built['rows']), with_final_goals=sum(r['goals'] is not None for r in built['rows']),
        finishes=dict(Counter((r.get('label_finish') or 'unknown') for r in built['rows'] if r['goals'] is not None)),
        rejected_games=len(built['rejected']), rejection_reasons=dict(Counter(r['reason'] for r in built['rejected'])),
        minimum_training_games=MIN_TRAIN, current_candidate_predictions=len(candidate['predictions']),
        evaluation=evaluated['evaluation'], future_issues=candidate['issues'],
        safety='Diagnóstico sin escritura de datos de producción ni predicciones congeladas.')
    atomic_json(OUT / 'report.json', report)
    text = '\n'.join(['# Goles finales NHL: candidato experimental', '',
        'Objetivo: goles finales oficiales del local, visitante y total, incluyendo OT/SO.', '',
        '| Comprobación | Resultado |', '| --- | ---: |',
        f"| Registros originales | {report['registered_games']} |",
        f"| Variables verificadas | {report['feature_verified_games']} |",
        f"| Con goles finales | {report['with_final_goals']} |",
        f"| Pendientes de revisión | {report['rejected_games']} |",
        f"| Partidos de simulación temporal fuera de muestra | {evaluated['evaluation']['n_oos']} |",
        f"| Candidatos actuales | {report['current_candidate_predictions']} |", '',
        'Validación: ' + evaluated['evaluation']['status'] + '.', '',
        'MAE agregado: ' + ('—; muestra insuficiente.' if evaluated['evaluation']['mae_model'] is None
                            else json.dumps(evaluated['evaluation']['mae_model'], ensure_ascii=False)), '',
        'Referencias: medias anteriores por local/visitante y medianas anteriores, con el mismo pasado.', '',
        'Brier y calibración de totales: pendientes; no se genera una distribución ni probabilidades.', '',
        'Los candidatos no se importan después del inicio ni se presentan como predicciones publicadas.', '',
        'Estado/Vigencia mantiene goles y MAE pendientes. Se conserva el seguimiento del ganador final.', ''])
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'summary.md').write_text(text, encoding='utf-8')
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as stream:
            stream.write(text)
    print(json.dumps(report, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
