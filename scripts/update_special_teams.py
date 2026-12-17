"""PP/PK oficiales y tasas MoneyPuck, con corte anterior al partido."""

import csv
import io
import json
import math
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from moneypuck_download import open_moneypuck
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from matchup_metrics import (SPECIAL_EXTRA, SPECIAL_METRICS, special_metrics, validate_special_row, preserve_file)

ROOT = Path(__file__).resolve().parents[1]
MONEYPUCK = "https://moneypuck.com/moneypuck/playerData/careers/gameByGame/all_teams.csv"
NHL = "https://api.nhle.com/stats/rest/en/team/"
PERIODS = {"season": None, "last10": 10, "last5": 5}

REPORTS = {
    "powerplay": {
        "powerPlayGoalsFor": "pp_goals",
        "ppOpportunities": "pp_opportunities",
    },
    "penaltykill": {
        "ppGoalsAgainst": "pk_goals_against",
        "timesShorthanded": "times_shorthanded",
    },
    "penalties": {
        "penalties": "penalties_taken",
        "totalPenaltiesDrawn": "penalties_drawn",
    },
}
SITUATIONS = {
    "5on4": ("xGoalsFor", "highDangerShotsFor"),
    "4on5": ("xGoalsAgainst", "highDangerShotsAgainst"),
}
METRICS = (
    "pp_pct", "pk_pct", "pp_opportunities_per_game",
    "penalties_taken_per_game", "penalties_drawn_per_game",
    "xgf_5on4_per60", "xga_4on5_per60",
    "hd_for_5on4_per60", "hd_against_4on5_per60",
)

METRICS = METRICS + SPECIAL_METRICS


class NhlSourceUnavailable(Exception):
    """La API de la NHL no respondió o rechazó la consulta.

    Solo cubre fallos de transporte/HTTP de la fuente. Los errores de
    datos o de validación siguen propagándose y fallando en rojo.
    """


def number(value):
    result = float(value)
    if not math.isfinite(result) or result < 0:
        raise ValueError(f"Contador inválido: {value!r}")
    return result


def instant(value):
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise ValueError("La fecha de corte no tiene zona horaria.")
    return result


def official(team_id, prefix, opener=urlopen):
    season = f"{prefix[:4]}{int(prefix[:4]) + 1}"
    expression = (
        f"seasonId={season} and gameTypeId={int(prefix[4:6])}"
        f" and teamId={team_id}"
    )
    reports = {}
    for report, fields in REPORTS.items():
        query = urlencode({
            "isAggregate": "false", "isGame": "true",
            "start": 0, "limit": 100, "cayenneExp": expression,
        })
        request = Request(NHL + report + "?" + query, headers={
            "User-Agent": "SportsAnalyticsPro/1.0",
            "Accept": "application/json",
        })
        try:
            with opener(request, timeout=45) as response:
                payload = json.load(response)
        except (HTTPError, URLError, TimeoutError, ConnectionError) as error:
            raise NhlSourceUnavailable(
                f"NHL no respondió o rechazó la consulta ({report}): {error}"
            ) from error

        rows = payload.get("data")
        if not isinstance(rows, list) or payload.get("total") != len(rows):
            raise ValueError(
                f"Respuesta NHL incompleta: {team_id}, {report}."
            )

        records = {}
        for row in rows:
            gid = str(row["gameId"])
            if (
                len(gid) != 10 or not gid.isdigit()
                or gid[:6] != prefix
                or row["teamId"] != team_id
                or row.get("gamesPlayed") != 1
                or gid in records
            ):
                raise ValueError(
                    f"Fila NHL incompatible o duplicada: {report}, {gid}."
                )
            values = {
                key: number(row[field])
                for field, key in fields.items()
            }
            if any(value != int(value) for value in values.values()):
                raise ValueError(f"Recuento NHL no entero: {report}, {gid}.")
            records[gid] = values
        reports[report] = records
    return reports


