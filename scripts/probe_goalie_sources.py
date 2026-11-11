"""Diagnóstico de MoneyPuck; no actualiza los datos de la página."""
import csv
import io
import json
import os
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
    f"careers/gameByGame/regular/goalies/{player}.csv"
)
report = {
    "checked_at": datetime.now(timezone.utc).isoformat(),
    "source": url,
    "season_start": season,
    "sample_player_id": player,
    "status": "error",
}
out = Path("diagnostics/goalie-sources.json")
out.parent.mkdir(parents=True, exist_ok=True)

try:
    with open_moneypuck(url, timeout=90) as response:
        report["last_modified"] = response.headers.get("Last-Modified")
        reader = csv.DictReader(
            io.TextIOWrapper(response, encoding="utf-8-sig")
        )
        report["columns"] = reader.fieldnames or []
        missing = {
            "gameId", "gameDate", "situation"
        } - set(report["columns"])
        if missing:
            raise ValueError(
                f"Faltan columnas de identificación: {sorted(missing)}"
            )
        rows = [
            r for r in reader
            if r["gameId"].startswith(season)
        ]

    report["rows"] = len(rows)
    report["situations"] = dict(
        Counter(r["situation"] for r in rows)
    )
    report["distinct_games"] = len(
        {r["gameId"] for r in rows}
    )
    report["sample_by_situation"] = {}
    for row in sorted(
        rows,
        key=lambda r: (r["gameDate"], r["gameId"]),
        reverse=True,
    ):
        report["sample_by_situation"].setdefault(
            row["situation"], row
        )

    if not rows:
        raise ValueError(
            "No hay registros para la temporada indicada"
        )

    report["status"] = "ok"
    print(
        "Columnas disponibles:",
        ", ".join(report["columns"]),
        flush=True,
    )
    print(
        "Partidos distintos del archivo:",
        report["distinct_games"],
        flush=True,
    )
    print("Situaciones:", report["situations"], flush=True)

except Exception as error:
    report["error"] = f"{type(error).__name__}: {error}"
    raise

finally:
    out.write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"Informe guardado: {out}", flush=True)
