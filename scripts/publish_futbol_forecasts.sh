#!/usr/bin/env bash
# The only writable output is the reviewed forecast ledger, in a disposable checkout.
set -euo pipefail
draft="$(realpath -- "${1:?Falta el registro validado}")"
root="$(git rev-parse --show-toplevel)"
cd "$root"
target=data/futbol/forecasts.json
[[ "$draft" != "$root/"* ]] || exit 1
( cd "$(dirname "$draft")"; sha256sum --check --strict forecasts.sha256 )
python scripts/update_futbol_forecasts.py --verify "$draft"
verify_append() {
  python - "$draft" "$target" <<'PY'
import json,sys
from datetime import datetime,timedelta,timezone
from pathlib import Path
fresh=json.loads(Path(sys.argv[1]).read_text())
path=Path(sys.argv[2]); past=json.loads(path.read_text()) if path.is_file() else {}
for name in ("forecasts","results"):
    if any(fresh[name].get(k)!=v for k,v in past.get(name,{}).items()):
        raise SystemExit("Se intentó alterar un registro previo.")
limit=datetime.now(timezone.utc)+timedelta(minutes=5)
for k in fresh["forecasts"].keys()-past.get("forecasts",{}).keys():
    if datetime.fromisoformat(fresh["forecasts"][k]["start"])<=limit:
        raise SystemExit("Demasiado cerca del inicio. No se publica esta captura.")
PY
}
verify_append
if [[ "${2:-}" == "--dry-run" ]]; then
  echo 'Publicador probado sin cambiar el repositorio.'
  exit 0
fi
: "${GITHUB_SHA:?Falta revisión}"
[[ "${GITHUB_REF:-}" == refs/heads/main && "${GITHUB_EVENT_NAME:-}" =~ ^(push|schedule|workflow_dispatch)$ ]] || exit 1
if [[ "$GITHUB_EVENT_NAME" == push ]]; then
  [[ "$(git show -s --format=%s "$GITHUB_SHA")" == 'Activar Pronósticos de fútbol' ]] || exit 1
fi
git config user.name 'github-actions[bot]'
git config user.email '41898282+github-actions[bot]@users.noreply.github.com'
for attempt in 1 2 3; do
  git fetch --no-tags origin refs/heads/main:refs/remotes/origin/main
  current="$(git rev-parse refs/remotes/origin/main)"
  git merge-base --is-ancestor "$GITHUB_SHA" "$current"
  for file in "$target" data/futbol/history.json data/futbol/context.json; do
    if [[ "$(git ls-tree "$current" -- "$file")" != "$(git ls-tree "$GITHUB_SHA" -- "$file")" ]]; then
      echo 'Cambió una entrada; se conserva el registro anterior.'
      exit 0
    fi
  done
  git checkout --detach "$current"
  verify_append
  if [[ -f "$target" ]] && python - "$draft" "$target" <<'PY'
import json,sys
from pathlib import Path
a,b=(json.loads(Path(p).read_text()) for p in sys.argv[1:])
raise SystemExit(0 if all(a[k]==b[k] for k in ("forecasts","results")) else 1)
PY
  then
    echo 'No hay pronósticos ni resultados nuevos.'
    exit 0
  fi
  cp -- "$draft" "$target"
  git add -- "$target"
  [[ "$(git diff --cached --name-only)" == "$target" ]] || exit 1
  git commit -m 'Guardar pronósticos y resultados de fútbol'
  if git push origin HEAD:refs/heads/main; then exit 0; fi
  sleep "$attempt"
done
exit 1
