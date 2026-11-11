"""Verificar historial MoneyPuck sin modificar datos de la página."""
import csv
import io
import json
import math
import os
import urllib.request
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from moneypuck_download import open_moneypuck

season = os.environ.get("SEASON_START", "2026")
player = os.environ.get("GOALIE_ID", "8475683")
if len(season) != 4 or not season.isdigit() or not player.isdigit():
    raise ValueError("Temporada o identificador inválido")

url = (
    "https://peter-tanner.com/moneypuck/downloads/"
    f"seasonPlayersSummary/goalies/{season}.zip"
)
out = Path("diagnostics/goalie-games.json")
out.parent.mkdir(parents=True, exist_ok=True)
report = {
    "checked_at": datetime.now(timezone.utc).isoformat(),
    "source": url,
    "status": "error",
}

try:
    request = urllib.request.Request(
        url, headers={"User-Agent": "SportsAnalyticsPro/1.0"}
    )
    with open_moneypuck(request, timeout=90) as response:
        report["last_modified"] = response.headers.get("Last-Modified")
        payload = response.read(25_000_001)

    if len(payload) > 25_000_000:
        raise ValueError("El ZIP supera el límite de 25 MB")

    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        report["zip_members"] = archive.namelist()
        info = archive.getinfo(f"{season}.csv")
        if info.file_size > 100_000_000:
            raise ValueError("El CSV supera el límite de 100 MB")

        with archive.open(info) as source:
            reader = csv.DictReader(
                io.TextIOWrapper(source, encoding="utf-8-sig")
            )
            report["columns"] = reader.fieldnames or []
            required = {
                "playerId", "playerTeam", "gameId", "gameDate",
                "opposingTeam", "situation", "icetime",
                "xGoals", "goals", "ongoal",
            }
            missing = required - set(report["columns"])
            if missing:
                raise ValueError(f"Faltan columnas: {sorted(missing)}")

            rows = [
                row for row in reader
                if row["situation"] in {"all", "5on5", "4on5"}
                and row["gameId"].startswith(season)
            ]

    if not rows:
        raise ValueError("No hay registros de la temporada")

    for row in rows:
        for key in ("icetime", "xGoals", "goals", "ongoal"):
            value = float(row[key])
            if not math.isfinite(value) or value < 0:
                raise ValueError(
                    f"Contador inválido: {key}, {row['gameId']}"
                )

    general = [row for row in rows if row["situation"] == "all"]
    appearances = [
        row for row in general if float(row["icetime"]) > 0
    ]
    if not appearances:
        raise ValueError("No hay apariciones con tiempo jugado")

    counts = Counter(row["situation"] for row in rows)
    missing = {"all", "5on5", "4on5"} - set(counts)
    if missing:
        raise ValueError(f"Faltan situaciones: {sorted(missing)}")

    report["situations"] = dict(counts)
    report["distinct_goalies"] = len({
        row["playerId"] for row in appearances
    })
    report["appearance_rows"] = len(appearances)
    report["zero_time_general_rows"] = len(general) - len(appearances)
    report["latest_game_date"] = max(
        row["gameDate"] for row in appearances
    )
    report["sample_last10"] = sorted(
        [row for row in appearances if row["playerId"] == player],
        key=lambda row: (row["gameDate"], row["gameId"]),
        reverse=True,
    )[:10]
    report["status"] = "ok"

    print("Columnas:", ", ".join(report["columns"]), flush=True)
    for key in (
        "situations", "distinct_goalies", "appearance_rows",
        "zero_time_general_rows", "latest_game_date", "last_modified",
    ):
        print(f"{key}: {report[key]}", flush=True)

except Exception as error:
    report["error"] = f"{type(error).__name__}: {error}"
    raise

finally:
    out.write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"Informe guardado: {out}", flush=True)
