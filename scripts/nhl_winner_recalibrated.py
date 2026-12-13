"""Recalibración experimental del ganador NHL: solo intercepto sobre la v0.1.

La v0.1 (``nhl-winner-context-5v5-v0.1``) no se toca ni se reentrena aquí.
Esta versión toma su probabilidad local ya publicada y le suma un único
desplazamiento en escala logit (recalibración tipo Platt con pendiente fija
en 1):

    logit(p_v0.2) = logit(p_v0.1) + delta

``delta`` se estima en cada corte usando únicamente pronósticos v0.1 que ya
estaban congelados, publicados antes del inicio y con resultado conocido
antes del corte, de jornadas (día de Caracas) anteriores a la del partido
objetivo y de la misma temporada. Nunca usa el partido objetivo ni partidos
de su misma jornada, así que no hay fuga del resultado que se pronostica.

La estimación es logística de solo intercepto con el logit v0.1 como offset
y una prior normal N(0, tau) que encoge ``delta`` hacia cero: si la v0.1 ya
estuviera calibrada, la corrección tiende a desaparecer en vez de quedarse
pegada. Con muestra de calibración insuficiente, ``delta`` es exactamente
cero y la v0.2 coincide con la v0.1. ``delta`` además tiene un tope duro.

El registro de esta versión es separado e inmutable, con el mismo patrón de
captura prospectiva de la v0.1: renovación antes del inicio, congelación al
iniciar, prueba de publicación en un commit anterior al inicio y evaluación
solo sobre pronósticos publicados antes del inicio. Sin prueba de
publicación no se evalúa. No recomienda apuestas ni activa decisiones.
"""
import copy
from datetime import timedelta
import hashlib
import json
import math
import re
import statistics
from zoneinfo import ZoneInfo

VERSION = 'nhl-winner-recalibrated-v0.2'
BASE_VERSION = 'nhl-winner-context-5v5-v0.1'
# Prior N(0, TAU) sobre delta (logit): encogimiento conservador fijado a
# priori. Con ~200 partidos de calibración y el sesgo observado hasta el
# 2026-12-13, delta inicial queda cerca de +0.34 (ver docs), no en el
# máximo sin penalizar (+0.40).
TAU = 0.35
MIN_CALIBRATION_GAMES = 50
MIN_CALIBRATION_DATES = 10
MAX_ABS_DELTA = 0.60
MIN_OOS = 50
MIN_OOS_DATES = 10
CARACAS = ZoneInfo('America/Caracas')


def finite(value):
    return not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value)


def instant(value):
    from datetime import datetime
    if not isinstance(value, str):
        raise ValueError('Marca de tiempo no válida')
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.tzinfo is None:
        raise ValueError('Marca de tiempo sin zona horaria')
    return parsed


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()
    ).hexdigest()


def sigmoid(z):
    if z >= 0:
        return 1 / (1 + math.exp(-z))
    ez = math.exp(z)
    return ez / (1 + ez)


def logit(p):
    if not finite(p) or not 0 < p < 1:
        raise ValueError('Probabilidad fuera de (0, 1); no se completa ni se recorta')
    return math.log(p / (1 - p))


def recalibrate(p_home_v01, delta):
    """Probabilidad local recalibrada. Con delta=0 devuelve la v0.1 exacta."""
    if not finite(delta) or abs(delta) > MAX_ABS_DELTA:
        raise ValueError('Delta fuera del tope permitido')
    if delta == 0:
        logit(p_home_v01)  # valida el rango sin alterar el valor
        return float(p_home_v01)
    return sigmoid(logit(p_home_v01) + delta)


def caracas_day(start_time_utc):
    return instant(start_time_utc).astimezone(CARACAS).date().isoformat()


def _valid_base_entry(entry):
    """Pronóstico v0.1 elegible como evidencia de calibración o como base."""
    try:
        body = entry['prediction']
        return (
            body['version'] == BASE_VERSION
            and body['scope'] == 'final_including_ot_so'
            and body['game_type'] == 2
            and finite(body['p_home']) and 0 < body['p_home'] < 1
            and entry.get('prediction_sha256') == digest(body)
            and instant(body['generated_at']) < instant(body['start_time_utc'])
        )
    except (KeyError, TypeError, ValueError):
        return False


