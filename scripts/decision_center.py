"""Read-only adapter of reviewed, published B6 outputs. No fitting or odds feeds."""
from datetime import timedelta
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP
import math

from audit_model_history import instant
from build_model_candidate import identity, assert_fixture
from model_goals import fingerprint
from model_suite_checks import eligibility, comparative_guard
from update_model_suite import day, valid_publication

VERSION = 'nhl-decisions-v1'
PRICE_VERSION = 'nhl-binary-price-v1'
TARGET_RETURN = '0.08'
VERSIONS = {
    'core_score': 'nhl-final-score-context-5v5-v0.1',
    'score': 'nhl-final-score-enriched-v0.2',
    **{k: 'nhl-player-counts-usage-v0.1' for k in ('shots', 'goals', 'assists', 'points')},
}
SCORE_SCOPE = 'official_final_score_including_ot_so'
PLAYER_SCOPE = 'official_player_counts_ot_without_so_conditional_on_participation'
PLAYER_LINES = {'shots': ('1.5', '2.5', '3.5'), 'goals': ('0.5',), 'assists': ('0.5',), 'points': ('0.5', '1.5')}
SCORE_MARKETS = ('home_win', 'home_minus_1_5', 'home_plus_1_5', 'away_minus_1_5', 'away_plus_1_5',
                 'total_over_4_5', 'total_over_5_5', 'total_over_6_5',
                 'home_over_1_5', 'home_over_2_5', 'home_over_3_5',
                 'away_over_1_5', 'away_over_2_5', 'away_over_3_5')
LIMITS = [
    'Las pruebas de programación y los mínimos de muestra no aprueban un modelo. Se exige revisión explícita por versión.',
    'Sin cuotas externas: no se calcula edge disponible, BET, confianza ni stake automático. La comparación del precio es manual.',
    'La cuota mínima es un umbral de precio con objetivo EV del 8%; no incorpora un ajuste por incertidumbre ni garantiza beneficio.',
    'Marcador final con OT y el único gol asignado al ganador del SO; no hay victoria reglamentaria.',
    'Jugadores: OT incluido, SO excluido; condicional a participar. DNP y ausencia no equivalen a cero.',
    'Las frecuencias históricas del bloque 5 son descriptivas y no sustituyen las probabilidades aprobadas.',
    'No hay probabilidad conjunta verificada. Las combinadas y sus cuotas permanecen pendientes; no se multiplican marginales.',
    'No se mezclan versiones ni se cuentan líneas como partidos. Las alternativas de un encuentro comparten exposición.',
    'Se conservan discrepancias NHL/MoneyPuck; xA sin cobertura contrastada; on/off no es con/sin un compañero.',
    'No existe una serie verificada de cambios históricos de línea. H2H permanece pendiente y fuera de este desarrollo.',
    'Banca e historial son registros manuales locales, sin sincronización entre dispositivos. Exportar permite conservar una copia.',
]


def probability(value):
    return type(value) in (int, float) and math.isfinite(value) and 0 < value < 1


def price(p):
    if not probability(p):
        raise ValueError('Probabilidad fuera del intervalo abierto (0,1)')
    value = Decimal(str(p))
    return dict(fair_odds=str((1 / value).quantize(Decimal('.01'), rounding=ROUND_HALF_UP)),
                minimum_odds=str(((1 + Decimal(TARGET_RETURN)) / value).quantize(Decimal('.01'), rounding=ROUND_CEILING)))


def fresh(data, schedule, now, minutes=90):
    if not isinstance(data, dict) or data.get('date') != schedule.get('date'):
        raise ValueError('Archivo ausente o de otra jornada')
    age = now - instant(data['updated_at'])
    if not -timedelta(seconds=5) <= age <= timedelta(minutes=minutes):
        raise ValueError('Vigencia no verificable; fecha futura o antigua')


def check_schedule(schedule, now):
    fresh(schedule, schedule, now, 180)
    if schedule['date'] != day(now.isoformat()):
        raise ValueError('Calendario fuera de la jornada de Caracas')
    games = schedule['games']
    if not isinstance(games, list) or len({str(g['id']) for g in games}) != len(games):
        raise ValueError('Calendario con encuentros duplicados o formato inválido')
    for g in games:
        identity(g)
        instant(g['startTimeUTC'])


