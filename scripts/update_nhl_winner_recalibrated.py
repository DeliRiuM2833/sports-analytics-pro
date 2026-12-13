"""Captura y evalúa la v0.2 recalibrada del ganador NHL, sin tocar la v0.1.

Lee el registro prospectivo v0.1 (``data/nhl/model_shadow.json``) tal como
está en el checkout de main, avanza el registro separado
``data/nhl/model_winner_recalibrated.json`` y escribe su estado en
``data/nhl/model_winner_recalibrated_status.json``. La prueba de
publicación es el último commit de main que tocó el registro v0.2, igual
que en el seguimiento v0.1: sin commit anterior al inicio, el pronóstico
no cuenta en la evaluación.

Uso local seguro: ``python scripts/update_nhl_winner_recalibrated.py
--preview`` calcula y muestra el estado sin escribir nada. La escritura
real solo ocurre en GitHub Actions.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
from datetime import datetime, timezone

sys.path.insert(0, str(Path(__file__).resolve().parent))
from nhl_winner_recalibrated import VERSION, advance, empty_ledger, make_status

ROOT = Path(__file__).resolve().parents[1]
BASE_PATH = ROOT / 'data/nhl/model_shadow.json'
LEDGER_PATH = ROOT / 'data/nhl/model_winner_recalibrated.json'
STATUS_PATH = ROOT / 'data/nhl/model_winner_recalibrated_status.json'
LEDGER_REL = 'data/nhl/model_winner_recalibrated.json'


def atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n',
                   encoding='utf-8')
    tmp.replace(path)


def read_json(path):
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding='utf-8'))


def last_publication():
    """Último commit de HEAD que tocó el registro v0.2, o None si no existe."""
    result = subprocess.run(
        ['git', 'log', '-1', '--format=%H%x09%cI', 'HEAD', '--', LEDGER_REL],
        cwd=ROOT, capture_output=True, text=True)
    stamp = result.stdout.strip()
    if result.returncode != 0 or not stamp:
        return None
    sha, committed_at = stamp.split('\t')
    return dict(commit=sha, committed_at=committed_at)


def build(now):
    base = read_json(BASE_PATH)
    if base is None:
        base = dict(schema_version=1, games={}, models={})
    previous = read_json(LEDGER_PATH) or empty_ledger()
    ledger = advance(previous, base, now, last_publication())
    return ledger, make_status(ledger, now)


def main(argv):
    now = datetime.now(timezone.utc)
    if '--preview' in argv:
        _, status = build(now)
        print(json.dumps(status, ensure_ascii=False, indent=2))
        return 0
    if os.environ.get('GITHUB_ACTIONS') != 'true':
        raise SystemExit('Ejecutar la captura recalibrada desde GitHub Actions; '
                         'en local usa --preview (no escribe nada).')
    ledger, status = build(now)
    atomic_json(LEDGER_PATH, ledger)
    atomic_json(STATUS_PATH, status)
    print(json.dumps({'version': VERSION, **status['counts'],
                      'latest_delta': (status['latest_calibration'] or {}).get('delta_logit')},
                     ensure_ascii=False), flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
