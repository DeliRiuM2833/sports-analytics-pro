"""Diagnóstico de MoneyPuck; no actualiza los datos de la página."""
import csv
import io
import json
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
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": (
                "SportsAnalyticsPro/0.1 "
                "(private non-commercial research)"
            )
        },
    )
    with open_moneypuck(request, timeout=90) as response:
        report["last_modified"] = response.headers.get("Last-Modified")
        payload = response.read()

    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        files = sorted(
            name for name in archive.namelist()
            if name.lower().endswith(".csv")
            and not name.startswith("__MACOSX/")
        )
        report["csv_file_count"] = len(files)
        report["csv_files"] = files
        print("Archivos CSV en el ZIP:", len(files), flush=True)
        print("Primeros archivos:", files[:10], flush=True)

        if not files:
            raise ValueError("El ZIP no contiene archivos CSV")

        matches = [
            name for name in files
            if Path(name).stem == player
        ]
        selected = matches[0] if matches else files[0]
        report["selected_csv"] = selected
        print("CSV examinado:", selected, flush=True)

        with archive.open(selected) as source:
            reader = csv.DictReader(
                io.TextIOWrapper(source, encoding="utf-8-sig")
            )
            report["columns"] = reader.fieldnames or []
            missing = {
                "gameId", "gameDate", "situation"
            } - set(report["columns"])
            if missing:
                raise ValueError(
                    f"Faltan columnas: {sorted(missing)}"
                )
            rows = [
                row for row in reader
                if row["gameId"].startswith(season)
                and row.get("playerId", player) == player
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
