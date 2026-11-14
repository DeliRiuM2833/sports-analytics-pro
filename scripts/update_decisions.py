"""Publish only derived B7 state; never mutate B6 ledgers or frozen bodies."""
from datetime import datetime, timezone
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path

from audit_model_history import decode_document, git, instant
from decision_center import build
from model_goals import fingerprint
from model_suite_checks import current_checks
from update_lineups import atomic_json

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'diagnostics/decision-center'
FILES = ('scripts/decision_center.py', 'scripts/update_decisions.py', 'scripts/decision_checks.py',
         'assets/js/decisions.js', 'assets/js/decisions-health.js', 'assets/js/decision-journal.js',
         'assets/css/decisions.css', 'assets/js/health.js', 'assets/js/home.js', 'index.html',
         'tests/test_decisions.py', 'tests/test_decisions_health.mjs', 'tests/test_decision_journal.mjs',
         'tests/check_decisions_ui.py', 'tests/decision_test_fixture.py', '.github/workflows/complete-model-suite.yml', '.github/workflows/update-nhl-live.yml',
         'docs/nhl-decision-center.md')


def source_fingerprint():
    return fingerprint({name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in FILES})


def load(name, limit=200_000_000):
    p = ROOT / 'data/nhl' / (name + '.json')
    return decode_document(p.read_bytes(), max_bytes=limit) if p.is_file() else None


@lru_cache(maxsize=8)
def archived(commit, path):
    return decode_document(git('show', commit + ':' + path), max_bytes=500_000_000)


def verify(channel, gid, kind, component):
    proof = component['publication']; commit = proof['commit']
    path = 'data/nhl/model_core_score.json' if channel == 'core_score' else 'data/nhl/model_suite.json'
    entry = archived(commit, path)['games'][gid]
    if channel == 'core_score':
        saved = entry['features' if kind == 'input' else 'forecast']
    else:
        saved = entry['components']['score' if channel == 'score' else 'players'] if kind == 'input' else entry['forecasts'][channel]
    if saved['sha256'] != component['sha256'] or fingerprint(saved['body']) != component['sha256']:
        raise ValueError('La huella no existe en el commit de publicación')
    stamp = git('show', '-s', '--format=%cI', commit).decode().strip()
    if instant(stamp) != instant(proof['committed_at']):
        raise ValueError('Fecha de publicación distinta del commit Git')


def main():
    if os.environ.get('GITHUB_ACTIONS') != 'true':
        raise SystemExit('Publicación y comprobaciones solo desde GitHub Actions')
    now = datetime.now(timezone.utc)
    schedule = load('schedule')
    states = dict(core=load('model_core_score_status'), suite=load('model_suite_status'))
    reviews = load('model_suite_reviews') or {}
    checks = current_checks()
    # Do not read experimental forecasts unless B6 explicitly enabled their output.
    ledgers = {}
    if states['core'] and states['core'].get('public_predictions_enabled') is True:
        ledgers['core'] = load('model_core_score')
    if states['suite'] and states['suite'].get('enabled_channels'):
        ledgers['suite'] = load('model_suite', 500_000_000)
    state = build(schedule, states, ledgers, reviews, checks, now, verify)
    state['source_fingerprint'] = source_fingerprint()
    state['source_files'] = {}
    for name in ('schedule', 'model_core_score_status', 'model_suite_status', 'model_suite_checks', 'model_suite_reviews'):
        p = ROOT / 'data/nhl' / (name + '.json')
        state['source_files'][name] = dict(sha256=hashlib.sha256(p.read_bytes()).hexdigest(), updated_at=(load(name) or {}).get('updated_at')) if p.is_file() else None
    previous = load('model_decisions_checks')
    state['programming_checks'] = previous if previous and previous.get('status') == 'passed' and previous.get('source_fingerprint') == state['source_fingerprint'] else None
    if state['programming_checks'] is None:
        state['candidates'] = []
        state['counts'].update(candidates=0, candidate_games=0)
        state['status'] = 'Validación pendiente'
    state['implementation'] = 'Programación comprobada en Actions' if state['programming_checks'] else 'Programación pendiente de comprobar en Actions'
    # Publication is a derivative view, refreshed every 15 minutes. Evidence remains in B6.
    atomic_json(ROOT / 'data/nhl/model_decisions.json', state)
    atomic_json(OUT / 'report.json', state)
    text = '# Centro de decisiones NHL\n\n'
    text += f"Estado: {state['status']}. Candidatas: {state['counts']['candidates']}; partidos distintos: {state['counts']['candidate_games']}.\n\n"
    text += 'No activa modelos. Sin cuotas externas, combinadas calculadas ni confianza numérica.\n'
    (OUT / 'summary.md').write_text(text, encoding='utf-8')
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as stream:
            stream.write(text)
    print(json.dumps(state['counts']))


if __name__ == '__main__':
    main()
