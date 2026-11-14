"""Índice contrastado de publicación de resultados; no cambia etiquetas anteriores."""
import os
from datetime import datetime,timezone
from pathlib import Path

from audit_model_history import decode_document
from build_goals_candidate import registry_label_publications
from update_lineups import atomic_json

ROOT=Path(__file__).resolve().parents[1]


def main():
    if os.environ.get('GITHUB_ACTIONS')!='true':raise SystemExit('Actualizar únicamente desde GitHub Actions')
    registry=decode_document((ROOT/'data/nhl/model_registry.json').read_bytes())
    proof=registry_label_publications(registry)
    atomic_json(ROOT/'data/nhl/model_label_proofs.json',dict(schema_version=1,updated_at=datetime.now(timezone.utc).isoformat(),results=proof,
        note='Primera publicación exacta comprobada en Git; el índice no sustituye el contraste del documento original.'))


if __name__=='__main__':main()