def _published_before_start(entry):
    try:
        body, publication = entry['prediction'], entry.get('publication')
        return bool(
            publication
            and re.fullmatch(r'[0-9a-f]{40}', publication['commit'])
            and instant(body['generated_at']).replace(microsecond=0)
            <= instant(publication['committed_at']) < instant(body['start_time_utc'])
        )
    except (KeyError, TypeError, ValueError):
        return False


def calibration_sample(base_ledger, *, target_game_id, target_day, season, cutoff):
    """Filas (p_v0.1, y) conocidas antes del corte, sin fuga del objetivo.

    Solo entran pronósticos v0.1 congelados, publicados antes del inicio,
    sin marcas de revisión, de la misma temporada, de jornadas de Caracas
    anteriores a la del objetivo y cuyo resultado ya estaba registrado
    (documento y commit) antes del corte. El partido objetivo nunca entra,
    aunque ya tuviera resultado, porque su jornada no es anterior a sí misma
    y además se excluye por id de forma explícita.
    """
    rows = []
    for gid, entry in (base_ledger.get('games') or {}).items():
        if gid == target_game_id or not entry.get('frozen'):
            continue
        if entry.get('timing_review') or entry.get('result_review'):
            continue
        if not _valid_base_entry(entry) or not _published_before_start(entry):
            continue
        body, result = entry['prediction'], entry.get('result')
        if not result or body.get('season') != season:
            continue
        try:
            y = result['home_win_including_ot_so']
            home, away = result['home_final_score'], result['away_final_score']
            if type(y) is not int or y not in (0, 1):
                continue
            if type(home) is not int or type(away) is not int or home == away or y != int(home > away):
                continue
            if caracas_day(body['start_time_utc']) >= target_day:
                continue
            if instant(result['committed_at']) >= cutoff:
                continue
            if instant(result['document_updated_at']) >= cutoff:
                continue
        except (KeyError, TypeError, ValueError):
            continue
        rows.append(dict(game_id=gid, p_home_v01=body['p_home'], y=y,
                         start_time_utc=body['start_time_utc'],
                         result_committed_at=result['committed_at']))
    return sorted(rows, key=lambda r: (r['start_time_utc'], r['game_id']))


def fit_delta(rows):
    """Delta penalizado de solo intercepto; cero si la muestra no alcanza."""
    dates = {caracas_day(r['start_time_utc']) for r in rows}
    summary = dict(
        n=len(rows), n_dates=len(dates), tau=TAU,
        minimum_games=MIN_CALIBRATION_GAMES, minimum_dates=MIN_CALIBRATION_DATES,
        max_abs_delta=MAX_ABS_DELTA, capped=False,
        mean_predicted_v01=statistics.mean(r['p_home_v01'] for r in rows) if rows else None,
        observed_home_win_rate=statistics.mean(r['y'] for r in rows) if rows else None,
        first_start=min((r['start_time_utc'] for r in rows), default=None),
        last_start=max((r['start_time_utc'] for r in rows), default=None),
        calibration_sha256=digest([
            {key: r[key] for key in ('game_id', 'p_home_v01', 'y', 'result_committed_at')}
            for r in rows
        ]),
    )
    if len(rows) < MIN_CALIBRATION_GAMES or len(dates) < MIN_CALIBRATION_DATES:
        return 0.0, {**summary, 'status': 'insufficient_calibration_sample_delta_zero'}
    if {r['y'] for r in rows} != {0, 1}:
        return 0.0, {**summary, 'status': 'single_outcome_class_delta_zero'}
    offsets = [logit(r['p_home_v01']) for r in rows]
    delta = 0.0
    for _ in range(100):
        gradient = -delta / TAU ** 2
        hessian = 1 / TAU ** 2
        for offset, row in zip(offsets, rows):
            q = sigmoid(offset + delta)
            gradient += row['y'] - q
            hessian += q * (1 - q)
        step = gradient / hessian
        delta += step
        if abs(step) < 1e-12:
            break
    if not finite(delta):
        raise ValueError('La recalibración no produjo un delta finito')
    capped = abs(delta) > MAX_ABS_DELTA
    delta = max(-MAX_ABS_DELTA, min(MAX_ABS_DELTA, delta))
    return delta, {**summary, 'status': 'penalized_intercept_only', 'capped': capped}


