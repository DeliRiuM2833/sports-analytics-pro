"""Candidato multinomial de totales finales. No publica probabilidades."""
from collections import Counter, defaultdict
from datetime import timedelta
from importlib.metadata import version as package_version
import math
import statistics
import warnings
from zoneinfo import ZoneInfo

import sklearn
from sklearn.exceptions import ConvergenceWarning
from sklearn.linear_model import LogisticRegression

from audit_model_history import instant
from model_base import MIN_OOS, MIN_OOS_DATES, finite, training_before
from model_goals import fingerprint

VERSION = 'nhl-totals-final-context-5v5-v0.1'
FEATURES = ('total_crossed_xg_5v5_per60', 'combined_rest_days')
LINES = (4.5, 5.5, 6.5)
LINE_KEYS = tuple(str(v) for v in LINES)
CLASS_LABELS = ('1_to_4', '5', '6', '7_or_more')
MIN_TRAIN = 40
MIN_PER_CLASS = 5
SCOPE = 'official_final_total_including_ot_so'


def category(total):
    if type(total) is not int or total < 1:
        raise ValueError('Total final ausente o no válido; no puede ser cero en un final sin empate')
    return 0 if total <= 4 else 1 if total == 5 else 2 if total == 6 else 3


def valid_x(x):
    return (isinstance(x, (list, tuple)) and len(x) == len(FEATURES) and all(finite(v) and v >= 0 for v in x)
            and int(x[1]) == x[1])


def coverage(rows):
    counts = Counter(category(r['total_goals']) for r in rows if r.get('total_goals') is not None)
    return {CLASS_LABELS[i]: counts[i] for i in range(4)}


def validate_training(rows):
    if len({r['game_id'] for r in rows}) != len(rows):
        raise ValueError('Partidos duplicados')
    for row in rows:
        if type(row['total_category']) is not int or category(row['total_goals']) != row['total_category'] or not valid_x(row['x_totals']):
            raise ValueError('Categoría o variables incompatibles')
    sample = coverage(rows)
    if len(rows) < MIN_TRAIN or min(sample.values()) < MIN_PER_CLASS:
        raise ValueError('Muestra insuficiente: se requieren 40 partidos y al menos 5 en cada categoría; cobertura=' + str(sample))
    return sample


def fit_classifier(x, y, intercept):
    classifier = LogisticRegression(penalty='l2', C=1.0, fit_intercept=intercept, solver='lbfgs', max_iter=1000, tol=1e-8)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always', ConvergenceWarning)
        classifier.fit(x, y)
        if any(issubclass(w.category, ConvergenceWarning) for w in caught):
            raise ValueError('El clasificador de totales no convergió')
    if list(classifier.classes_) != [0, 1, 2, 3]:
        raise ValueError('El ajuste no conserva las cuatro categorías')
    return classifier


def softmax(logits):
    if len(logits) != 4 or not all(finite(v) for v in logits):
        raise ValueError('Parámetros o combinación de variables no finitos')
    top = max(logits)
    exp = [math.exp(v - top) for v in logits]
    total = sum(exp)
    probabilities = [v / total for v in exp]
    if not all(0 < p < 1 for p in probabilities):
        raise ValueError('Saturación numérica; no se recortan porcentajes para ocultarla')
    return probabilities


def markets(probabilities):
    if (len(probabilities) != 4 or not all(finite(p) and 0 <= p <= 1 for p in probabilities) or
            not math.isclose(sum(probabilities), 1.0, rel_tol=0, abs_tol=1e-12)):
        raise ValueError('Distribución de categorías no válida')
    return {key: dict(over=sum(probabilities[i + 1:]), under=sum(probabilities[:i + 1])) for i, key in enumerate(LINE_KEYS)}


def valid_markets(probabilities):
    try:
        return (set(probabilities) == set(LINE_KEYS) and
                all(finite(probabilities[k][s]) and 0 <= probabilities[k][s] <= 1 for k in LINE_KEYS for s in ('over', 'under')) and
                all(math.isclose(probabilities[k]['over'] + probabilities[k]['under'], 1, rel_tol=0, abs_tol=1e-12) for k in LINE_KEYS) and
                all(probabilities[LINE_KEYS[i]]['over'] >= probabilities[LINE_KEYS[i + 1]]['over'] for i in range(2)))
    except (KeyError, TypeError):
        return False


