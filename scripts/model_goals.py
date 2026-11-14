"""Medias de goles finales; no distribuciones ni probabilidades de mercados."""
from collections import defaultdict
from datetime import timedelta
import hashlib
from importlib.metadata import version as package_version
import json
import math
import statistics
import warnings
from zoneinfo import ZoneInfo

import sklearn
from sklearn.exceptions import ConvergenceWarning
from sklearn.linear_model import PoissonRegressor

from audit_model_history import instant
from model_base import MIN_TRAIN, MIN_OOS, MIN_OOS_DATES, finite, training_before

VERSION = 'nhl-goals-final-context-5v5-v0.1'
FEATURES = ('own_crossed_xg_5v5_per60', 'own_rest_advantage_days')
SIDES = ('home', 'away')


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def validate_training(rows):
    if len(rows) < MIN_TRAIN:
        raise ValueError('Muestra de entrenamiento inferior al mínimo operativo de 20 partidos')
    if len({r['game_id'] for r in rows}) != len(rows):
        raise ValueError('Partidos duplicados')
    for row in rows:
        for side in SIDES:
            y, x = row['goals'][side], row['x_goals'][side]
            if type(y) is not int or y < 0:
                raise ValueError('Goles finales ausentes o no válidos')
            if len(x) != len(FEATURES) or not all(finite(v) for v in x) or x[0] < 0:
                raise ValueError('Variables ausentes o no válidas')
        if row['goals']['home'] == row['goals']['away']:
            raise ValueError('El marcador final no puede estar empatado')
    if any(sum(r['goals'][side] for r in rows) == 0 for side in SIDES):
        raise ValueError('Entrenamiento sin goles positivos en uno de los lados')


def baselines(rows):
    """Referencias ajustadas solo con los mismos partidos anteriores."""
    validate_training(rows)
    result = {}
    for name, reducer in [('mean', statistics.mean), ('median', statistics.median)]:
        result[name] = {side: reducer(r['goals'][side] for r in rows) for side in SIDES}
        # La mediana del total NO es necesariamente la suma de las medianas.
        result[name]['total'] = reducer(r['goals']['home'] + r['goals']['away'] for r in rows)
    return result


def fit(rows):
    validate_training(rows)
    models = {}
    for side in SIDES:
        x = [r['x_goals'][side] for r in rows]
        means = [statistics.mean(v[j] for v in x) for j in range(len(FEATURES))]
        raw_scales = [statistics.pstdev(v[j] for v in x) for j in range(len(FEATURES))]
        scales = [s if s > 0 else 1.0 for s in raw_scales]
        z = [[(v[j] - means[j]) / scales[j] for j in range(len(FEATURES))] for v in x]
        regressor = PoissonRegressor(alpha=1.0, fit_intercept=True, solver='lbfgs', max_iter=1000, tol=1e-8)
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always', ConvergenceWarning)
            regressor.fit(z, [r['goals'][side] for r in rows])
            if any(issubclass(w.category, ConvergenceWarning) for w in caught):
                raise ValueError('El modelo de goles no convergió')
        coefficients = [float(v) for v in regressor.coef_]
        intercept = float(regressor.intercept_)
        if not all(finite(v) for v in coefficients + [intercept]):
            raise ValueError('Parámetros no finitos')
        models[side] = dict(means=means, scales=scales, coefficients=coefficients, intercept=intercept,
                            constant_features=[FEATURES[j] for j, s in enumerate(raw_scales) if s == 0],
                            training_ranges=[[min(v[j] for v in x), max(v[j] for v in x)] for j in range(len(FEATURES))])
    provenance = sorted([{key: r.get(key) for key in ('game_id', 'x_goals', 'goals', 'sources',
                        'label_evidence', 'label_available_at', 'input_available_at')} for r in rows], key=lambda r: r['game_id'])
    return dict(version=VERSION, features=list(FEATURES), models=models,
                library='scikit-learn', library_version=sklearn.__version__,
                numerical_dependencies={name: package_version(name) for name in ('numpy', 'scipy')},
                configuration=dict(alpha=1.0, link='log', solver='lbfgs', max_iter=1000, tol=1e-8),
                training_games=len(rows), training_game_ids=sorted(r['game_id'] for r in rows),
                training_sha256=fingerprint(provenance), baselines=baselines(rows),
                scope='official_final_score_including_ot_so',
                note='Solo medias condicionales. No se supone independencia ni se construye una distribución Poisson del marcador final.')