def evaluation_contract(e, channel):
    score = channel in ('score', 'core_score')
    markets = set(SCORE_MARKETS if score else PLAYER_LINES[channel])
    magnitudes = {'home', 'away', 'total'} if score else {channel}
    refs = {'constant', 'xg_only'} if channel == 'core_score' else {'constant', 'context_5v5_rest'} if score else {'constant', 'prior_rate'}
    if any(type(e.get(k)) is not int for k in ('n_observations', 'n_games', 'n_dates')) or not 10 <= e['n_dates'] <= e['n_games'] <= e['n_observations'] or (score and e['n_games'] != e['n_observations']):
        raise ValueError('Partidos, jornadas y apariciones incompatibles')
    if e.get('confidence') is not None or set(e['brier']) != {'model', *refs} or set(e['mae']) != {'model', *refs}:
        raise ValueError('Referencias o confianza del diagnóstico incompatibles')
    for values in e['brier'].values():
        if set(values) != markets or any(type(v) not in (int, float) or not math.isfinite(v) or not 0 <= v <= 1 for v in values.values()):
            raise ValueError('Brier no verificado')
    for values in e['mae'].values():
        if set(values) != magnitudes or any(type(v) not in (int, float) or not math.isfinite(v) or v < 0 for v in values.values()):
            raise ValueError('MAE no verificado')
    if set(e['calibration']) != markets or set(e['interval_coverage']) != magnitudes:
        raise ValueError('Calibración o cobertura incompletas')
    for bins in e['calibration'].values():
        if len(bins) != 5 or sum(b['n'] for b in bins) != e['n_observations']:
            raise ValueError('Calibración sin recuentos verificables')
        for i, b in enumerate(bins):
            if b['lower'] != i / 5 or b['upper'] != (i + 1) / 5 or type(b['n']) is not int or type(b['n_games']) is not int or not 0 <= b['n_games'] <= b['n']:
                raise ValueError('Celdas de calibración incompatibles')
            enough = b['n'] >= 10 and b['n_games'] >= 10
            if enough:
                if any(type(b[k]) not in (int, float) or not math.isfinite(b[k]) or not 0 <= b[k] <= 1 for k in ('mean_predicted', 'observed')):
                    raise ValueError('Calibración no verificada')
            elif b['mean_predicted'] is not None or b['observed'] is not None:
                raise ValueError('Calibración con muestra insuficiente')
    for interval in e['interval_coverage'].values():
        if interval['n'] != e['n_observations'] or interval['nominal_mass'] != .9 or not 0 <= interval['observed'] <= 1 or not math.isfinite(interval['mean_width']) or interval['mean_width'] < 0:
            raise ValueError('Cobertura de intervalos incompatible')


def channel_gate(channel, state, schedule, reviews, checks, now):
    fresh(state, schedule, now)
    if state.get('schema_version') != 1 or state.get('confidence') is not None or state.get('evaluation_kind') != 'prospective_published_frozen_predictions_only':
        raise ValueError('Contrato del estado B6 incompatible')
    core = channel == 'core_score'
    if core:
        if state.get('model_version') != VERSIONS[channel] or state.get('scope') != SCORE_SCOPE or state.get('phase') != 'shadow_core_score':
            raise ValueError('Versión o resultado del marcador base incompatibles')
        counts, evaluation = state['counts'], state['evaluation']
        if counts['review_cases'] or counts['publication_errors']:
            raise ValueError('Marcador base con casos de publicación o resultado para revisar')
        if counts['evaluated'] != evaluation['n_games'] or counts['evaluated'] != evaluation['n_observations']:
            raise ValueError('Partidos evaluados inconsistentes')
    else:
        if state.get('suite_version') != 'nhl-model-suite-v1' or state.get('phase') != 'experimental_shadow' or state.get('score_version') != VERSIONS['score'] or state.get('player_version') != VERSIONS['shots']:
            raise ValueError('Versión del seguimiento ampliado incompatible')
        counts, evaluation = state['counts'][channel], state['evaluation'][channel]
        if state['review_cases'] or state['label_errors'] or counts['publication_errors']:
            raise ValueError('Seguimiento ampliado con resultados o publicaciones para revisar')
        if counts['evaluated_games'] != evaluation['n_games'] or counts['evaluated'] != evaluation['n_observations']:
            raise ValueError('Apariciones y partidos inconsistentes')
    if state.get('public_predictions_enabled') is not True or (not core and channel not in state.get('enabled_channels', [])):
        raise ValueError('Validación pendiente')
    if not checks or checks.get('status') != 'passed' or (state.get('programming_checks') or {}).get('source_fingerprint') != checks.get('source_fingerprint'):
        raise ValueError('Pruebas del código B6 pendientes de renovar en Actions')
    review = reviews.get('channels', {}).get(channel)
    if not review or review.get('model_version') != VERSIONS[channel] or review.get('source_fingerprint') != checks['source_fingerprint'] or not review.get('review_note', '').strip():
        raise ValueError('Revisión estadística explícita de esta versión pendiente')
    if fingerprint(review.get('reviewed_evaluation')) != review.get('evaluation_sha256'):
        raise ValueError('Huella de la revisión estadística incompatible')
    if instant(review['reviewed_at']) > now + timedelta(seconds=5):
        raise ValueError('Revisión estadística con fecha futura')
    for e in (evaluation, review['reviewed_evaluation']):
        if not eligibility(e, 'score' if channel in ('core_score', 'score') else channel) or not comparative_guard(e):
            raise ValueError('Muestra o comparación fuera de muestra pendiente')
        evaluation_contract(e, channel)
    return review