def situational(wanted):
    records = {}
    with open_moneypuck(MONEYPUCK, timeout=90) as response:
        modified = response.headers.get("Last-Modified")
        reader = csv.DictReader(
            io.TextIOWrapper(response, encoding="utf-8-sig")
        )
        required = {"team", "gameId", "situation", "iceTime"}
        required.update(
            field for fields in SITUATIONS.values() for field in fields
        )
        required.update(field for fields in SPECIAL_EXTRA.values() for field in fields.values())
        if not required.issubset(reader.fieldnames or []):
            raise ValueError("Faltan columnas de equipos especiales.")

        for row in reader:
            team = row["team"]
            gid = row["gameId"]
            situation = row["situation"]
            if (team, gid) not in wanted or situation not in SITUATIONS:
                continue

            key = (team, gid, situation)
            if key in records:
                raise ValueError(f"Fila MoneyPuck duplicada: {key}.")

            xg, danger = SITUATIONS[situation]
            values = {
                "seconds": number(row["iceTime"]),
                "xg": number(row[xg]),
                "high_danger": number(row[danger]),
            }
            values.update({key: number(row[field]) for key, field in SPECIAL_EXTRA[situation].items()})
            validate_special_row(values)
            if (
                values["seconds"] > 14400
                or (
                    values["seconds"] == 0
                    and (values["xg"] > 0 or values["high_danger"] > 0)
                )
            ):
                raise ValueError(f"Tiempo y eventos incompatibles: {key}.")
            records[key] = values
    return records, modified


def aggregate(ids, requested, reports, money, abbrev):
    sources = dict(reports)
    for situation in SITUATIONS:
        sources[situation] = {
            gid: money[(abbrev, gid, situation)]
            for gid in ids if (abbrev, gid, situation) in money
        }

    missing = {
        source: [gid for gid in ids if gid not in rows]
        for source, rows in sources.items()
    }
    complete = not any(missing.values())
    common = [
        gid for gid in ids
        if all(gid in rows for rows in sources.values())
    ]
    totals = {
        key: math.fsum(
            reports[report][gid][key]
            for gid in ids if gid in reports[report]
        )
        for report, fields in REPORTS.items()
        for key in fields.values()
    }
    for situation in SITUATIONS:
        rows = sources[situation]
        for key in ("seconds", "xg", "high_danger", *SPECIAL_EXTRA[situation]):
            totals[f"{situation}_{key}"] = math.fsum(
                rows[gid][key] for gid in ids if gid in rows
            )

    def ratio(a, b, scale=1):
        return round(a / b * scale, 6) if b > 0 else None

    pk_failure = ratio(
        totals["pk_goals_against"], totals["times_shorthanded"], 100
    )
    metrics = {
        "pp_pct": ratio(
            totals["pp_goals"], totals["pp_opportunities"], 100
        ),
        "pk_pct": (
            round(100 - pk_failure, 6)
            if pk_failure is not None else None
        ),
        "pp_opportunities_per_game": ratio(
            totals["pp_opportunities"], len(ids)
        ),
        "penalties_taken_per_game": ratio(
            totals["penalties_taken"], len(ids)
        ),
        "penalties_drawn_per_game": ratio(
            totals["penalties_drawn"], len(ids)
        ),
        "xgf_5on4_per60": ratio(
            totals["5on4_xg"], totals["5on4_seconds"], 3600
        ),
        "xga_4on5_per60": ratio(
            totals["4on5_xg"], totals["4on5_seconds"], 3600
        ),
        "hd_for_5on4_per60": ratio(
            totals["5on4_high_danger"], totals["5on4_seconds"], 3600
        ),
        "hd_against_4on5_per60": ratio(
            totals["4on5_high_danger"], totals["4on5_seconds"], 3600
        ),
    }

    metrics.update(special_metrics(totals, len(ids)))

    warnings = []
    if not complete:
        metrics = dict.fromkeys(METRICS)
        totals = None
        warnings.append(
            "Faltan filas de origen; las métricas de esta ventana "
            "no están disponibles."
        )
    elif not ids:
        warnings.append("Sin partidos finalizados antes del corte.")
    else:
        if len(ids) < 10:
            warnings.append("Muestra pequeña: menos de 10 partidos.")
        for key, text in (
            ("pp_opportunities", "Sin oportunidades de PP: PP% no disponible."),
            ("times_shorthanded", "Sin inferioridades: PK% no disponible."),
            ("5on4_seconds", "Sin tiempo 5 contra 4: tasas no disponibles."),
            ("4on5_seconds", "Sin tiempo 4 contra 5: tasas no disponibles."),
        ):
            if totals[key] == 0:
                warnings.append(text)

    if requested and len(ids) < requested:
        warnings.append(
            f"Disponibles {len(ids)} de {requested} partidos solicitados."
        )
    return {
        "coverage_verified": complete,
        "expected_games": len(ids),
        "expected_game_ids": ids,
        "game_ids": common,
        "sample_games": len(common),
        "requested_games": requested,
        "missing_game_ids": missing,
        "totals": totals,
        "metrics": metrics,
        "warnings": warnings,
    }