def predict(model, x_goals):
    output, extrapolation = {}, []
    if model.get('version') != VERSION:
        raise ValueError('Versión de goles incompatible')
    for side in SIDES:
        values, params = x_goals[side], model['models'][side]
        if len(values) != len(FEATURES) or not all(finite(v) for v in values) or values[0] < 0:
            raise ValueError('No se completan variables ausentes con cero')
        z = params['intercept'] + sum(b * (x - m) / s for b, x, m, s in
              zip(params['coefficients'], values, params['means'], params['scales']))
        try:
            value = math.exp(z)
        except OverflowError as error:
            raise ValueError('Predicción no finita; no se recorta para ocultarla') from error
        if not finite(value) or value <= 0:
            raise ValueError('Predicción no finita o no positiva')
        output[side] = value
        for name, x, (lo, hi) in zip(FEATURES, values, params['training_ranges']):
            if x < lo or x > hi:
                extrapolation.append(dict(side=side, feature=name, value=x, training_range=[lo, hi]))
    output['total'] = output['home'] + output['away']
    if not finite(output['total']):
        raise ValueError('Total no finito')
    return dict(expected_goals=output, extrapolation=extrapolation, confidence=None,
                prediction_interval=None, over_under_probabilities=None)


def aggregate_scores(predictions):
    if len({p['game_id'] for p in predictions}) != len(predictions):
        raise ValueError('No se evalúa dos veces un mismo partido')
    dates = {p['target_day'] for p in predictions}
    report = dict(status='Validación pendiente', n_oos=len(predictions), n_dates=len(dates),
                  mae_model=None, mae_baseline_mean=None, mae_baseline_median=None,
                  brier=None, calibration=None, confidence=None, prediction_interval=None,
                  probability_status='Pendiente: este candidato solo proyecta medias, no probabilidades.',
                  policy=dict(minimum_oos_games=MIN_OOS, minimum_oos_dates=MIN_OOS_DATES,
                              note='Umbrales para mostrar diagnósticos; no certifican fiabilidad.'))
    if len(predictions) < MIN_OOS or len(dates) < MIN_OOS_DATES:
        return report
    for field, key in [('mae_model', 'expected_goals'), ('mae_baseline_mean', 'baseline_mean'),
                       ('mae_baseline_median', 'baseline_median')]:
        scores = {}
        for side in (*SIDES, 'total'):
            errors = []
            for row in predictions:
                actual = row['goals'][side] if side in SIDES else row['goals']['home'] + row['goals']['away']
                value = row[key][side]
                if not finite(value) or value < 0 or type(actual) is not int or actual < 0:
                    raise ValueError('Magnitudes de evaluación no válidas')
                errors.append(abs(value - actual))
            scores[side] = statistics.mean(errors)
        scores['per_team'] = (scores['home'] + scores['away']) / 2
        report[field] = scores
    report['status'] = 'Diagnóstico temporal disponible; requiere revisión'
    return report


def temporal_evaluation(rows):
    groups = defaultdict(list)
    for row in rows:
        if row.get('goals') is not None and row['game_type'] == 2:
            day = instant(row['start_time_utc']).astimezone(ZoneInfo('America/Caracas')).date().isoformat()
            groups[(row['season'], day)].append(row)
    folds, predictions, models = [], [], []
    for (season, day), targets in sorted(groups.items()):
        cutoff = min(instant(r['start_time_utc']) for r in targets) - timedelta(seconds=90)
        train = training_before(rows, cutoff, day, season)
        fold = dict(season=season, target_day=day, training_cutoff=cutoff.isoformat(), training_games=len(train),
                    target_games=len(targets), status='not_fitted', issues=[])
        try:
            model = fit(train)
            model.update(season=season, target_day=day, training_cutoff=cutoff.isoformat())
        except ValueError as error:
            fold['issues'].append(str(error))
            folds.append(fold)
            continue
        models.append(model)
        for row in targets:
            try:
                if instant(row['input_available_at']) >= instant(row['start_time_utc']) - timedelta(seconds=90):
                    raise ValueError('Variables sin margen prepartido de 90 segundos')
                if row['game_id'] in model['training_game_ids']:
                    raise ValueError('Objetivo presente en entrenamiento')
                result = predict(model, row['x_goals'])
                predictions.append(dict(game_id=row['game_id'], season=season, target_day=day, goals=row['goals'],
                    **result, baseline_mean=model['baselines']['mean'], baseline_median=model['baselines']['median'],
                    training_games=len(train), training_cutoff=cutoff.isoformat(), model_version=VERSION,
                    training_sha256=model['training_sha256'],
                    kind='retrospective_temporal_simulation_from_archived_inputs'))
            except ValueError as error:
                fold['issues'].append(row['game_id'] + ': ' + str(error))
        fold['status'] = 'fitted_temporal_diagnostic'
        folds.append(fold)
    return dict(folds=folds, models=models, predictions=predictions, evaluation=aggregate_scores(predictions),
                note='Simulación retrospectiva: no equivale a predicciones congeladas antes del encuentro. No se publican métricas de entrenamiento.')
