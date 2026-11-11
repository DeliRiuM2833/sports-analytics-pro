"""Comprobar el resumen de porteros sin actualizar la página."""
import csv
import io
import json
import os
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from moneypuck_download import open_moneypuck

season = os.environ.get("SEASON_START", "2026")
player = os.environ.get("GOALIE_ID", "8475683")
if len(season) != 4 or not season.isdigit() or not player.isdigit():
    raise ValueError("Temporada o identificador inválido")

url = (
    "https://moneypuck.com/moneypuck/playerData/"
    f"seasonSummary/{season}/regular/goalies.csv"
)
report = {
    "checked_at": datetime.now(timezone.utc).isoformat(),
    "source": url,
    "dataset": "season_summary",
    "season_start": season,
    "status": "error",
}
out = Path("diagnostics/goalie-sources.json")
out.parent.mkdir(parents=True, exist_ok=True)

try:
    request = urllib.request.Request(
        url, headers={"User-Agent": "SportsAnalyticsPro/1.0"}
    )
    with open_moneypuck(request, timeout=90) as response:
        report["last_modified"] = response.headers.get("Last-Modified")
        reader = csv.DictReader(
            io.TextIOWrapper(response, encoding="utf-8-sig")
        )
        report["columns"] = reader.fieldnames or []
        required = {
            "playerId", "name", "team", "situation",
            "xGoals", "goals", "ongoal", "icetime", "games_played",
        }
        missing = required - set(report["columns"])
        if missing:
            raise ValueError(f"Faltan columnas: {sorted(missing)}")
        rows = list(reader)

    if not rows:
        raise ValueError("El CSV no contiene registros")

    counts = Counter(row["situation"] for row in rows)
    missing = {"all", "5on5", "4on5"} - set(counts)
    if missing:
        raise ValueError(f"Faltan situaciones: {sorted(missing)}")

    report["rows"] = len(rows)
    report["situations"] = dict(counts)
    report["distinct_goalies"] = len({
        row["playerId"] for row in rows
    })
    report["sample_rows"] = [
        row for row in rows if row["playerId"] == player
    ]
    report["status"] = "ok"

    print("Columnas:", ", ".join(report["columns"]), flush=True)
    print("Registros:", len(rows), flush=True)
    print("Porteros distintos:", report["distinct_goalies"], flush=True)
    print("Situaciones:", dict(counts), flush=True)
    print("Last-Modified:", report["last_modified"], flush=True)

except Exception as error:
    report["error"] = f"{type(error).__name__}: {error}"
    raise

finally:
    out.write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"Informe guardado: {out}", flush=True)