def valid_prediction(body):
    try:
        return (
            body['version'] == VERSION
            and body['base_version'] == BASE_VERSION
            and body['scope'] == 'final_including_ot_so'
            and body['game_type'] == 2
            and body['confidence'] is None
            and finite(body['p_home']) and 0 <= body['p_home'] <= 1
            and finite(body['p_away']) and abs(body['p_home'] + body['p_away'] - 1) < 1e-12
            and finite(body['p_home_v01']) and 0 < body['p_home_v01'] < 1
            and finite(body['delta_logit']) and abs(body['delta_logit']) <= MAX_ABS_DELTA
            and abs(recalibrate(body['p_home_v01'], body['delta_logit']) - body['p_home']) < 1e-12
            and body['baseline_equal'] == .5
            and finite(body['baseline_home_only']) and 0 <= body['baseline_home_only'] <= 1
            and instant(body['calibration_cutoff']) <= instant(body['generated_at'])
            < instant(body['start_time_utc'])
        )
    except (KeyError, TypeError, ValueError):
        return False


def valid_publication(entry):
    body = entry.get('prediction')
    return bool(body and valid_prediction(body)
                and entry.get('prediction_sha256') == digest(body)
                and _published_before_start(entry))


def empty_ledger():
    return dict(schema_version=1, model_version=VERSION, base_version=BASE_VERSION,
                games={}, updated_at=None, latest_calibration=None)


def _same_fixture(body, base_body):
    return all(body.get(key) == base_body.get(key) for key in
               ('game_id', 'season', 'game_type', 'start_time_utc', 'home_team_id', 'away_team_id'))


