#!/usr/bin/env bash
# Only run on a disposable Actions checkout. Never force-push.
set -euo pipefail
: "${GITHUB_SHA:?Missing source revision}"
: "${GITHUB_REF:?Missing source branch}"
[[ "$GITHUB_REF" == refs/heads/main ]] || { echo "Este proceso solo escribe en main"; exit 1; }
draft="$(realpath -- "${1:?Falta el directorio de la captura validada}")"
root="$(git rev-parse --show-toplevel)"
cd "$root"
targets=('data/tenis/matchup-atp.json' 'data/tenis/matchup-wta.json')
[[ "$draft" != "$root/"* ]] || { echo "La captura debe estar fuera del repositorio"; exit 1; }
[[ -d "$draft" ]] || { echo "La captura debe ser un directorio"; exit 1; }
python scripts/update_tenis_matchup.py --verify "$draft"
originals=()
for target in "${targets[@]}"; do
  originals+=("$(git rev-parse "$GITHUB_SHA:$target" 2>/dev/null || echo nuevo)")
done
git config user.name 'github-actions[bot]'
git config user.email '41898282+github-actions[bot]@users.noreply.github.com'
for attempt in 1 2 3; do
  git fetch --no-tags origin refs/heads/main:refs/remotes/origin/main
  current="$(git rev-parse refs/remotes/origin/main)"
  # A simultaneous update in another sport can be retried on the new tip.
  # If tennis itself was updated, never overwrite that newer version.
  for i in "${!targets[@]}"; do
    if [[ "$(git rev-parse "$current:${targets[$i]}" 2>/dev/null || echo nuevo)" != "${originals[$i]}" ]]; then
      echo "Hay una captura de cara a cara de tenis más nueva; no se reemplaza."
      exit 0
    fi
  done
  git checkout --detach "$current"
  mkdir -p data/tenis
  cp -- "$draft/matchup-atp.json" data/tenis/matchup-atp.json
  cp -- "$draft/matchup-wta.json" data/tenis/matchup-wta.json
  git add -- "${targets[@]}"
  if git diff --cached --quiet; then exit 0; fi
  [[ "$(git diff --cached --name-only | sort | tr '\n' ' ')" == "data/tenis/matchup-atp.json data/tenis/matchup-wta.json " ]] || exit 1
  git commit -m "Actualizar cara a cara de tenis"
  if git push origin HEAD:refs/heads/main; then exit 0; fi
  if [[ "$attempt" != 3 ]]; then sleep "$attempt"; fi
done
exit 1
