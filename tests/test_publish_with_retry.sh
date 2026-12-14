#!/usr/bin/env bash
# Prueba local de scripts/publish_with_retry.sh simulando el choque real:
# main avanza entre el commit propio y el push.
set -euo pipefail

script="$(cd "$(dirname "$0")/.." && pwd)/scripts/publish_with_retry.sh"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

git init -q --bare "$work/remote.git"
git clone -q "$work/remote.git" "$work/a" 2>/dev/null
git clone -q "$work/remote.git" "$work/b" 2>/dev/null
for repo in a b; do
  git -C "$work/$repo" config user.name test
  git -C "$work/$repo" config user.email test@example.invalid
  git -C "$work/$repo" checkout -q -B main
done

echo base > "$work/a/datos.json"
git -C "$work/a" add datos.json
git -C "$work/a" commit -qm base
git -C "$work/a" push -q origin HEAD:main
git -C "$work/b" pull -q origin main

# Caso 1: otro bot publica otro archivo; nuestro push choca y debe reintentar
# conservando ambos cambios.
echo ajeno > "$work/b/otro.json"
git -C "$work/b" add otro.json
git -C "$work/b" commit -qm ajeno
git -C "$work/b" push -q origin HEAD:main

echo propio > "$work/a/datos.json"
git -C "$work/a" add datos.json
git -C "$work/a" commit -qm propio
(cd "$work/a" && bash "$script")

git -C "$work/b" pull -q origin main
[[ "$(cat "$work/b/datos.json")" == propio ]]
[[ "$(cat "$work/b/otro.json")" == ajeno ]]
echo "caso 1 ok: reintenta y conserva cambios ajenos y propios"

# Caso 2: otro bot publica otra versión del MISMO archivo; debe fallar en voz
# alta sin pisar la versión remota.
echo remoto > "$work/b/datos.json"
git -C "$work/b" add datos.json
git -C "$work/b" commit -qm remoto
git -C "$work/b" push -q origin HEAD:main

echo local > "$work/a/datos.json"
git -C "$work/a" add datos.json
git -C "$work/a" commit -qm local
if (cd "$work/a" && bash "$script"); then
  echo "caso 2 FALLÓ: debió rechazar el choque en el mismo archivo" >&2
  exit 1
fi
git -C "$work/b" pull -q origin main
[[ "$(cat "$work/b/datos.json")" == remoto ]]
echo "caso 2 ok: choque en el mismo archivo falla sin pisar lo remoto"

echo "test_publish_with_retry: OK"
