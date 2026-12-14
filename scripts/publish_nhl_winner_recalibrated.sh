#!/usr/bin/env bash
# Publica solo el registro y el estado de la v0.2 recalibrada del ganador NHL.
# El commit resultante es la prueba de publicación de los pronósticos nuevos:
# la siguiente ejecución lo verifica contra la hora de inicio de cada partido.
set -euo pipefail
git config user.name 'github-actions[bot]'
git config user.email '41898282+github-actions[bot]@users.noreply.github.com'
paths=(data/nhl/model_winner_recalibrated.json data/nhl/model_winner_recalibrated_status.json)
for path in "${paths[@]}"; do
  if [[ ! -f "$path" ]]; then
    echo "Falta $path; no se publica nada."
    exit 1
  fi
done
git add -- "${paths[@]}"
if git diff --cached --quiet; then
  echo 'Sin cambios en el registro recalibrado.'
  exit 0
fi
git commit -m 'Guardar registro prepartido y evaluación NHL ganador v0.2 recalibrado' -- "${paths[@]}"
bash scripts/publish_with_retry.sh
