#!/usr/bin/env bash
# Only run on a disposable Actions checkout. Never force-push.
set -euo pipefail
: "${GITHUB_SHA:?Missing source revision}"
: "${GITHUB_REF:?Missing source branch}"
[[ "$GITHUB_REF" == refs/heads/main ]] || { echo "Este proceso solo escribe en main"; exit 1; }
draft="$(realpath -- "${1:?Falta la captura validada}")"
root="$(git rev-parse --show-toplevel)"
cd "$root"
target='data/futbol/history.json'
[[ "$draft" != "$root/"* ]] || { echo "La captura debe estar fuera del repositorio"; exit 1; }
( cd "$(dirname "$draft")"; sha256sum --check --strict history.sha256 )
python scripts/verify_futbol_history_snapshot.py "$draft" --previous "$target"
original="$(git rev-parse "$GITHUB_SHA:$target")"
git config user.name 'github-actions[bot]'
git config user.email '41898282+github-actions[bot]@users.noreply.github.com'
for attempt in 1 2 3; do
  git fetch --no-tags origin refs/heads/main:refs/remotes/origin/main
  current="$(git rev-parse refs/remotes/origin/main)"
  # A simultaneous update in another sport can be retried on the new tip.
  # If football itself was updated, never overwrite that newer version.
  if [[ "$(git rev-parse "$current:$target")" != "$original" ]]; then
    echo "Hay una captura de fútbol más nueva; no se reemplaza."
    exit 0
  fi
  git checkout --detach "$current"
  cp -- "$draft" "$target"
  git add -- "$target"
  if git diff --cached --quiet; then exit 0; fi
  [[ "$(git diff --cached --name-only)" == "$target" ]] || exit 1
  git commit -m "Actualizar histórico de fútbol"
  if git push origin HEAD:refs/heads/main; then exit 0; fi
  if [[ "$attempt" != 3 ]]; then sleep "$attempt"; fi
done
exit 1
