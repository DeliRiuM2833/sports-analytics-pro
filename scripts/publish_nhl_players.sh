#!/usr/bin/env bash
# Publish only the player-performance snapshot; never supersede a concurrent update.
set -euo pipefail
players=data/nhl/players.json
if [[ "$(git diff-tree --no-commit-id --name-only -r HEAD)" != "$players" ]]; then
  echo "::error::El commit debe contener solo el rendimiento individual NHL."
  exit 1
fi
publication_base="$(git rev-parse HEAD^)"
for attempt in 1 2 3; do
  if timeout 120s git push origin HEAD:main; then exit 0; fi
  git fetch --no-tags origin refs/heads/main
  remote_head="$(git rev-parse FETCH_HEAD)"
  if git diff --quiet HEAD "$remote_head" -- "$players"; then
    echo "main ya tiene el rendimiento individual calculado."
    exit 0
  fi
  if [[ "$remote_head" == "$publication_base" ]] ||
     ! git merge-base --is-ancestor "$publication_base" "$remote_head"; then
    echo "::error::No se puede publicar el rendimiento individual sin confirmar la base remota."
    exit 1
  fi
  if ! git diff --quiet "$publication_base" "$remote_head" -- "$players"; then
    echo "::warning::main ya recibió otro rendimiento individual. Se conserva la versión remota."
    exit 0
  fi
  if (( attempt < 3 )); then
    git rebase --onto "$remote_head" "$publication_base"
    publication_base="$remote_head"
  fi
done
echo "::error::No se pudo publicar el rendimiento individual tras tres intentos."
exit 1
