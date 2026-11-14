"""Preparar dataset y modelo base experimental desde referencias inmutables de Git.

Escribe exclusivamente diagnostics/model-candidate/. No publica probabilidades.
"""
from collections import Counter
from datetime import datetime, timedelta, timezone
from functools import lru_cache
import hashlib
import json
import math
import os
from pathlib import Path
import re
from zoneinfo import ZoneInfo

from audit_model_history import decode_document, git, instant, pregame_evidence
from model_base import FEATURES, MIN_TRAIN, VERSION, finite, fit, home_only_baseline, predict, temporal_evaluation, training_before
from update_lineups import atomic_json

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'diagnostics/model-candidate'


@lru_cache(maxsize=64)
def read_git(commit, name):
    if not re.fullmatch(r'[0-9a-f]{40}', commit):
        raise ValueError('Referencia Git no válida')
    raw = git('show', commit + ':data/nhl/' + name + '.json', optional=True)
    if raw is None:
        raise ValueError('No existe el documento en el commit archivado')
    doc = decode_document(raw)
    timestamp = git('show', '-s', '--format=%cI', commit).decode().strip()
    return doc, hashlib.sha256(raw).hexdigest(), timestamp


def identity(game):
    return dict(game_id=str(game['id']), season=game['season'], game_type=game['gameType'],
                start_time_utc=game['startTimeUTC'], away_team_id=game['awayTeam']['id'], home_team_id=game['homeTeam']['id'])


def assert_fixture(entry, ref):
    for key in ('game_id', 'season', 'game_type', 'start_time_utc', 'away_team_id', 'home_team_id'):
        if entry.get(key) != ref.get(key):
            raise ValueError('No coincide la referencia: ' + key)


def checked_source(entry, name, reference, reader=read_git):
    doc, sha, committed_at = reader(reference['commit'], name)
    if sha != reference['file_sha256']:
        raise ValueError('El contenido no coincide con el SHA-256 archivado')
    if instant(reference['committed_at']) != instant(committed_at):
        raise ValueError('La fecha del commit no coincide con la archivada')
    schedule, _, _ = reader(reference['commit'], 'schedule')
    matches = [g for g in schedule['games'] if str(g['id']) == entry['game_id']]
    if len(matches) != 1:
        raise ValueError('Encuentro ausente o duplicado en el calendario archivado')
    game = matches[0]
    assert_fixture(entry, identity(game))
    if game.get('neutralSite') is True:
        raise ValueError('Sede neutral: fuera del alcance de esta versión')
    verified, reason = pregame_evidence(name, doc, game, committed_at)
    if verified is None:
        raise ValueError('Corte prepartido no verificado: ' + str(reason))
    times = [instant(committed_at) + timedelta(seconds=1), instant(doc['updated_at'])]
    for key in ('observed_at', 'checked_at'):
        if verified.get(key):
            times.append(instant(verified[key]))
    return doc, doc['games'][entry['game_id']], max(times)


def feature_values(entry, context, advanced):
    if entry['game_type'] != 2:
        raise ValueError('Esta versión solo incluye temporada regular')
    if (advanced.get('source', {}).get('name') != 'MoneyPuck' or advanced.get('situation') != '5on5' or
            advanced.get('time_unit') != 'seconds' or advanced.get('adjustment') != 'unadjusted'):
        raise ValueError('Fuente, situación, unidad o ajuste 5v5 no verificados')
    gid = entry['game_id']
    ctx, adv = context['games'][gid], advanced['games'][gid]
    rates, sample = {}, {}
    for side in ('home', 'away'):
        if ctx[side]['team_id'] != entry[side + '_team_id'] or adv[side]['team_id'] != entry[side + '_team_id']:
            raise ValueError('Equipo incompatible con las variables')
        rest = ctx[side].get('rest_days')
        if not finite(rest) or rest < 0 or int(rest) != rest:
            raise ValueError('Descanso ausente o no válido; no se completa con cero')
        form = ctx[side].get('form', {})
        if gid in map(str, form.get('game_ids', [])):
            raise ValueError('El historial de contexto incluye el objetivo')
        period = adv[side]['periods']['season']
        n = period.get('sample_games')
        actual, expected = period.get('game_ids'), period.get('expected_game_ids')
        if (period.get('coverage_verified') is not True or type(n) is not int or n <= 0 or
                not isinstance(actual, list) or not isinstance(expected, list) or len(set(actual)) != n or
                set(actual) != set(expected) or len(expected) != n or gid in map(str, actual)):
            raise ValueError('Ventana de temporada sin cobertura completa')
        context_ids = form.get('game_ids')
        if not isinstance(context_ids, list) or len(set(map(str, context_ids))) != len(context_ids) or set(map(str, context_ids)) != set(map(str, expected)):
            raise ValueError('Contexto y 5v5 no coinciden en el historial de temporada')
        minutes = period.get('sample_minutes')
        metrics, totals = period.get('metrics', {}), period.get('totals', {})
        if not finite(minutes) or minutes <= 0:
            raise ValueError('Minutos 5v5 ausentes')
        if not finite(totals.get('iceTime')) or not math.isclose(totals['iceTime'] / 60, minutes, rel_tol=1e-6, abs_tol=1e-5):
            raise ValueError('Minutos incompatibles con el tiempo registrado')
        for key, total in [('xgf_per60', 'xGoalsFor'), ('xga_per60', 'xGoalsAgainst')]:
            if not finite(metrics.get(key)) or metrics[key] < 0 or not finite(totals.get(total)) or totals[total] < 0:
                raise ValueError('xG ausente o inválido')
            if not math.isclose(metrics[key], totals[total] * 60 / minutes, rel_tol=1e-5, abs_tol=1e-5):
                raise ValueError('Tasa xG incompatible con sus totales y minutos')
        rates[side] = dict(xgf=metrics['xgf_per60'], xga=metrics['xga_per60'], rest=rest)
        sample[side] = dict(games=n, minutes=minutes, rest_days=rest)
    home, away = rates['home'], rates['away']
    x = [.5 * (home['xgf'] + away['xga'] - away['xgf'] - home['xga']), home['rest'] - away['rest']]
    return x, sample


