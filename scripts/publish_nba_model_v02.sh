#!/usr/bin/env bash
set -euo pipefail
git config user.name 'github-actions[bot]'
git config user.email '41898282+github-actions[bot]@users.noreply.github.com'
if [[ ! -f data/nba/model_v02_status.json ]]; then exit 0; fi
paths=(data/nba/model_v02_status.json)
for d in data/nba/model_v02_registry data/nba/model_v02_results; do
  if [[ -d "$d" ]]; then paths+=("$d"); fi
done
git add -- "${paths[@]}"
if git diff --cached --quiet; then exit 0; fi
git commit -m "Guardar registro prepartido y evaluación NBA v0.2" -- "${paths[@]}"
base=$(git rev-parse HEAD^)
for attempt in 1 2; do
  python scripts/update_nba_model_v02.py --verify-push
  if timeout 35s git push origin HEAD:main; then exit 0; fi
  if ((attempt==2)); then exit 1; fi
  git fetch --no-tags origin refs/heads/main
  remote=$(git rev-parse FETCH_HEAD)
  if [[ "$remote" == "$base" ]] || ! git merge-base --is-ancestor "$base" "$remote"; then exit 1; fi
  if ! git diff --quiet "$base" "$remote" -- data/nba/context.json data/nba/performance.json data/nba/onoff.json data/nba/rotation.json data/nba/model_v02_status.json data/nba/model_v02_registry data/nba/model_v02_results; then
    echo 'Cambió un insumo o el registro del modelo v0.2. Se conserva main; se recalculará en la próxima ejecución.'
    exit 1
  fi
  git rebase --onto "$remote" "$base"
  base="$remote"
done
