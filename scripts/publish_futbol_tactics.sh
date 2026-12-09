#!/usr/bin/env bash
# Run only in a disposable GitHub Actions checkout.
set -euo pipefail
draft="$(realpath -- "${1:?Falta la captura validada}")"
root="$(git rev-parse --show-toplevel)"
cd "$root"
target='data/futbol/tactics.json'
[[ "$draft" != "$root/"* ]] || exit 1
( cd "$(dirname "$draft")"; sha256sum --check --strict tactics.sha256 )
python scripts/verify_futbol_tactics_snapshot.py "$draft" --previous "$target" --daily
if [[ "${2:-}" == "--dry-run" ]]; then
  echo "Verificación del publicador sin escribir en GitHub."
  exit 0
fi
: "${GITHUB_SHA:?Falta la revisión de origen}"
[[ "${GITHUB_REF:-}" == refs/heads/main && "${GITHUB_EVENT_NAME:-}" =~ ^(schedule|workflow_dispatch)$ ]] || exit 1
git config user.name 'github-actions[bot]'
git config user.email '41898282+github-actions[bot]@users.noreply.github.com'
for attempt in 1 2 3; do
  git fetch --no-tags origin refs/heads/main:refs/remotes/origin/main
  current="$(git rev-parse refs/remotes/origin/main)"
  git merge-base --is-ancestor "$GITHUB_SHA" "$current"
  for file in "$target" data/futbol/context.json data/futbol/history.json; do
    if [[ "$(git ls-tree "$current" -- "$file")" != "$(git ls-tree "$GITHUB_SHA" -- "$file")" ]]; then
      echo "Una captura de fútbol cambió durante la preparación; no se reemplaza."
      exit 0
    fi
  done
  git checkout --detach "$current"
  cp -- "$draft" "$target"
  git add -- "$target"
  if git diff --cached --quiet; then exit 0; fi
  [[ "$(git diff --cached --name-only)" == "$target" ]] || exit 1
  git commit -m "Actualizar cruce táctico de fútbol"
  if git push origin HEAD:refs/heads/main; then exit 0; fi
  if [[ "$attempt" != 3 ]]; then sleep "$attempt"; fi
done
exit 1