def publication_evidence(entry, channel, output, game, verify, now):
    """Read ledger only for provenance after the published-output gate passed."""
    assert_fixture(entry['identity'], identity(game))
    if entry.get('review') or entry.get('result_review') or entry.get('frozen') or entry.get('result'):
        raise ValueError('Registro congelado, con resultado o en revisión')
    core = channel == 'core_score'
    component = entry['features'] if core else entry['components']['score' if channel == 'score' else 'players']
    forecast = entry['forecast'] if core else entry['forecasts'][channel]
    for kind, item in [('input', component), ('forecast', forecast)]:
        if not valid_publication(item, game['startTimeUTC']) or instant(item['publication']['committed_at']) > now:
            raise ValueError('Publicación prepartido sin verificar')
        verify(channel, str(game['id']), kind, item)
    body = forecast['body']
    if core and (body.get('model_version') != VERSIONS[channel] or body.get('scope') != SCORE_SCOPE):
        raise ValueError('Versión del pronóstico incompatible')
    if not core and (body.get('suite_version') != 'nhl-model-suite-v1' or body.get('channel') != channel):
        raise ValueError('Canal del pronóstico incompatible')
    assert_fixture(body if core else body['identity'], identity(game))
    if body['input_sha256'] != component['sha256'] or fingerprint(output) != fingerprint(body['output']):
        raise ValueError('La salida publicada difiere de su cuerpo original')
    generated, cutoff = instant(body['generated_at']), instant(body['training_cutoff'])
    if not cutoff <= generated < instant(game['startTimeUTC']) - timedelta(seconds=90) or instant(component['body']['generated_at']) > generated:
        raise ValueError('Cortes de entrenamiento, entrada o pronóstico incompatibles')
    return dict(input_sha256=component['sha256'], forecast_sha256=forecast['sha256'],
                input_publication=component['publication'], forecast_publication=forecast['publication'],
                generated_at=body['generated_at'], training_cutoff=body['training_cutoff'],
                source_head=body['source_head'], model_ids=body['model_ids'])


def score_selections(prediction):
    p = prediction['probabilities']
    if set(p) != set(SCORE_MARKETS) or not all(probability(v) for v in p.values()):
        raise ValueError('Mercados del marcador incompatibles')
    # Complements are defined for these binary half-goal events only; no joint events.
    values = [('home_win', p['home_win']), ('away_win', 1 - p['home_win'])]
    for key in SCORE_MARKETS[1:]:
        values.append((key, p[key]))
        if '_over_' in key:
            values.append((key.replace('_over_', '_under_'), 1 - p[key]))
    return values