def fit(rows):
    sample = validate_training(rows)
    x, y = [r['x_totals'] for r in rows], [r['total_category'] for r in rows]
    means = [statistics.mean(v[j] for v in x) for j in range(len(FEATURES))]
    raw_scales = [statistics.pstdev(v[j] for v in x) for j in range(len(FEATURES))]
    scales = [v if v > 0 else 1.0 for v in raw_scales]
    standardized = [[(v[j] - means[j]) / scales[j] for j in range(len(FEATURES))] for v in x]
    estimator = fit_classifier(standardized, y, True)
    constant = fit_classifier([[1.0] for _ in rows], y, False)
    baseline_categories = [float(v) for v in constant.predict_proba([[1.0]])[0]]
    provenance = sorted([{k: r.get(k) for k in ('game_id', 'x_totals', 'total_goals', 'total_category',
                         'sources', 'label_evidence', 'input_available_at', 'label_available_at')} for r in rows], key=lambda r: r['game_id'])
    model = dict(version=VERSION, scope=SCOPE, features=list(FEATURES), classes=list(CLASS_LABELS), lines=list(LINES),
        means=means, scales=scales, constant_features=[FEATURES[j] for j, v in enumerate(raw_scales) if v == 0],
        training_ranges=[[min(v[j] for v in x), max(v[j] for v in x)] for j in range(len(FEATURES))],
        coefficients=[[float(v) for v in vector] for vector in estimator.coef_], intercepts=[float(v) for v in estimator.intercept_],
        training_games=len(rows), training_game_ids=sorted(r['game_id'] for r in rows), class_counts=sample,
        training_sha256=fingerprint(provenance), library='scikit-learn', library_version=sklearn.__version__,
        numerical_dependencies={n: package_version(n) for n in ('numpy', 'scipy')},
        configuration=dict(C=1.0, penalty='l2', solver='lbfgs', max_iter=1000, tol=1e-8, fit_intercept=True, loss='multinomial'),
        baseline_uniform=markets([.25] * 4), baseline_constant=markets(baseline_categories),
        baseline_constant_parameters=dict(coefficients=[[float(v) for v in vector] for vector in constant.coef_],
            configuration=dict(C=1.0, penalty='l2', solver='lbfgs', max_iter=1000, tol=1e-8, fit_intercept=False, loss='multinomial')),
        note='Categorías finales incluyendo OT/SO. No utiliza las medias de goles como probabilidades ni modela un marcador exacto.')
    restored = predict(model, x[0])['class_probabilities']
    original = estimator.predict_proba([standardized[0]])[0]
    if not all(math.isclose(a, b, rel_tol=0, abs_tol=1e-10) for a, b in zip(restored, original)):
        raise ValueError('La inferencia desde parámetros no coincide con el motor')
    return model


def predict(model, x):
    if model.get('version') != VERSION or model.get('scope') != SCOPE or model.get('classes') != list(CLASS_LABELS):
        raise ValueError('Versión, alcance o categorías incompatibles')
    if not valid_x(x):
        raise ValueError('Variables ausentes o inválidas; no se completan con cero')
    if (len(model['means']) != 2 or len(model['scales']) != 2 or len(model['coefficients']) != 4 or
        len(model['intercepts']) != 4 or any(len(v) != 2 for v in model['coefficients']) or
        not all(finite(v) for v in model['means'] + model['intercepts']) or
        not all(finite(v) and v > 0 for v in model['scales'])):
        raise ValueError('Parámetros del modelo no válidos')
    z = [(v - mean) / scale for v, mean, scale in zip(x, model['means'], model['scales'])]
    logits = [intercept + sum(b * v for b, v in zip(vector, z)) for vector, intercept in zip(model['coefficients'], model['intercepts'])]
    probabilities = softmax(logits)
    result = markets(probabilities)
    if not valid_markets(result) or not all(0 < result[k][s] < 1 for k in LINE_KEYS for s in ('over', 'under')):
        raise ValueError('Probabilidades de líneas incoherentes o saturadas; no se recortan')
    extrapolation = [dict(feature=name, value=v, training_range=[lo, hi])
                     for name, v, (lo, hi) in zip(FEATURES, x, model['training_ranges']) if v < lo or v > hi]
    return dict(class_probabilities=probabilities, totals_probabilities=result, extrapolation=extrapolation,
                confidence=None, probability_interval=None)


