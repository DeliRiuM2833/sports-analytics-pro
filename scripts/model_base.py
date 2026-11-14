"""Modelo candidato de victoria final. No publica datos en producción."""
from collections import defaultdict
from datetime import timedelta
import hashlib
import json
import math
import statistics
import warnings
from importlib.metadata import version as package_version
from zoneinfo import ZoneInfo

import sklearn
from sklearn.exceptions import ConvergenceWarning
from sklearn.linear_model import LogisticRegression

from audit_model_history import instant

VERSION = 'nhl-winner-context-5v5-v0.1'
FEATURES = ('net_xg_matchup_5v5', 'rest_days_difference')
MIN_TRAIN = 20
MIN_OOS = 50
MIN_OOS_DATES = 10


def finite(value):
    return not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value)


def fit(rows):
    if len(rows) < MIN_TRAIN:
        raise ValueError('Muestra de entrenamiento inferior al mínimo operativo de 20')
    if len({r['game_id'] for r in rows}) != len(rows):
        raise ValueError('Partidos duplicados')
    if any(type(r['y']) is not int or r['y'] not in (0, 1) for r in rows):
        raise ValueError('Etiquetas binarias no válidas')
    if {r['y'] for r in rows} != {0, 1}:
        raise ValueError('Se requieren victorias y derrotas del local')
    x = [r['x'] for r in rows]
    if any(len(v) != len(FEATURES) or not all(finite(z) for z in v) for v in x):
        raise ValueError('Variables ausentes o no finitas')
    means = [statistics.mean(v[j] for v in x) for j in range(len(FEATURES))]
    raw_scales = [statistics.pstdev(v[j] for v in x) for j in range(len(FEATURES))]
    scales = [s if s > 0 else 1.0 for s in raw_scales]
    standardized = [[(v[j] - means[j]) / scales[j] for j in range(len(FEATURES))] for v in x]
    estimator = LogisticRegression(penalty='l2', C=1.0, fit_intercept=True, solver='lbfgs', max_iter=1000, tol=1e-8)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always', ConvergenceWarning)
        estimator.fit(standardized, [r['y'] for r in rows])
        if any(issubclass(w.category, ConvergenceWarning) for w in caught):
            raise ValueError('El ajuste no convergió; no se generan candidatos')
    provenance = sorted([{'game_id': r['game_id'], 'x': r['x'], 'y': r['y'], 'sources': r.get('sources'),
                          'label_available_at': r['label_available_at']} for r in rows], key=lambda r: r['game_id'])
    model = dict(version=VERSION, library='scikit-learn', library_version=sklearn.__version__,
                 numerical_dependencies={name: package_version(name) for name in ('numpy', 'scipy')}, features=list(FEATURES),
                 means=means, scales=scales, constant_features=[FEATURES[j] for j, s in enumerate(raw_scales) if s == 0],
                 coefficients=[float(v) for v in estimator.coef_[0]], intercept=float(estimator.intercept_[0]),
                 training_games=len(rows), training_game_ids=sorted(r['game_id'] for r in rows),
                 training_sha256=hashlib.sha256(json.dumps(provenance, sort_keys=True, allow_nan=False).encode()).hexdigest(),
                 configuration=dict(C=1.0, penalty='l2', solver='lbfgs', max_iter=1000, tol=1e-8),
                 note='Coeficientes ajustados en entrenamiento; no se calcula rendimiento de entrenamiento como validación.')
    if not all(finite(v) for v in model['coefficients'] + [model['intercept']]):
        raise ValueError('Parámetros no finitos')
    return model


def predict(model, x):
    if len(x) != len(FEATURES) or not all(finite(v) for v in x):
        raise ValueError('No se completan variables ausentes con cero')
    z = model['intercept'] + sum(beta * (v - mean) / scale for beta, v, mean, scale in
                                 zip(model['coefficients'], x, model['means'], model['scales']))
    if not finite(z):
        raise ValueError('La combinación de variables no produce una estimación finita')
    if z >= 0:
        return 1 / (1 + math.exp(-z))
    ez = math.exp(z)
    return ez / (1 + ez)


