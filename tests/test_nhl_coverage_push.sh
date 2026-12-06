#!/usr/bin/env bash
set -euo pipefail
helper="$(cd "$(dirname "$0")/../scripts" && pwd)/push_nhl_coverage_commit.sh"
temp=$(mktemp -d)
trap 'rm -rf "$temp"' EXIT
export GIT_AUTHOR_NAME=Test GIT_COMMITTER_NAME=Test GIT_AUTHOR_EMAIL=test@example.test GIT_COMMITTER_EMAIL=test@example.test
git init -q --bare --initial-branch=main "$temp/origin"
git clone -q "$temp/origin" "$temp/a"
cd "$temp/a"
mkdir -p data/nhl
echo calendar >data/nhl/schedule.json
echo old >data/nhl/goalies.json
git add .
git commit -qm seed
git push -q origin main
git clone -q "$temp/origin" "$temp/b"
echo wanted >data/nhl/goalies.json
git commit -qam candidate
echo new >"$temp/b/outside"
git -C "$temp/b" add outside
git -C "$temp/b" commit -qm unrelated
git -C "$temp/b" push -q origin main
bash "$helper" data/nhl/goalies.json
test "$(git --git-dir="$temp/origin" show main:data/nhl/goalies.json)" = wanted
test "$(git --git-dir="$temp/origin" show main:outside)" = new
git -C "$temp/b" pull -q --ff-only
echo candidate_again >data/nhl/goalies.json
git commit -qam second
echo remote_wins >"$temp/b/data/nhl/goalies.json"
git -C "$temp/b" commit -qam third
git -C "$temp/b" push -q origin main
if bash "$helper" data/nhl/goalies.json; then exit 1; fi
test "$(git --git-dir="$temp/origin" show main:data/nhl/goalies.json)" = remote_wins
git reset -q --hard origin/main
echo candidate_final >data/nhl/goalies.json
git commit -qam fourth
echo revised >"$temp/b/data/nhl/schedule.json"
git -C "$temp/b" commit -qam schedule
git -C "$temp/b" push -q origin main
if bash "$helper" data/nhl/goalies.json; then exit 1; fi
test "$(git --git-dir="$temp/origin" show main:data/nhl/goalies.json)" = remote_wins
echo 'Reintentar solo cambios ajenos, conservar estado remoto y respetar calendario: OK'