def checked_label(entry, reader=read_git):
    label = entry.get('result')
    if label is None:
        return None, None
    assert_fixture(entry, label)
    home, away = label.get('home_final_score'), label.get('away_final_score')
    if type(home) is not int or type(away) is not int or min(home, away) < 0 or home == away:
        raise ValueError('Resultado final ausente o incompatible')
    y = label.get('home_win_including_ot_so')
    if type(y) is not int or y != int(home > away):
        raise ValueError('Etiqueta incompatible con el ganador final')
    times = [instant(label['document_updated_at']), instant(label['committed_at'])]
    if label.get('observed_at'):
        times.append(instant(label['observed_at']))
    if min(times) < instant(entry['start_time_utc']):
        raise ValueError('Resultado registrado antes del inicio')
    if label.get('commit'):
        document, _, stamp = reader(label['commit'], 'schedule')
        games = [g for g in document['games'] if str(g['id']) == entry['game_id']]
        if len(games) != 1 or games[0].get('gameState') not in {'FINAL', 'OFF'}:
            raise ValueError('No se encuentra un resultado final en el commit de la etiqueta')
        assert_fixture(entry, identity(games[0]))
        if games[0]['homeTeam'].get('score') != home or games[0]['awayTeam'].get('score') != away:
            raise ValueError('El marcador no coincide con el commit archivado')
        times.extend([instant(stamp) + timedelta(seconds=1), instant(document['updated_at'])])
    return y, max(times).isoformat()


def dataset(registry, reader=read_git):
    rows, rejected = [], []
    for gid, entry in registry['games'].items():
        base = {key: entry.get(key) for key in ('game_id', 'start_time_utc', 'season', 'game_type')}
        try:
            if gid != entry['game_id'] or entry.get('fixture_change_detected') or entry.get('result_discrepancy'):
                raise ValueError('Identidad, horario o resultado requieren revisión')
            if entry['game_type'] != 2:
                raise ValueError('Fase fuera del alcance inicial')
            refs = (entry.get('capture') or {}).get('inputs', entry.get('recovered_input_evidence', {}))
            if not all(name in refs for name in ('context', 'advanced')):
                raise ValueError('Faltan referencias de contexto o 5v5')
            context, _, a = checked_source(entry, 'context', refs['context'], reader)
            advanced, _, b = checked_source(entry, 'advanced', refs['advanced'], reader)
            x, samples = feature_values(entry, context, advanced)
            y, label_time = checked_label(entry, reader)
            rows.append({**base, 'x': x, 'feature_names': list(FEATURES), 'samples': samples, 'y': y,
                         'input_available_at': max(a, b).isoformat(), 'label_available_at': label_time,
                         'sources': {name: {key: refs[name][key] for key in ('commit', 'file_sha256')} for name in ('context', 'advanced')},
                         'capture_kind': entry.get('kind'), 'label_finish': (entry.get('result') or {}).get('finish')})
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            rejected.append({**base, 'reason': type(error).__name__ + ': ' + str(error),
                             'result_present': entry.get('result') is not None,
                             'note': 'Se conserva el registro original. No se elimina ni se completa con ceros.'})
    return dict(rows=sorted(rows, key=lambda r: (r['start_time_utc'], r['game_id'])), rejected=rejected,
                note='Subconjunto con variables verificadas para este modelo; los registros originales se conservan íntegros.')


