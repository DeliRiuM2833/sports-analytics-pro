#!/usr/bin/env bash
# Local-only integration test; use temp repositories, no credentials or network.
set -euo pipefail
export LC_ALL=C GIT_AUTHOR_NAME=Local GIT_AUTHOR_EMAIL=local@example.invalid
export GIT_COMMITTER_NAME="$GIT_AUTHOR_NAME" GIT_COMMITTER_EMAIL="$GIT_AUTHOR_EMAIL"
script="$(cd "$(dirname "$0")/../scripts" && pwd)/publish_nba_lineups.sh"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
create_repo() {
  git init -q --bare --initial-branch=main "$tmp/$1.git"
  git clone -q "$tmp/$1.git" "$tmp/$1-src"
  cd "$tmp/$1-src"
  mkdir -p data/nba
  echo initial > data/nba/lineups.json
  git add data/nba/lineups.json
  git commit -qm initial
  git push -q origin HEAD:main
  git clone -q "$tmp/$1.git" "$tmp/$1-concurrent"
}
simulate() {
  local mode="$1"
  create_repo "$mode"
  echo local > data/nba/lineups.json
  git commit -qam local
  (
    cd "$tmp/$mode-concurrent"
    if [[ "$mode" == conflict ]]; then
      echo remote > data/nba/lineups.json
    elif [[ "$mode" == already ]]; then
      echo local > data/nba/lineups.json
    else
      echo unrelated > other.txt
      git add other.txt
    fi
    git commit -qam remote
    git push -q origin HEAD:main
  )
  bash "$script"
  git fetch -q origin main
  if [[ "$mode" == conflict ]]; then
    [[ "$(git show origin/main:data/nba/lineups.json)" == remote ]]
  else
    [[ "$(git show origin/main:data/nba/lineups.json)" == local ]]
  fi
  if [[ "$mode" == race ]]; then
    [[ "$(git show origin/main:other.txt)" == unrelated ]]
  fi
}
simulate race
simulate conflict
simulate already
create_repo extraneous
echo forbidden > other.txt
git add other.txt
git commit -qm extraneous
if bash "$script"; then exit 1; fi
git fetch -q origin main
if git cat-file -e origin/main:other.txt 2>/dev/null; then exit 1; fi
echo "Publicación segura de quintetos NBA: 4 casos verificados."