def advance(previous, base_ledger, now, publication):
    """Avanza el registro v0.2 sin mutar el registro v0.1 ni el anterior.

    ``publication`` es el último commit que tocó el archivo v0.2 en main
    (o None si aún no existe); igual que en la v0.1, la prueba de
    publicación se asigna en la ejecución siguiente a la que escribió el
    cuerpo, y un commit al inicio o posterior no cuenta como pronóstico
    prepartido válido.
    """
    if previous.get('schema_version') != 1 or previous.get('model_version') != VERSION:
        raise ValueError('El registro recalibrado pertenece a otra versión: requiere migración explícita')
    ledger = copy.deepcopy(previous)
    base_games = base_ledger.get('games') or {}

    for gid, entry in ledger['games'].items():
        body = entry.get('prediction')
        if not body or not valid_prediction(body) or entry.get('prediction_sha256') != digest(body):
            raise ValueError('Predicción recalibrada guardada incompatible o modificada: ' + gid)
        if entry.get('publication') is None and publication is not None:
            entry['publication'] = copy.deepcopy(publication)
        base_entry = base_games.get(gid)
        if base_entry is not None:
            base_body = base_entry.get('prediction') or {}
            if not _same_fixture(body, base_body) or base_entry.get('timing_review'):
                entry['timing_review'] = 'Cambio de horario o identidad en la base; se conserva el pronóstico original.'
        if now >= instant(body['start_time_utc']) or entry.get('timing_review'):
            entry['frozen'] = True
            entry.setdefault('frozen_at', now.isoformat())
            entry['publication_status'] = ('published_before_start' if valid_publication(entry)
                                           else 'late_or_unverified_publication')

    latest_calibration = None
    for gid, base_entry in sorted(base_games.items()):
        old = ledger['games'].get(gid)
        if old and (old.get('frozen') or old.get('timing_review')):
            continue
        if base_entry.get('frozen') or base_entry.get('timing_review'):
            continue
        if not _valid_base_entry(base_entry):
            continue  # Sin base válida no se inventa pronóstico recalibrado.
        base_body = base_entry['prediction']
        start = instant(base_body['start_time_utc'])
        if now + timedelta(seconds=90) >= start or instant(base_body['generated_at']) > now:
            continue
        rows = calibration_sample(
            base_ledger, target_game_id=gid,
            target_day=caracas_day(base_body['start_time_utc']),
            season=base_body.get('season'), cutoff=now)
        delta, summary = fit_delta(rows)
        latest_calibration = {**summary, 'delta_logit': delta, 'cutoff': now.isoformat()}
        p_home = recalibrate(base_body['p_home'], delta)
        body = dict(
            game_id=gid, season=base_body.get('season'), game_type=2,
            start_time_utc=base_body['start_time_utc'],
            home_team_id=base_body.get('home_team_id'), away_team_id=base_body.get('away_team_id'),
            p_home=p_home, p_away=1 - p_home, p_home_v01=base_body['p_home'],
            delta_logit=delta, baseline_equal=.5,
            baseline_home_only=base_body.get('baseline_home_only'),
            version=VERSION, base_version=BASE_VERSION,
            base_prediction_sha256=base_entry.get('prediction_sha256'),
            base_model_id=base_body.get('model_id'),
            base_training_sha256=base_body.get('training_sha256'),
            calibration=summary, calibration_cutoff=now.isoformat(),
            generated_at=now.isoformat(), scope='final_including_ot_so',
            status='experimental_recalibrated_shadow_prediction', confidence=None,
            caveats=['Recalibración de solo intercepto sobre la v0.1; pendiente de evaluación prospectiva.',
                     'No es una recomendación de apuesta ni activa el centro de decisiones.'],
        )
        if not valid_prediction(body):
            raise ValueError('Pronóstico recalibrado sin formato válido: ' + gid)
        if old is not None:
            old_body = old['prediction']
            essential = ('p_home_v01', 'delta_logit', 'base_prediction_sha256')
            if (all(old_body.get(key) == body.get(key) for key in essential)
                    and old_body['calibration']['calibration_sha256']
                    == body['calibration']['calibration_sha256']):
                continue  # Sin cambios esenciales: no se renueva ni se genera churn.
        ledger['games'][gid] = dict(prediction=body, prediction_sha256=digest(body),
                                    publication=None,
                                    publication_status='awaiting_commit_verification',
                                    frozen=False, result=None)

    # Adjuntar resultados nunca altera el cuerpo ni el hash del pronóstico.
    for gid, entry in ledger['games'].items():
        base_entry = base_games.get(gid) or {}
        result = base_entry.get('result')
        if not result or not entry.get('frozen'):
            continue
        body = entry['prediction']
        try:
            home, away = result['home_final_score'], result['away_final_score']
            y = result['home_win_including_ot_so']
            ok = (_same_fixture(body, result)
                  and type(home) is int and type(away) is int and min(home, away) >= 0
                  and home != away and type(y) is int and y == int(home > away)
                  and instant(result['committed_at']) >= instant(body['start_time_utc']))
        except (KeyError, TypeError, ValueError):
            ok = False
        if not ok or base_entry.get('result_review'):
            entry['result_review'] = 'Resultado o identidad pendientes de revisión'
            continue
        if entry.get('result') and entry['result']['home_win_including_ot_so'] != y:
            entry['result_review'] = 'El resultado cambió; se conserva el anterior'
            continue
        entry['result'] = copy.deepcopy(result)

    ledger['updated_at'] = now.isoformat()
    if latest_calibration is not None:
        ledger['latest_calibration'] = latest_calibration
    return ledger