def current_candidate(rows, schedule, now):
    day = now.astimezone(ZoneInfo('America/Caracas')).date().isoformat()
    report = dict(status='experimental_candidate_only', generated_at=now.isoformat(), models=[], predictions=[], issues=[],
                  warning='Candidatos sin validación suficiente. No son recomendaciones ni predicciones activadas en la página.')
    fresh = (schedule.get('date') == day and -timedelta(seconds=5) <= now - instant(schedule['updated_at']) <= timedelta(hours=3))
    if not fresh:
        report['issues'].append('Calendario no vigente: no se generan candidatos actuales.')
        return report
    active = {str(g['id']): g for g in schedule['games'] if g.get('gameState') in {'FUT', 'PRE'} and
              g.get('gameScheduleState') != 'PPD' and instant(g['startTimeUTC']) > now + timedelta(seconds=90)}
    models = {}
    seasons = {g['season'] for g in active.values() if g.get('gameType') == 2}
    if not seasons and rows:
        seasons = {max(r['season'] for r in rows if r['game_type'] == 2)}
    for season in sorted(seasons):
        train = training_before(rows, now, day, season)
        try:
            model = fit(train)
            model['baseline_home_only'] = home_only_baseline(train)
            model.update(trained_at=now.isoformat(), season=season, game_type=2, training_cutoff=now.isoformat())
            models[season] = model
            report['models'].append(model)
        except ValueError as error:
            models[season] = None
            report['issues'].append(str(season) + ': ' + str(error))
    for row in rows:
        if row['game_id'] not in active or row['y'] is not None:
            continue
        game = active[row['game_id']]
        if game['startTimeUTC'] != row['start_time_utc'] or instant(row['input_available_at']) >= now:
            report['issues'].append(row['game_id'] + ': horario o disponibilidad de variables pendientes')
            continue
        season = row['season']
        model = models.get(season)
        if model is None:
            continue
        try:
            p = predict(model, row['x'])
            report['predictions'].append(dict(game_id=row['game_id'], start_time_utc=row['start_time_utc'], p_home=p, p_away=1-p,
                                               version=VERSION, training_sha256=model['training_sha256'], samples=row['samples'],
                                               baseline_equal=.5, baseline_home_only=model['baseline_home_only'],
                                               generated_at=now.isoformat(), scope='final_including_ot_so',
                                               status='experimental_unvalidated_artifact_only', confidence=None,
                                               caveats=['No incluye todavía porteros, PP/PK, bajas ni alineaciones.',
                                                        'No se han estimado intervalos de incertidumbre ni sensibilidad a titulares.']))
        except ValueError as error:
            report['issues'].append(row['game_id'] + ': ' + str(error))
    if not active:
        report['issues'].append('No hay encuentros prepartido vigentes con más de 90 segundos hasta su inicio.')
    return report


def main():
    if os.environ.get('GITHUB_ACTIONS') != 'true':
        raise SystemExit('Ejecutar el modelo candidato y sus pruebas desde GitHub Actions.')
    registry = decode_document(git('show', 'HEAD:data/nhl/model_registry.json'))
    if registry.get('schema_version') != 1 or registry.get('registry_version') != 1:
        raise ValueError('Formato del registro no compatible')
    schedule = decode_document(git('show', 'HEAD:data/nhl/schedule.json'))
    built = dataset(registry)
    atomic_json(OUT / 'dataset.json', built)
    evaluated = temporal_evaluation(built['rows'])
    atomic_json(OUT / 'temporal-validation.json', evaluated)
    candidate = current_candidate(built['rows'], schedule, datetime.now(timezone.utc))
    atomic_json(OUT / 'candidate.json', candidate)
    report = dict(version=VERSION, status='candidate_requires_review', updated_at=datetime.now(timezone.utc).isoformat(),
                  head=git('rev-parse', 'HEAD').decode().strip(), registered_games=len(registry['games']),
                  feature_verified_games=len(built['rows']), feature_verified_games_with_result=sum(r['y'] is not None for r in built['rows']),
                  rejected_games=len(built['rejected']), rejection_reasons=dict(Counter(r['reason'] for r in built['rejected'])),
                  minimum_training_games=MIN_TRAIN, current_candidate_predictions=len(candidate['predictions']),
                  evaluation=evaluated['evaluation'], future_issues=candidate['issues'],
                  safety='No se han escrito datos de producción, registro de predicciones ni estado de validación de la página.')
    atomic_json(OUT / 'report.json', report)
    lines = ['# Primer modelo base NHL: candidato experimental', '', 'Victoria final con prórroga y shootout.', '',
             '| Comprobación | Resultado |', '| --- | ---: |',
             '| Registros originales | ' + str(report['registered_games']) + ' |',
             '| Variables verificadas | ' + str(report['feature_verified_games']) + ' |',
             '| Variables verificadas y resultado | ' + str(report['feature_verified_games_with_result']) + ' |',
             '| Registros pendientes de revisión | ' + str(report['rejected_games']) + ' |',
             '| Predicciones de simulación temporal | ' + str(evaluated['evaluation']['n_oos']) + ' |',
             '| Candidatos actuales | ' + str(report['current_candidate_predictions']) + ' |', '',
             'Estado de la validación: ' + evaluated['evaluation']['status'] + '.', '',
             'La evaluación temporal usa únicamente etiquetas conocidas antes de cada corte. No hay evaluación aleatoria ni métricas de entrenamiento.', '',
             'Porteros, PP/PK, alineaciones, bajas, goles y props quedan pendientes de ampliación.', '',
             'Los candidatos de este artefacto no se publican en la página. Estado/Vigencia continúa con Validación pendiente.']
    text = '\n'.join(lines) + '\n'
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'summary.md').write_text(text, encoding='utf-8')
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as stream:
            stream.write(text)
    print(json.dumps(report, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
