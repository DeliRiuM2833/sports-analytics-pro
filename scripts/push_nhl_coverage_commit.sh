#!/usr/bin/env bash
# Retry only if the calendar and affected statistics did not change upstream.
set -euo pipefail
if (($# == 0)); then exit 2; fi
for path in "$@"; do
  case "$path" in
    data/nhl/advanced.json|data/nhl/special_teams.json|data/nhl/goalies.json) ;;
    *) echo "Ruta de cobertura no autorizada: $path." >&2; exit 2 ;;
  esac
done
if ! git diff --quiet || ! git diff --cached --quiet; then
  echo "Hay cambios que no pertenecen a este envío." >&2
  exit 1
fi
base=$(git rev-parse HEAD^)
while IFS= read -r -d '' changed; do
  expected=false
  for path in "$@"; do
    if [[ "$changed" == "$path" ]]; then expected=true; break; fi
  done
  if ! "$expected"; then echo "El commit contiene una ruta ajena: $changed." >&2; exit 1; fi
done < <(git diff --name-only -z "$base" HEAD)
for attempt in 1 2 3; do
  if git push origin HEAD:main; then exit 0; fi
  if ((attempt == 3)); then exit 1; fi
  git fetch --no-tags origin refs/heads/main
  remote=$(git rev-parse FETCH_HEAD)
  if [[ "$base" == "$remote" ]] || ! git merge-base --is-ancestor "$base" "$remote"; then
    exit 1
  fi
  if ! git diff --quiet "$base" "$remote" -- data/nhl/schedule.json; then
    echo "El calendario cambió; se necesita un nuevo cálculo." >&2
    exit 1
  fi
  if git diff --quiet HEAD "$remote" -- "$@"; then exit 0; fi
  if ! git diff --quiet "$base" "$remote" -- "$@"; then
    echo "main ya tiene datos distintos; no se sobrescriben." >&2
    exit 1
  fi
  git rebase --onto "$remote" "$base"
  base="$remote"
done