def training_before(rows, cutoff, target_day, season):
    result = []
    for row in rows:
        if row['season'] != season or row['game_type'] != 2 or row.get('y') is None:
            continue
        day = instant(row['start_time_utc']).astimezone(ZoneInfo('America/Caracas')).date().isoformat()
        if (day < target_day and instant(row['start_time_utc']) < cutoff and
                instant(row['label_available_at']) < cutoff and instant(row['input_available_at']) < cutoff):
            result.append(row)
    return sorted(result, key=lambda r: (r['start_time_utc'], r['game_id']))


def home_only_baseline(train):
    if len(train) < MIN_TRAIN or {r['y'] for r in train} != {0, 1}:
        raise ValueError('Muestra insuficiente para la referencia de localía')
    baseline = LogisticRegression(penalty='l2', C=1.0, fit_intercept=False, solver='lbfgs', max_iter=1000, tol=1e-8)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always', ConvergenceWarning)
        baseline.fit([[1.0] for _ in train], [r['y'] for r in train])
        if any(issubclass(w.category, ConvergenceWarning) for w in caught):
            raise ValueError('La referencia de localía no convergió')
    return float(baseline.predict_proba([[1.0]])[0][1])


def aggregate_scores(predictions):
    dates = {p['target_day'] for p in predictions}
    report = dict(status='Validación pendiente', n_oos=len(predictions), n_dates=len(dates),
                  brier_model=None, brier_equal=None, brier_home_only=None, calibration=None,
                  mae=None, mae_status='No aplica: esta versión no proyecta goles ni otra magnitud.', confidence=None,
                  policy=dict(minimum_oos_games=MIN_OOS, minimum_oos_dates=MIN_OOS_DATES,
                              note='Umbrales operativos para mostrar un diagnóstico agregado; no certifican precisión ni calibración.'))
    if len(predictions) < MIN_OOS or len(dates) < MIN_OOS_DATES:
        return report
    for key, probability in [('brier_model', 'p_home'), ('brier_equal', 'baseline_equal'), ('brier_home_only', 'baseline_home_only')]:
        report[key] = statistics.mean((r[probability] - r['y']) ** 2 for r in predictions)
    bins = []
    for lo, hi in [(0, .2), (.2, .4), (.4, .6), (.6, .8), (.8, 1.0)]:
        selected = [r for r in predictions if lo <= r['p_home'] and (r['p_home'] < hi or hi == 1.0)]
        n = len(selected)
        bins.append(dict(lower=lo, upper=hi, sample=n,
                         mean_predicted=statistics.mean(r['p_home'] for r in selected) if n >= 10 else None,
                         observed_home_win_rate=statistics.mean(r['y'] for r in selected) if n >= 10 else None,
                         status='diagnostic_only' if n >= 10 else 'Muestra insuficiente'))
    report.update(status='Diagnóstico temporal disponible; requiere revisión', calibration=bins)
    return report


def temporal_evaluation(rows):
    groups = defaultdict(list)
    for row in rows:
        if row.get('y') is not None and row['game_type'] == 2:
            day = instant(row['start_time_utc']).astimezone(ZoneInfo('America/Caracas')).date().isoformat()
            groups[(row['season'], day)].append(row)
    folds, predictions = [], []
    for (season, day), targets in sorted(groups.items()):
        cutoff = min(instant(r['start_time_utc']) for r in targets) - timedelta(seconds=90)
        train = training_before(rows, cutoff, day, season)
        fold = dict(season=season, target_day=day, training_cutoff=cutoff.isoformat(), training_games=len(train),
                    target_games=len(targets), status='not_fitted', reason=None)
        try:
            model = fit(train)
            base_home = home_only_baseline(train)
            for row in targets:
                p = predict(model, row['x'])
                predictions.append(dict(game_id=row['game_id'], season=season, target_day=day, y=row['y'], p_home=p,
                                        p_away=1-p, baseline_equal=.5, baseline_home_only=base_home,
                                        training_games=len(train), training_cutoff=cutoff.isoformat(), model_version=VERSION,
                                        training_sha256=model['training_sha256'],
                                        kind='retrospective_temporal_simulation_from_archived_inputs'))
            fold['status'] = 'out_of_sample_predictions_created'
        except ValueError as error:
            fold['reason'] = str(error)
        folds.append(fold)
    return dict(folds=folds, predictions=predictions, evaluation=aggregate_scores(predictions),
                note='Simulación retrospectiva con entradas archivadas. No son predicciones publicadas antes de aquellos partidos.')