def aggregate_scores(predictions):
    if len({r['game_id'] for r in predictions}) != len(predictions):
        raise ValueError('No se cuentan varias veces los mismos partidos')
    for row in predictions:
        category(row['total_goals'])
        if not all(valid_markets(row[key]) for key in ('totals_probabilities', 'baseline_uniform', 'baseline_constant')):
            raise ValueError('Probabilidades de evaluación no válidas')
    report = dict(status='Validación pendiente', n_oos=len(predictions), n_dates=len({r['target_day'] for r in predictions}),
        brier_model=None, brier_uniform=None, brier_constant=None, calibration=None, confidence=None, probability_interval=None,
        mae=None, mae_status='No aplica: este clasificador no proyecta magnitudes.',
        outcome_counts={k:dict(over=sum(r['total_goals'] > float(k) for r in predictions),
                               under=sum(r['total_goals'] < float(k) for r in predictions)) for k in LINE_KEYS},
        policy=dict(minimum_oos_games=MIN_OOS, minimum_oos_dates=MIN_OOS_DATES, minimum_calibration_cell=10,
                    note='Límites operativos; no certifican calibración ni precisión. Las tres líneas no triplican el número de partidos.'))
    if report['n_oos'] < MIN_OOS or report['n_dates'] < MIN_OOS_DATES:
        return report
    for output, key in [('brier_model', 'totals_probabilities'), ('brier_uniform', 'baseline_uniform'), ('brier_constant', 'baseline_constant')]:
        report[output] = {k: statistics.mean((r[key][k]['over'] - int(r['total_goals'] > float(k))) ** 2 for r in predictions) for k in LINE_KEYS}
    report['calibration'] = {}
    for key in LINE_KEYS:
        bins = []
        for lower, upper in [(0, .2), (.2, .4), (.4, .6), (.6, .8), (.8, 1.0)]:
            selected = [r for r in predictions if lower <= r['totals_probabilities'][key]['over'] and
                        (r['totals_probabilities'][key]['over'] < upper or upper == 1.0)]
            n = len(selected)
            bins.append(dict(lower=lower, upper=upper, sample=n,
                mean_predicted=statistics.mean(r['totals_probabilities'][key]['over'] for r in selected) if n >= 10 else None,
                observed_over_rate=statistics.mean(int(r['total_goals'] > float(key)) for r in selected) if n >= 10 else None,
                status='diagnostic_only' if n >= 10 else 'Muestra insuficiente'))
        report['calibration'][key] = bins
    report['status'] = 'Diagnóstico temporal disponible; requiere revisión'
    return report


def temporal_evaluation(rows):
    groups = defaultdict(list)
    for row in rows:
        if row.get('total_goals') is not None and row['game_type'] == 2:
            day = instant(row['start_time_utc']).astimezone(ZoneInfo('America/Caracas')).date().isoformat()
            groups[(row['season'], day)].append(row)
    folds, predictions, models = [], [], []
    for (season, day), targets in sorted(groups.items()):
        cutoff = min(instant(r['start_time_utc']) for r in targets) - timedelta(seconds=90)
        train = training_before(rows, cutoff, day, season)
        fold = dict(season=season, target_day=day, training_cutoff=cutoff.isoformat(), training_games=len(train),
                    class_counts=coverage(train), target_games=len(targets), status='not_fitted', issues=[])
        try:
            model = fit(train)
            model.update(season=season, target_day=day, training_cutoff=cutoff.isoformat())
        except ValueError as error:
            fold['issues'].append(str(error)); folds.append(fold); continue
        models.append(model)
        for row in targets:
            try:
                if instant(row['input_available_at']) >= instant(row['start_time_utc']) - timedelta(seconds=90):
                    raise ValueError('Variables sin margen prepartido de 90 segundos')
                if row['game_id'] in model['training_game_ids']:
                    raise ValueError('Objetivo presente en entrenamiento')
                prediction = predict(model, row['x_totals'])
                predictions.append(dict(game_id=row['game_id'], target_day=day, season=season, total_goals=row['total_goals'],
                    **prediction, baseline_uniform=model['baseline_uniform'], baseline_constant=model['baseline_constant'],
                    training_games=len(train), training_cutoff=cutoff.isoformat(), model_version=VERSION,
                    training_sha256=model['training_sha256'], kind='retrospective_temporal_simulation_from_archived_inputs'))
            except ValueError as error:
                fold['issues'].append(row['game_id'] + ': ' + str(error))
        fold['status'] = 'fitted_temporal_diagnostic'; folds.append(fold)
    return dict(folds=folds, predictions=predictions, models=models, evaluation=aggregate_scores(predictions),
                note='Simulación retrospectiva de entradas archivadas. No equivale a probabilidades publicadas antes de esos partidos.')
