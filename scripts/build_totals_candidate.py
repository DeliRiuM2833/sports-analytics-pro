"""Candidato de probabilidades de totales; solo escribe diagnostics/totals-candidate/."""
from collections import Counter
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
from zoneinfo import ZoneInfo

from audit_model_history import decode_document, git, instant
from build_goals_candidate import goal_dataset, registry_label_publications
from build_model_candidate import assert_fixture, identity
from model_base import finite, training_before
from model_totals import CLASS_LABELS, FEATURES, LINES, MIN_PER_CLASS, MIN_TRAIN, SCOPE, VERSION, category, coverage, fit, predict, temporal_evaluation, valid_x
from update_lineups import atomic_json

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'diagnostics/totals-candidate'


def totals_dataset(goals_dataset):
    rows, rejected = [], list(goals_dataset['rejected'])
    for row in goals_dataset['rows']:
        try:
            if row['goals_definition'] != 'official_final_score_including_ot_so':
                raise ValueError('Definición del marcador final no verificada')
            rest = [row['samples'][side]['rest_days'] for side in ('home', 'away')]
            crossed = [row['x_goals'][side][0] for side in ('home', 'away')]
            if not all(finite(v) and v >= 0 and int(v) == v for v in rest) or not all(finite(v) and v >= 0 for v in crossed):
                raise ValueError('Descanso o xG ausentes o no válidos')
            total = None
            if row['goals'] is not None:
                home, away = row['goals']['home'], row['goals']['away']
                if type(home) is not int or type(away) is not int or min(home, away) < 0 or home == away:
                    raise ValueError('Marcador final incompatible')
                total = home + away
            x = [sum(crossed), sum(rest)]
            if not valid_x(x):
                raise ValueError('La combinación de variables no es finita o válida')
            rows.append({**row, 'x_totals': x, 'total_goals': total,
                         'total_category': category(total) if total is not None else None, 'total_feature_names': list(FEATURES)})
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            rejected.append(dict(game_id=row['game_id'], reason=type(error).__name__ + ': ' + str(error),
                result_present=row.get('goals') is not None, note='El registro original se conserva; ausencias no son ceros.'))
    return dict(rows=rows, rejected=rejected, model_version=VERSION, lines=list(LINES), class_labels=list(CLASS_LABELS),
                note='Reutiliza exactamente entradas, disponibilidad y goles finales verificados por el dataset de goles.')


def current_candidate(rows, schedule, now):
    day = now.astimezone(ZoneInfo('America/Caracas')).date().isoformat()
    report = dict(model_version=VERSION, status='experimental_unvalidated_artifact_only', generated_at=now.isoformat(),
                  models=[], predictions=[], training_coverage=[], issues=[])
    if schedule.get('date') != day or not (-timedelta(seconds=5) <= now - instant(schedule['updated_at']) <= timedelta(hours=3)):
        report['issues'].append('Calendario no vigente; no se generan candidatos actuales.')
        return report
    active = {str(g['id']): g for g in schedule['games'] if g.get('gameType') == 2 and g.get('neutralSite') is not True and
              g.get('gameState') in {'FUT', 'PRE'} and g.get('gameScheduleState') != 'PPD' and
              instant(g['startTimeUTC']) > now + timedelta(seconds=90)}
    seasons = {g['season'] for g in active.values()} or {r['season'] for r in rows if r['game_type'] == 2}
    models = {}
    for season in sorted(seasons):
        train = training_before(rows, now, day, season)
        report['training_coverage'].append(dict(season=season, training_games=len(train), class_counts=coverage(train), training_cutoff=now.isoformat()))
        try:
            model = fit(train)
            model.update(season=season, training_cutoff=now.isoformat(), trained_at=now.isoformat())
            models[season] = model; report['models'].append(model)
        except ValueError as error:
            report['issues'].append(str(season) + ': ' + str(error))
    for row in rows:
        gid = row['game_id']
        if gid not in active or row['total_goals'] is not None or row['season'] not in models:
            continue
        try:
            assert_fixture(row, identity(active[gid]))
            if instant(row['input_available_at']) >= now or now + timedelta(seconds=90) >= instant(row['start_time_utc']):
                raise ValueError('Variables o margen prepartido pendientes de verificar')
            model = models[row['season']]
            if gid in model['training_game_ids']:
                raise ValueError('Objetivo presente en entrenamiento')
            predicted = predict(model, row['x_totals'])
            report['predictions'].append(dict(game_id=gid, start_time_utc=row['start_time_utc'], **predicted,
                model_version=VERSION, scope=SCOPE, training_sha256=model['training_sha256'], generated_at=now.isoformat(),
                baseline_uniform=model['baseline_uniform'], baseline_constant=model['baseline_constant'],
                sources=row['sources'], samples=row['samples'], status='experimental_unvalidated_artifact_only',
                caveats=['Sin porteros, PP/PK, bajas, alineaciones ni sensibilidad cuantificada.',
                         'No son recomendaciones ni probabilidades activadas en la página.']))
        except ValueError as error:
            report['issues'].append(gid + ': ' + str(error))
    if not active:
        report['issues'].append('No hay encuentros vigentes con más de 90 segundos hasta el inicio.')
    return report


