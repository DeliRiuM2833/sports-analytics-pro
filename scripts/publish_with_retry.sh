#!/usr/bin/env bash
# Publica el commit actual (HEAD) en main reintentando si otro bot subió
# cambios mientras este flujo corría (push rechazado con «fetch first»).
#
# Uso: bash scripts/publish_with_retry.sh [base]
#   base: commit del que cuelga el trabajo a publicar (por defecto HEAD^).
#
# En cada reintento se rebasa el commit propio sobre el main nuevo, así los
# cambios ajenos se conservan y el propio no se pierde. Si el rebase choca
# porque main ya trae otra versión de los mismos archivos, se aborta y se
# falla en voz alta: la siguiente corrida recalcula sobre datos frescos en
# vez de pisar en silencio lo que otro bot publicó.
set -euo pipefail

base="$(git rev-parse "${1:-HEAD^}")"

for attempt in 1 2 3; do
  if timeout 60s git push origin HEAD:main; then
    exit 0
  fi
  if (( attempt == 3 )); then
    break
  fi
  git fetch --no-tags origin refs/heads/main
  remote_head="$(git rev-parse FETCH_HEAD)"
  if [[ "$remote_head" == "$base" ]]; then
    echo "::error::Git rechazó el envío aunque main no avanzó. Revisa el mensaje de git push."
    exit 1
  fi
  if ! git merge-base --is-ancestor "$base" "$remote_head"; then
    echo "::error::La base del cálculo no está en el historial de main."
    exit 1
  fi
  # Si main ya contiene exactamente nuestro contenido, no hay nada que subir.
  mapfile -t changed_paths < <(git diff --name-only "$base" HEAD)
  if (( ${#changed_paths[@]} > 0 )) && git diff --quiet HEAD "$remote_head" -- "${changed_paths[@]}"; then
    echo "main ya contiene los datos calculados."
    exit 0
  fi
  echo "main avanzó durante la corrida; rebasando el commit propio (intento $attempt)."
  if ! git rebase --onto "$remote_head" "$base"; then
    git rebase --abort || true
    echo "::error::main ya trae otra versión de los mismos archivos. Se conserva la versión remota; la próxima corrida recalcula."
    exit 1
  fi
  base="$remote_head"
done

echo "::error::No se pudo publicar tras tres intentos."
exit 1