def references(schedule, context):
    if context["date"] != schedule["date"]:
        raise ValueError("Contexto y calendario de jornadas distintas.")

    jobs = []
    for game in schedule["games"]:
        target = str(game["id"])
        for side in ("away", "home"):
            team = game[f"{side}Team"]
            own = context["games"][target][side]
            form = own["form"]
            ids = [str(value) for value in form["game_ids"]]

            if (
                own["team_id"] != team["id"]
                or own["abbrev"] != team["abbrev"]
                or str(form["reference_game_id"]) != target
                or instant(form["reference_start_time_utc"])
                != instant(game["startTimeUTC"])
                or len(ids) != len(set(ids))
                or target in ids
                or len(ids) != form["overall"]["played"]
                or any(
                    len(gid) != 10 or not gid.isdigit()
                    or gid[:6] != target[:6]
                    for gid in ids
                )
                or [
                    str(row["id"])
                    for row in reversed(form["recent_games"])
                ] != ids[-10:]
            ):
                raise ValueError(
                    f"Historial NHL incompatible con el corte: {target}, {side}."
                )
            jobs.append((game, side, team, ids))
    return jobs


def main(directory=None, official_fn=official, situational_fn=situational):
    directory = Path(directory) if directory is not None else ROOT / "data/nhl"
    schedule = json.loads((directory / "schedule.json").read_text())
    context = json.loads((directory / "context.json").read_text())
    jobs = references(schedule, context)

    wanted = {
        (team["abbrev"], gid)
        for _, _, team, ids in jobs for gid in ids
    }
    money, modified = situational_fn(wanted)
    cache = {}
    result = {
        "schema_version": 1,
        "date": schedule["date"],
        "updated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "scope": "special_teams",
        "matchup_metrics": list(SPECIAL_METRICS),
        "time_unit": "seconds",
        "periods": list(PERIODS),
        "sources": [
            {"name": "NHL", "url": NHL, "reports": list(REPORTS)},
            {"name": "MoneyPuck", "url": MONEYPUCK, "last_modified": modified},
        ],
        "definitions": {
            "official": (
                "PP% y PK%: todas las superioridades e inferioridades; "
                "porcentajes calculados con los recuentos acumulados."
            ),
            "situational": (
                "MoneyPuck: xGF y peligro generado en 5on4; xGA y peligro "
                "permitido en 4on5. Tasas por 60 minutos en esa situación."
            ),
            "high_danger": (
                "MoneyPuck: intentos no bloqueados con xG >= 0.20."
            ),
            "flurry": "flurryAdjustedxGoals; sin ajuste por marcador/sede",
            "real_rates": "Goles, tiros y xG MoneyPuck de la misma situación y los mismos minutos; distintos de los PP/PK oficiales globales",
            "discipline": (
                "Sanciones cometidas y provocadas por partido; "
                "no equivalen a oportunidades de PP."
            ),
        },
        "coverage_reference": "Historial NHL de context.json",
        "coverage_reference_updated_at": context["updated_at"],
        "coverage_verified": True,
        "games": {},
    }

    for game, side, team, ids in jobs:
        target = str(game["id"])
        key = (team["id"], target[:6])
        if key not in cache:
            try:
                cache[key] = official_fn(*key)
            except NhlSourceUnavailable as error:
                target = directory / "special_teams.json"
                if not target.exists():
                    raise
                print(
                    "::warning::Equipos especiales NHL sin actualizar: "
                    f"{error}. Se conserva special_teams.json anterior "
                    "con su fecha de captura; se reintenta en el próximo "
                    "ciclo y no se bloquean los pasos siguientes.",
                    flush=True,
                )
                return
            print(f"Informes NHL comprobados: {team['abbrev']}", flush=True)

        pair = result["games"].setdefault(target, {
            "game_id": target,
            "cutoff_start_time_utc": game["startTimeUTC"],
            "cutoff_exclusive": True,
        })
        periods = {
            name: aggregate(
                ids[-size:] if size else ids,
                size, cache[key], money, team["abbrev"]
            )
            for name, size in PERIODS.items()
        }
        pair[side] = {
            "team_id": team["id"],
            "abbrev": team["abbrev"],
            "periods": periods,
        }
        result["coverage_verified"] &= all(
            period["coverage_verified"] for period in periods.values()
        )

    target = directory / "special_teams.json"
    result = preserve_file("special_teams", result, schedule, target, datetime.now(timezone.utc))
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=directory, delete=False
        ) as handle:
            temporary = Path(handle.name)
            json.dump(
                result, handle, ensure_ascii=False, indent=2, allow_nan=False
            )
            handle.write("\n")
        os.replace(temporary, target)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()

    print(f"Equipos especiales preparados: {len(result['games'])} partidos.")
    print(f"Cobertura completa: {result['coverage_verified']}")


if __name__ == "__main__":
    main()
