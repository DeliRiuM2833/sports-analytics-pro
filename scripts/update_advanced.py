"""Estadísticas 5v5 de MoneyPuck con corte anterior al partido."""

import csv
import io
import json
import math
import os
import tempfile
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from moneypuck_download import open_moneypuck
from zoneinfo import ZoneInfo
from advanced_coverage import verify_coverage
from team_metrics import (
    EXTRA_FIELDS, METRIC_GROUPS,
    calculate_team_metrics, validate_team_counts,
)

from matchup_metrics import (ADVANCED_FIELDS, ADVANCED_METRICS, advanced_metrics, preserve_file)

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (
    "https://moneypuck.com/moneypuck/playerData/"
    "careers/gameByGame/all_teams.csv"
)
FIELDS = (
    "iceTime", "xGoalsFor", "xGoalsAgainst",
    "shotAttemptsFor", "shotAttemptsAgainst",
    "unblockedShotAttemptsFor", "unblockedShotAttemptsAgainst",
)
FIELDS = tuple(dict.fromkeys(FIELDS + EXTRA_FIELDS + ADVANCED_FIELDS))
METRIC_GROUPS = {**METRIC_GROUPS, "matchup": list(ADVANCED_METRICS)}

METRICS = (
    "xgf_per60", "xga_per60", "xgd_per60",
    "xgf_pct", "corsi_pct", "fenwick_pct",
)
PERIODS = {"season": None, "last10": 10, "last5": 5}


def stamp():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def number(value):
    result = float(value)
    if not math.isfinite(result) or result < 0:
        raise ValueError(f"Contador inválido: {value!r}")
    return result


def download(wanted):
    records = {}
    with open_moneypuck(SOURCE, timeout=90) as response:
        modified = response.headers.get("Last-Modified")
        reader = csv.DictReader(
            io.TextIOWrapper(response, encoding="utf-8-sig")
        )
        required = set(FIELDS) | {
            "team", "gameId", "gameDate", "situation"
        }
        missing = required - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"Faltan columnas: {sorted(missing)}")

        for row in reader:
            gid, team = row["gameId"], row["team"]
            if (
                row["situation"] != "5on5"
                or (gid[:4], team) not in wanted
            ):
                continue
            if len(gid) != 10 or not gid.isdigit():
                raise ValueError(f"Identificador inválido: {gid}")

            key = (team, gid)
            if key in records:
                raise ValueError(f"Fila 5v5 duplicada: {key}")

            date = datetime.strptime(
                row["gameDate"], "%Y%m%d"
            ).date().isoformat()
            values = {
                field: number(row[field]) for field in FIELDS
            }
            if not 0 < values["iceTime"] <= 14400:
                raise ValueError(f"Tiempo 5v5 inválido: {key}")

            for suffix in ("For", "Against"):
                if (
                    values[f"unblockedShotAttempts{suffix}"]
                    > values[f"shotAttempts{suffix}"]
                ):
                    raise ValueError(f"Fenwick supera Corsi: {key}")

            validate_team_counts(values)
            records[key] = {
                "game_id": gid, "date": date, **values
            }

    return records, modified


def aggregate(rows, requested):
    selected = rows[-requested:] if requested else rows
    totals = {
        field: math.fsum(row[field] for row in selected)
        for field in FIELDS
    }
    seconds = totals["iceTime"]

    def ratio(a, b, scale):
        return round(a / b * scale, 6) if b > 0 else None

    xgf = totals["xGoalsFor"]
    xga = totals["xGoalsAgainst"]
    cf = totals["shotAttemptsFor"]
    ca = totals["shotAttemptsAgainst"]
    ff = totals["unblockedShotAttemptsFor"]
    fa = totals["unblockedShotAttemptsAgainst"]

    values = dict(zip(METRICS, (
        ratio(xgf, seconds, 3600),
        ratio(xga, seconds, 3600),
        ratio(xgf - xga, seconds, 3600),
        ratio(xgf, xgf + xga, 100),
        ratio(cf, cf + ca, 100),
        ratio(ff, ff + fa, 100),
    )))

    # extended-team-metrics-v1
    values.update(calculate_team_metrics(totals))
    values.update(advanced_metrics(totals))

    warnings = []
    if not selected:
        warnings.append(
            "Sin partidos 5v5 disponibles antes del corte."
        )
    elif len(selected) < 10:
        warnings.append(
            "Muestra pequeña: menos de 10 partidos."
        )
    if requested and len(selected) < requested:
        warnings.append(
            f"Disponibles {len(selected)} de "
            f"{requested} partidos solicitados."
        )

    return {
        "sample_games": len(selected),
        "requested_games": requested,
        "sample_minutes": round(seconds / 60, 6),
        "first_game_date": (
            selected[0]["date"] if selected else None
        ),
        "last_game_date": (
            selected[-1]["date"] if selected else None
        ),
        "game_ids": [row["game_id"] for row in selected],
        "totals": totals,
        "metrics": values,
        "warnings": warnings,
    }


