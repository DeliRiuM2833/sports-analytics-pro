"""Evidencia de pruebas y activación explícita posterior a validación suficiente."""
from datetime import datetime,timezone
import json
import os
from pathlib import Path

from model_goals import fingerprint
from update_lineups import atomic_json

ROOT=Path(__file__).resolve().parents[1]
CHANNELS=('score','shots','goals','assists','points')
FILES=('scripts/model_score_suite.py','scripts/model_player_suite.py','scripts/model_suite_inputs.py',
    'scripts/model_suite_metrics.py','scripts/model_suite_results.py','scripts/update_model_suite.py','scripts/model_suite_checks.py',
    'assets/js/projections.js','assets/js/health.js','assets/js/suite-model-health.js',
    'tests/test_model_suite.py','tests/test_suite_health.mjs','tests/check_model_ui.py','tests/fixtures/model-suite.json',
    '.github/workflows/complete-model-suite.yml','scripts/build_goals_candidate.py',
    'scripts/update_goals_shadow.py','scripts/update_totals_shadow.py','scripts/update_model_label_proofs.py',
    'requirements-model.txt','scripts/audit_model_history.py','scripts/build_model_candidate.py','scripts/model_base.py','scripts/model_goals.py','scripts/model_core_score.py','scripts/update_core_score.py',
    'assets/js/core-score-health.js','assets/css/projections.css','tests/test_core_score.py','tests/test_core_score_health.mjs','tests/fixtures/core-score.json')


def source_fingerprint():
    import hashlib
    return fingerprint({name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in FILES})


def load(name,default=None):
    p=ROOT/'data/nhl'/name
    return json.loads(p.read_text()) if p.exists() else default


def current_checks():
    checks=load('model_suite_checks.json')
    if checks and checks.get('status')=='passed' and checks.get('source_fingerprint')==source_fingerprint():return checks
    return None


def eligibility(e,channel):
    return (e.get('n_observations',0)>=(50 if channel=='score' else 200) and e.get('n_games',0)>=50 and e.get('n_dates',0)>=10 and
        all(e.get(k) is not None for k in ('brier','mae','calibration','interval_coverage')))


def comparative_guard(e):
    # Una aprobación no oculta un deterioro posterior frente a las referencias.
    for metric in ('brier','mae'):
        model=e[metric]['model'];refs=[v for k,v in e[metric].items() if k!='model']
        if not refs or any(value>min(ref[k] for ref in refs) for k,value in model.items()):return False
    return True


def activation(state,reviews,checks):
    enabled=[];reasons={}
    for channel,review in reviews.get('channels',{}).items():
        if channel not in CHANNELS:continue
        version=state['score_version'] if channel=='score' else state['player_version']
        e=state['evaluation'][channel]
        if not checks or review.get('source_fingerprint')!=checks['source_fingerprint'] or review.get('model_version')!=version:
            reasons[channel]='La versión o las pruebas cambiaron; revisar de nuevo';continue
        if state['review_cases'] or state['label_errors'] or not eligibility(e,channel) or not comparative_guard(e):
            reasons[channel]='Validación o comparación con referencias pendiente de revisión';continue
        enabled.append(channel)
    return enabled,reasons


def review_state(state,reviews,checks):
    state['enabled_channels'],state['activation_rejections']=activation(state,reviews,checks)
    enabled=state['enabled_channels'];pending=[c for c in CHANNELS if c not in enabled]
    state['public_predictions_enabled']=bool(enabled)
    ready=[c for c in CHANNELS if eligibility(state['evaluation'][c],c)]
    state['closure']['data']='Mínimo operativo de evaluación alcanzado: '+(', '.join(ready) or 'ninguna salida; acumulando registros')
    state['closure']['validation']='Revisadas y habilitadas: '+(', '.join(enabled) or 'ninguna')+'; pendientes: '+(', '.join(pending) or 'ninguna')
    state['closure']['activation']='Revisión explícita por versión; suspensión si empeora frente a referencias o cambia el código'
    state['validation_status']='Salidas revisadas; seguimiento continuo' if not pending else 'Validación pendiente'
    return state


def main():
    if os.environ.get('GITHUB_ACTIONS')!='true':raise SystemExit('Comprobaciones y revisión solo en Actions')
    report=json.loads((ROOT/'diagnostics/model-ui/report.json').read_text())
    if report.get('status')!='passed' or report.get('page_errors'):raise ValueError('La prueba visual no pasó')
    checks=dict(schema_version=1,status='passed',source_fingerprint=source_fingerprint(),
        checked_at=datetime.now(timezone.utc).isoformat(),run_url='https://github.com/'+os.environ['GITHUB_REPOSITORY']+'/actions/runs/'+os.environ['GITHUB_RUN_ID'],
        scope='unit tests, numerical and temporal controls, responsive UI and Estado/Vigencia; not statistical validation')
    state=load('model_suite_status.json');state['closure']['implementation']='Programación comprobada en Actions para esta versión'
    state['programming_checks']=checks
    reviews=load('model_suite_reviews.json',dict(schema_version=1,channels={}))
    channel=os.environ.get('REVIEW_CHANNEL','none')
    if channel!='none':
        note=os.environ.get('REVIEW_NOTE','').strip()
        if channel not in (*CHANNELS,'core_score') or not note:raise ValueError('Indicar una salida y el fundamento de la revisión')
        if channel=='core_score':
            core_state=load('model_core_score_status.json')
            evaluation=core_state['evaluation'];model_version=core_state['model_version'];kind='score'
            issues=core_state['counts']['review_cases'] or core_state['counts']['publication_errors']
        else:
            evaluation=state['evaluation'][channel];model_version=state['score_version'] if channel=='score' else state['player_version'];kind=channel
            issues=state['review_cases'] or state['label_errors']
        if issues or not eligibility(evaluation,kind) or not comparative_guard(evaluation):
            raise ValueError('No se puede activar: falta muestra, hay revisiones o el modelo no mejora todas las referencias en sus salidas')
        reviews['channels'][channel]=dict(model_version=model_version,
            reviewed_at=checks['checked_at'],source_fingerprint=checks['source_fingerprint'],review_note=note,
            evaluation_sha256=fingerprint(evaluation),reviewed_evaluation=evaluation,run_url=checks['run_url'])
    review_state(state,reviews,checks)
    atomic_json(ROOT/'data/nhl/model_suite_checks.json',checks);atomic_json(ROOT/'data/nhl/model_suite_reviews.json',reviews)
    # Las salidas visibles se materializan en la siguiente actualización; no se reconstruyen predicciones.
    atomic_json(ROOT/'data/nhl/model_suite_status.json',state)
    core_state=load('model_core_score_status.json')
    if core_state:
        core_state['programming_checks']=checks
        atomic_json(ROOT/'data/nhl/model_core_score_status.json',core_state)
    atomic_json(ROOT/'diagnostics/model-suite/programming-checks.json',checks)


if __name__=='__main__':main()
