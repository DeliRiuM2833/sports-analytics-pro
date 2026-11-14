"""Programming evidence only, generated after the Actions tests actually passed."""
from datetime import datetime, timezone
import json
import os

from update_decisions import ROOT, source_fingerprint
from update_lineups import atomic_json


def main():
    if os.environ.get('GITHUB_ACTIONS') != 'true':
        raise SystemExit('Comprobantes solo en Actions')
    report = json.loads((ROOT / 'diagnostics/decision-ui/report.json').read_text())
    if report.get('status') != 'passed' or report.get('page_errors'):
        raise ValueError('Las pruebas de interfaz del Centro de decisiones no pasaron')
    proof = dict(schema_version=1, status='passed', source_fingerprint=source_fingerprint(),
                 checked_at=datetime.now(timezone.utc).isoformat(),
                 run_url='https://github.com/' + os.environ['GITHUB_REPOSITORY'] + '/actions/runs/' + os.environ['GITHUB_RUN_ID'],
                 scope='Contratos, bloqueos, cálculo de precios, registro manual e interfaz móvil; no validación estadística')
    atomic_json(ROOT / 'data/nhl/model_decisions_checks.json', proof)


if __name__ == '__main__':
    main()