def build(schedule, records, modified):
    result = {
        "schema_version": 1,
        "date": schedule["date"],
        "updated_at": stamp(),
        "source": {
            "name": "MoneyPuck",
            "url": SOURCE,
            "last_modified": modified,
        },
        "situation": "5on5",
        "time_unit": "seconds",
        "adjustment": "unadjusted",
        "periods": list(PERIODS),
        "metric_groups": METRIC_GROUPS,
        "definitions": {
            "high_danger": "MoneyPuck: unblocked attempts with xG >= 0.20",
            "flurry": "flurryAdjustedxGoals; sin combinar ajustes por marcador o sede",
            "goal_xg_difference": "Goles menos xG de la misma situación y muestra; señal descriptiva",
            "xg_per_attempt": "xG divided by all shot attempts, including blocked shots",
        },
        "coverage_verified": False,
        "coverage_note": (
            "Pendiente de contrastar con el calendario oficial NHL."
        ),
        "games": {},
    }

    for game in schedule["games"]:
        gid = str(game["id"])
        start = datetime.fromisoformat(
            game["startTimeUTC"].replace("Z", "+00:00")
        )
        if start.tzinfo is None:
            raise ValueError(f"Inicio sin zona horaria: {gid}")

        cutoff = start.astimezone(
            ZoneInfo("America/New_York")
        ).date().isoformat()

        pair = {
            "game_id": gid,
            "season": gid[:4],
            "game_type": int(gid[4:6]),
            "cutoff_date": cutoff,
            "cutoff_exclusive": True,
        }

        for side in ("away", "home"):
            team = game[f"{side}Team"]
            history = sorted(
                (
                    row
                    for (abbrev, _), row in records.items()
                    if abbrev == team["abbrev"]
                    and row["game_id"][:6] == gid[:6]
                    and row["game_id"] != gid
                    and row["date"] < cutoff
                ),
                key=lambda row: (row["date"], row["game_id"]),
            )
            pair[side] = {
                "team_id": team["id"],
                "abbrev": team["abbrev"],
                "periods": {
                    key: aggregate(history, size)
                    for key, size in PERIODS.items()
                },
            }

        result["games"][gid] = pair

    return result


def main():
    schedule = json.loads(
        (ROOT / "data/nhl/schedule.json").read_text()
    )
    wanted = {
        (
            str(game["id"])[:4],
            game[f"{side}Team"]["abbrev"],
        )
        for game in schedule["games"]
        for side in ("away", "home")
    }

    records, modified = download(wanted)
    result = build(schedule, records, modified)
    verify_coverage(result, schedule)
    target = ROOT / "data/nhl/advanced.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    result = preserve_file("advanced", result, schedule, target, datetime.now(timezone.utc))

    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=target.parent,
            delete=False,
        ) as handle:
            temporary = Path(handle.name)
            json.dump(
                result, handle,
                ensure_ascii=False,
                indent=2,
                allow_nan=False,
            )
            handle.write("\n")
        os.replace(temporary, target)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()

    print(
        f"Estadísticas preparadas para "
        f"{len(result['games'])} partidos."
    )
    print(result["coverage_note"])


if __name__ == "__main__":
    main()