def build(schedule, states, ledgers, reviews, checks, now, verify):
    result = dict(schema_version=1, version=VERSION, date=schedule.get('date'), updated_at=now.isoformat(),
                  confidence=None, external_odds=False, joint_probabilities=None,
                  price_policy=dict(version=PRICE_VERSION, target_return=TARGET_RETURN, uncertainty_adjustment=None),
                  channels={}, games={}, candidates=[], limitations=LIMITS,
                  b6_source_fingerprint=(checks or {}).get('source_fingerprint'))
    try:
        check_schedule(schedule, now)
        result['calendar_issue'] = None
    except (ValueError, KeyError, TypeError) as e:
        result['calendar_issue'] = str(e)
    for channel in VERSIONS:
        state = states.get('core' if channel == 'core_score' else 'suite')
        info = dict(model_version=VERSIONS[channel], enabled=False, reason='Validación pendiente')
        try:
            review = channel_gate(channel, state, schedule, reviews, checks, now)
            if result['calendar_issue']:
                raise ValueError(result['calendar_issue'])
            info.update(enabled=True, reason=None, review=review)
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            info['reason'] = str(error)
        result['channels'][channel] = info
    for game in schedule.get('games', []):
        gid = str(game['id'])
        result['games'][gid] = dict(identity=identity(game), issues={})
        for channel, gate in result['channels'].items():
            if not gate['enabled']:
                continue
            try:
                if game.get('gameType') != 2 or game.get('neutralSite') is True or game.get('gameScheduleState') == 'PPD' or game.get('gameState') not in ('FUT', 'PRE') or now + timedelta(seconds=90) >= instant(game['startTimeUTC']):
                    raise ValueError('Encuentro fuera de alcance o del corte prepartido')
                core = channel == 'core_score'
                state = states['core' if core else 'suite']
                g = state['games'][gid]
                assert_fixture(g['identity'], identity(game))
                if g.get('scope_eligible') is not True or g.get('review') or g.get('frozen'):
                    raise ValueError('Cobertura o revisión pendiente')
                output = g.get('published_forecast') if core else g.get('published_forecasts', {}).get(channel)
                if not output:
                    raise ValueError('Sin salida B6 habilitada y publicada para este encuentro')
                if core and g.get('publication_verified') is not True:
                    raise ValueError('Publicación del marcador base sin verificar')
                if not core and g.get('forecasts', {}).get(channel, {}).get('publication_verified') is not True:
                    raise ValueError('Publicación ampliada sin verificar')
                ledger = ledgers['core' if core else 'suite']
                wrong_version = (ledger.get('model_version') != VERSIONS[channel]) if core else (
                    ledger.get('suite_version') != 'nhl-model-suite-v1' or ledger.get('score_version') != VERSIONS['score'] or ledger.get('player_version') != VERSIONS['shots'])
                if wrong_version:
                    raise ValueError('Versión del registro original incompatible')
                evidence = publication_evidence(ledger['games'][gid], channel, output, game, verify, now)
                expected_models = {'model', 'constant', 'xg_only'} if core else {'score', 'score_constant', 'score_reduced'} if channel == 'score' else {channel}
                if set(evidence['model_ids']) != expected_models:
                    raise ValueError('Referencias de entrenamiento incompletas')
                for sha in evidence['model_ids'].values():
                    model = ledger['models'][sha]
                    if fingerprint(model) != sha or model.get('version') != VERSIONS[channel] or gid in model['training_game_ids'] or model.get('training_cutoff') != evidence['training_cutoff']:
                        raise ValueError('Modelo, corte o muestra de entrenamiento incompatibles')
                    if channel not in ('core_score', 'score') and model.get('target') != channel:
                        raise ValueError('Variable individual distinta de la revisada')
                generated = []
                if channel in ('core_score', 'score'):
                    if output['prediction'].get('extrapolation'):
                        raise ValueError('Extrapolación: revisión pendiente, sin precio automático')
                    selections = [(key, p, None, None) for key, p in score_selections(output['prediction'])]
                else:
                    selections = []
                    seen = set()
                    context = {p['player_id']: p for p in g['players']}
                    for row in output['players']:
                        pid = row['player_id']; p = row['prediction']; c = context[pid]
                        if pid in seen or row['name'] != c['name'] or row['team_id'] != game[c['side']+'Team']['id'] or p.get('conditional_on_participation') is not True or c['lineup'].get('status') not in ('projected', 'confirmed') or c['sample']['last5']['appearances'] < 3:
                            raise ValueError('Participación, cobertura o identidad individual pendiente')
                        seen.add(pid)
                        if p.get('extrapolation'):
                            continue
                        if set(p['probabilities']) != set(PLAYER_LINES[channel]) or not all(probability(v) for v in p['probabilities'].values()):
                            raise ValueError('Líneas individuales incompatibles')
                        for line, value in p['probabilities'].items():
                            selections.extend([(f'over_{line}', value, pid, row['name']), (f'under_{line}', 1 - value, pid, row['name'])])
                for market, p, pid, name in selections:
                    generated.append(dict(id=f'{gid}:{channel}:{pid or "team"}:{market}', game_id=gid, channel=channel,
                        model_version=VERSIONS[channel], market=market, player_id=pid, player_name=name,
                        probability=p, **price(p), scope=SCORE_SCOPE if pid is None else PLAYER_SCOPE,
                        confidence=None, priority=None, decision='Comparar manualmente', evidence=evidence))
                result['candidates'].extend(generated)
            except (ValueError, KeyError, TypeError, AttributeError) as error:
                result['games'][gid]['issues'][channel] = str(error)
    result['counts'] = dict(candidates=len(result['candidates']),
        candidate_games=len({c['game_id'] for c in result['candidates']}), enabled_channels=sum(c['enabled'] for c in result['channels'].values()))
    result['status'] = 'Candidatas para comparación manual' if result['candidates'] else 'Validación pendiente'
    return result