def main():
    if os.environ.get('GITHUB_ACTIONS') != 'true':
        raise SystemExit('Ejecutar candidato y pruebas únicamente desde GitHub Actions.')
    registry = decode_document(git('show', 'HEAD:data/nhl/model_registry.json'))
    if registry.get('schema_version') != 1 or registry.get('registry_version') != 1:
        raise ValueError('Registro no compatible')
    schedule = decode_document(git('show', 'HEAD:data/nhl/schedule.json'))
    built = totals_dataset(goal_dataset(registry, registry_label_publications(registry)))
    atomic_json(OUT / 'dataset.json', built)
    evaluated = temporal_evaluation(built['rows'])
    atomic_json(OUT / 'temporal-validation.json', evaluated)
    candidate = current_candidate(built['rows'], schedule, datetime.now(timezone.utc))
    atomic_json(OUT / 'candidate.json', candidate)
    report = dict(model_version=VERSION, status='candidate_requires_review', updated_at=datetime.now(timezone.utc).isoformat(),
        head=git('rev-parse', 'HEAD').decode().strip(), lines=list(LINES), registered_games=len(registry['games']),
        verified_feature_games=len(built['rows']), with_final_total=sum(r['total_goals'] is not None for r in built['rows']),
        label_category_counts=coverage(built['rows']), minimum_training_games=MIN_TRAIN, minimum_per_category=MIN_PER_CLASS,
        current_training_coverage=candidate['training_coverage'], candidate_models=len(candidate['models']),
        current_candidate_predictions=len(candidate['predictions']), evaluation=evaluated['evaluation'],
        rejected_games=len(built['rejected']), rejection_reasons=dict(Counter(r['reason'] for r in built['rejected'])),
        future_issues=candidate['issues'], safety='Diagnóstico sin escritura de datos ni predicciones de producción.')
    atomic_json(OUT / 'report.json', report)
    summary = '\n'.join(['# Totales de goles NHL: candidato experimental', '',
        'Líneas: over/under 4.5, 5.5 y 6.5; marcador final oficial con OT/SO.', '',
        '| Comprobación | Resultado |', '| --- | ---: |',
        f"| Registros originales | {report['registered_games']} |", f"| Variables verificadas | {report['verified_feature_games']} |",
        f"| Con total final | {report['with_final_total']} |", f"| Modelos actuales ajustados | {report['candidate_models']} |",
        f"| Casos fuera de muestra en simulación temporal | {evaluated['evaluation']['n_oos']} |",
        f"| Candidatos actuales | {report['current_candidate_predictions']} |", '',
        'Cobertura de etiquetas: ' + json.dumps(report['label_category_counts'], ensure_ascii=False), '',
        'Validación: ' + evaluated['evaluation']['status'] + '.', '',
        'Brier: ' + ('—; muestra insuficiente.' if evaluated['evaluation']['brier_model'] is None else json.dumps(evaluated['evaluation']['brier_model'])), '',
        'Se comparan referencias uniforme por categorías e intercepto multinomial regularizado con el mismo pasado.', '',
        'Tres líneas del mismo partido no son tres partidos independientes. No se publican métricas de entrenamiento.', '',
        'No se importan candidatos históricos como predicciones congeladas ni se activan porcentajes en la página.', ''])
    OUT.mkdir(parents=True, exist_ok=True); (OUT / 'summary.md').write_text(summary, encoding='utf-8')
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as stream:
            stream.write(summary)
    print(json.dumps(report, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
