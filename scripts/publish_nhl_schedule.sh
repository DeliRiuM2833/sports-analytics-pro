#!/usr/bin/env bash
# Publish only the calendar snapshot; never supersede a concurrent calendar update.
set -euo pipefail
calendar=data/nhl/schedule.json
if [[ "$(git diff-tree --no-commit-id --name-only -r HEAD)" != "$calendar" ]]; then
  echo "::error::El commit debe contener solo el calendario NHL."
  exit 1
fi
publication_base="$(git rev-parse HEAD^)"
for attempt in 1 2 3; do
  if timeout 35s git push origin HEAD:main; then exit 0; fi
  git fetch --no-tags origin refs/heads/main
  remote_head="$(git rev-parse FETCH_HEAD)"
  if git diff --quiet HEAD "$remote_head" -- "$calendar"; then
    echo "main ya tiene el calendario calculado."
    exit 0
  fi
  if [[ "$remote_head" == "$publication_base" ]] ||
     ! git merge-base --is-ancestor "$publication_base" "$remote_head"; then
    echo "::error::No se puede publicar el calendario sin confirmar la base remota."
    exit 1
  fi
  if ! git diff --quiet "$publication_base" "$remote_head" -- "$calendar"; then
    echo "::warning::main ya recibió otro calendario. Se conserva la versión remota."
    exit 0
  fi
  if (( attempt < 3 )); then
    git rebase --onto "$remote_head" "$publication_base"
    publication_base="$remote_head"
  fi
done
echo "::error::No se pudo publicar el calendario tras tres intentos."
exit 1