def evaluate(ledger):
    """Evaluación prospectiva pareada v0.2 contra v0.1 en los mismos partidos."""
    rows = []
    for gid, entry in ledger['games'].items():
        if (not entry.get('frozen') or not valid_publication(entry)
                or entry.get('timing_review') or entry.get('result_review')
                or entry.get('result') is None):
            continue
        body = entry['prediction']
        rows.append(dict(
            game_id=gid, target_day=caracas_day(body['start_time_utc']),
            p_home=body['p_home'], p_home_v01=body['p_home_v01'],
            baseline_equal=body['baseline_equal'],
            baseline_home_only=body['baseline_home_only'],
            delta_logit=body['delta_logit'],
            y=entry['result']['home_win_including_ot_so'],
            kind='frozen_prospective_recalibrated_prediction'))
    rows.sort(key=lambda r: (r['target_day'], r['game_id']))
    dates = {r['target_day'] for r in rows}
    metrics = dict(
        status='Validación pendiente', n_oos=len(rows), n_dates=len(dates),
        brier_recalibrated=None, brier_v01=None, brier_equal=None, brier_home_only=None,
        paired_brier_difference_recalibrated_minus_v01=None, calibration=None,
        mean_predicted_recalibrated=None, mean_predicted_v01=None,
        observed_home_win_rate=None,
        policy=dict(minimum_oos_games=MIN_OOS, minimum_oos_dates=MIN_OOS_DATES,
                    note='Umbrales operativos para mostrar un diagnóstico agregado; '
                         'no certifican precisión ni calibración.'))
    if len(rows) >= MIN_OOS and len(dates) >= MIN_OOS_DATES:
        for key, field in [('brier_recalibrated', 'p_home'), ('brier_v01', 'p_home_v01'),
                           ('brier_equal', 'baseline_equal'),
                           ('brier_home_only', 'baseline_home_only')]:
            metrics[key] = statistics.mean((r[field] - r['y']) ** 2 for r in rows)
        metrics['paired_brier_difference_recalibrated_minus_v01'] = (
            metrics['brier_recalibrated'] - metrics['brier_v01'])
        metrics['mean_predicted_recalibrated'] = statistics.mean(r['p_home'] for r in rows)
        metrics['mean_predicted_v01'] = statistics.mean(r['p_home_v01'] for r in rows)
        metrics['observed_home_win_rate'] = statistics.mean(r['y'] for r in rows)
        bins = []
        for lo, hi in [(0, .2), (.2, .4), (.4, .6), (.6, .8), (.8, 1.0)]:
            selected = [r for r in rows if lo <= r['p_home'] and (r['p_home'] < hi or hi == 1.0)]
            n = len(selected)
            bins.append(dict(lower=lo, upper=hi, sample=n,
                             mean_predicted=(statistics.mean(r['p_home'] for r in selected)
                                             if n >= 10 else None),
                             observed_home_win_rate=(statistics.mean(r['y'] for r in selected)
                                                     if n >= 10 else None),
                             status='diagnostic_only' if n >= 10 else 'Muestra insuficiente'))
        metrics.update(status='Diagnóstico temporal disponible; requiere revisión',
                       calibration=bins)
    return dict(kind='prospective_published_predictions_only', observations=rows,
                metrics=metrics,
                note='Solo pronósticos v0.2 congelados y publicados antes del inicio, '
                     'comparados con la v0.1 en los mismos partidos. Los partidos que '
                     'fijaron delta nunca cuentan como evaluación de la v0.2.')


def make_status(ledger, now):
    evaluation = evaluate(ledger)
    entries = list(ledger['games'].values())
    return dict(
        schema_version=1, date=now.astimezone(CARACAS).date().isoformat(),
        updated_at=now.isoformat(), phase='shadow_evaluation',
        target='winner_including_ot_so', validation_status='Validación pendiente',
        model_version=VERSION, base_version=BASE_VERSION,
        method='penalized_intercept_only_recalibration_of_v01',
        tau=TAU, max_abs_delta=MAX_ABS_DELTA,
        minimum_calibration_games=MIN_CALIBRATION_GAMES,
        minimum_calibration_dates=MIN_CALIBRATION_DATES,
        latest_calibration=ledger.get('latest_calibration'),
        evaluation=evaluation['metrics'],
        counts=dict(
            predictions=len(entries),
            frozen=sum(e.get('frozen') is True for e in entries),
            scored=len(evaluation['observations']),
            publication_errors=sum(
                e.get('publication_status') == 'late_or_unverified_publication' for e in entries),
            review_cases=sum(bool(e.get('timing_review') or e.get('result_review')) for e in entries),
        ),
        note='Seguimiento experimental recalibrado de victoria final con OT/SO; '
             'no se muestran porcentajes en la ficha, no se recomiendan apuestas '
             'y el centro de decisiones sigue vacío.',
    )
