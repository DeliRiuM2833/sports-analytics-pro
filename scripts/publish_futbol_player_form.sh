#!/usr/bin/env bash
# Only in a disposable GitHub Actions checkout.
set -euo pipefail
draft="$(realpath -- "${1:?Falta la captura validada}")"
root="$(git rev-parse --show-toplevel)"
cd "$root"
target=data/futbol/player-form.json
[[ "$draft" != "$root/"* ]] || exit 1
( cd "$(dirname "$draft")"; sha256sum --check --strict player-form.sha256 )
python scripts/update_futbol_player_form.py --verify "$draft"
if [[ "${2:-}" == "--dry-run" ]]; then
  echo 'Captura validada sin escribir en GitHub.'
  exit 0
fi
: "${GITHUB_SHA:?Falta la revisión de origen}"
[[ "${GITHUB_REF:-}" == refs/heads/main ]] || exit 1
if [[ "${GITHUB_EVENT_NAME:-}" == push && "${2:-}" == --bootstrap ]]; then
  if git cat-file -e "$GITHUB_SHA:$target" 2>/dev/null; then
    echo 'La captura inicial ya existe.'
    exit 0
  fi
elif [[ ! "${GITHUB_EVENT_NAME:-}" =~ ^(schedule|workflow_dispatch)$ || -n "${2:-}" ]]; then
  exit 1
fi
git config user.name 'github-actions[bot]'
git config user.email '41898282+github-actions[bot]@users.noreply.github.com'
for attempt in 1 2 3; do
  git fetch --no-tags origin refs/heads/main:refs/remotes/origin/main
  current="$(git rev-parse refs/remotes/origin/main)"
  git merge-base --is-ancestor "$GITHUB_SHA" "$current"
  for file in "$target" data/futbol/history.json data/futbol/context.json; do
    if [[ "$(git ls-tree "$current" -- "$file")" != "$(git ls-tree "$GITHUB_SHA" -- "$file")" ]]; then
      echo 'Los datos de entrada cambiaron durante la preparación. Se conserva la captura previa.'
      exit 0
    fi
  done
  git checkout --detach "$current"
  cp -- "$draft" "$target"
  git add -- "$target"
  if git diff --cached --quiet; then exit 0; fi
  [[ "$(git diff --cached --name-only)" == "$target" ]] || exit 1
  git commit -m 'Actualizar jugadores y porteros de fútbol'
  if git push origin HEAD:refs/heads/main; then exit 0; fi
  sleep "$attempt"
done
exit 1
