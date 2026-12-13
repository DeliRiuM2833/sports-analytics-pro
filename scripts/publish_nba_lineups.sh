#!/usr/bin/env bash
# Publish only the NBA lineups snapshot; never supersede a concurrent update.
# main receives bot commits every few minutes, so a single push often loses
# the race. Retry on top of the new main unless another run already published
# fresher lineups, in which case that version wins.
set -euo pipefail
lineups=data/nba/lineups.json
if [[ "$(git diff-tree --no-commit-id --name-only -r HEAD)" != "$lineups" ]]; then
  echo "::error::El commit debe contener solo los quintetos NBA."
  exit 1
fi
publication_base="$(git rev-parse HEAD^)"
for attempt in 1 2 3; do
  if timeout 35s git push origin HEAD:main; then exit 0; fi
  git fetch --no-tags origin refs/heads/main
  remote_head="$(git rev-parse FETCH_HEAD)"
  if git diff --quiet HEAD "$remote_head" -- "$lineups"; then
    echo "main ya tiene los quintetos calculados."
    exit 0
  fi
  if [[ "$remote_head" == "$publication_base" ]] ||
     ! git merge-base --is-ancestor "$publication_base" "$remote_head"; then
    echo "::error::No se pueden publicar los quintetos sin confirmar la base remota."
    exit 1
  fi
  if ! git diff --quiet "$publication_base" "$remote_head" -- "$lineups"; then
    echo "::warning::main ya recibió quintetos más recientes. Se conserva la versión remota."
    exit 0
  fi
  if (( attempt < 3 )); then
    git rebase --onto "$remote_head" "$publication_base"
    publication_base="$remote_head"
  fi
done
echo "::error::No se pudieron publicar los quintetos tras tres intentos."
exit 1
