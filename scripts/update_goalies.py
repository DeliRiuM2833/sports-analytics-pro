"""Estadísticas prepartido: ventanas NHL verificadas contra MoneyPuck."""
import json
import math
import os
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
from zipfile import BadZipFile

from goalie_danger import VERSION as DANGER_VERSION, download_shots, summarize_danger
from goalie_metrics import FIELDS, PERIODS, SITUATIONS, aggregate, number
from goalie_sources import (
    NhlSourceUnavailable, index_moneypuck, instant, moneypuck_games,
    official_appearances, roster, stamp,
)

ROOT = Path(__file__).resolve().parents[1]
DESTINATION = ROOT / "data/nhl/goalies.json"
QUALITY_FIELDS = (
    "lowDangerShots", "mediumDangerShots", "highDangerShots",
    "lowDangerxGoals", "mediumDangerxGoals", "highDangerxGoals",
    "lowDangerGoals", "mediumDangerGoals", "highDangerGoals", "flurryAdjustedxGoals",
)


def selected_history(official, player_id, cutoff, target):
    return sorted((row for row in official
                   if row["player_id"] == str(player_id)
                   and row["game_id"][:6] == target[:6]
                   and row["game_id"] != target and row["date"] < cutoff),
                  key=lambda row: (row["date"], row["game_id"]), reverse=True)


def quality(rows):
    totals = {}
    for field in QUALITY_FIELDS:
        values = [number(row, field) for row in rows]
        totals[field] = (math.fsum(values) if rows and all(v is not None for v in values) else None)
    return {
        "totals": totals,
        "shot_denominator_verified": False,
        "note": "No se calcula SV% ni reparto porcentual por peligro: "
                "el denominador de esas categorías aún no está verificado.",
    }


def verify_general(row, official):
    if row is None:
        return ["missing_row"]
    problems = []
    if row["gameDate"] != official["date"]:
        problems.append("date")
    for field, expected in (("icetime", official["seconds"]),
                            ("goals", official["goals_against"]),
                            ("ongoal", official["shots_against"])):
        value = number(row, field)
        tolerance = 1 if field == "icetime" else 0
        if value is None or abs(value - expected) > tolerance:
            problems.append(field)
    return problems



def comparison_details(source, official, fields):
    mapping = {"icetime": ("seconds", "segundos"),
               "ongoal": ("shots_against", "tiros"),
               "goals": ("goals_against", "goles")}
    result = {}
    for field in fields:
        if field in mapping:
            key, unit = mapping[field]
            value = number(source, field)
            expected = official[key]
            result[field] = {"moneypuck": value, "nhl": expected,
                             "difference": value - expected if value is not None else None,
                             "unit": unit}
        elif field == "date":
            result[field] = {"moneypuck": source["gameDate"], "nhl": official["date"]}
        else:
            result[field] = {"moneypuck": None, "nhl": "aparición registrada"}
    return result


def build_goalie(player, official, indexed, cutoff, target, shot_index=None):
    pid = player["id"]
    history = selected_history(official, pid, cutoff, target)
    official_ids = {row["game_id"] for row in history}
    extras = sorted(gid for (who, gid, situation), row in indexed.items()
                    if who == pid and situation == "all" and gid[:6] == target[:6]
                    and gid != target and row["gameDate"] < cutoff
                    and (number(row, "icetime") or 0) > 0 and gid not in official_ids)
    source_index = {(gid, sit): row for (who, gid, sit), row in indexed.items() if who == pid}
    periods = {}
    for key, requested in PERIODS.items():
        selected = history[:requested] if requested else history
        ids = [row["game_id"] for row in selected]
        mismatches = {row["game_id"]: issues for row in selected
                      if (issues := verify_general(source_index.get((row["game_id"], "all")), row))}
        # Cobertura e igualdad de contadores son comprobaciones distintas.
        # Las métricas usan únicamente contadores MoneyPuck, nunca mezclas.
        same_games = not extras and not any(
            "missing_row" in fields or "date" in fields
            for fields in mismatches.values())
        differences = {
            row["game_id"]: comparison_details(
                source_index.get((row["game_id"], "all")), row,
                mismatches[row["game_id"]])
            for row in selected if row["game_id"] in mismatches
        }
        situations = {}
        for situation in SITUATIONS:
            item = aggregate(ids, source_index, situation)
            item["coverage_verified"] = same_games and item["status"] not in ("missing", "partial")
            item["metric_source"] = "MoneyPuck"
            # Una identidad/fecha incorrecta o una aparición ausente sí bloquea
            # la ventana. Los desacuerdos numéricos se conservan como avisos.
            if not same_games:
                item["metrics"] = dict.fromkeys(item["metrics"])
                item["status"] = "coverage_mismatch"
            item["quality"] = quality([source_index.get((gid, situation)) for gid in ids])
            danger = summarize_danger(pid, ids, situation, source_index, shot_index)
            item["quality"].update(danger=danger, shot_denominator_verified=danger["coverage_verified"],
                                   note="Intentos sin bloqueo en los contadores originales; SV% por peligro usa solo tiros a puerta del detalle de disparos MoneyPuck.")
            situations[situation] = item
        periods[key] = {
            "sample_games": len(ids), "requested_games": requested,
            "small_sample": len(ids) < 10,
            "window_satisfied": requested is None or len(ids) >= requested,
            "game_ids": ids, "expected_game_ids": ids,
            "source_game_ids": [gid for gid in ids if (gid, "all") in source_index],
            "unexpected_game_ids": extras, "counter_mismatches": mismatches,
            "counter_differences": differences, "counter_agreement": not mismatches,
            "metric_source": "MoneyPuck",
            "coverage_verified": all(item["coverage_verified"] for item in situations.values()),
            "starts": sum(row["started"] for row in selected),
            "relief_appearances": sum(not row["started"] for row in selected),
            "first_game_date": selected[-1]["date"] if selected else None,
            "last_game_date": selected[0]["date"] if selected else None,
            "situations": situations,
        }
    cutoff_day = date.fromisoformat(cutoff)
    workload = {}
    for days in (7, 14):
        selected = [row for row in history
                    if 0 < (cutoff_day - date.fromisoformat(row["date"])).days <= days]
        workload[f"last{days}"] = {
            "appearances": len(selected), "starts": sum(row["started"] for row in selected),
            "relief_appearances": sum(not row["started"] for row in selected),
            "seconds": sum(row["seconds"] for row in selected),
            "shots_against": sum(row["shots_against"] for row in selected),
            "game_ids": [row["game_id"] for row in selected],
        }
    latest = history[0]["date"] if history else None
    gap = (cutoff_day - date.fromisoformat(latest)).days if latest else None
    workload.update(last_appearance_date=latest, full_rest_days=max(0, gap - 1) if gap else None,
                    appeared_previous_day=gap == 1,
                    note="Carga NHL por fechas anteriores al corte; no incluye el partido analizado.")
    recent = []
    for row in history[:5]:
        source = source_index.get((row["game_id"], "all"))
        xga = number(source, "xGoals")
        fields = verify_general(source, row)
        matched = source is not None and "date" not in fields
        goals = number(source, "goals")
        counters = {field: number(source, field) for field in FIELDS}
        recent.append({**row, "xga": xga if matched else None,
                       "gsax": xga - goals if matched and xga is not None and goals is not None else None,
                       "moneypuck": counters, "metric_source": "MoneyPuck",
                       "moneypuck_appearance_matched": matched,
                       "moneypuck_verified": matched and not fields,
                       "counter_differences": comparison_details(source, row, fields)})
    return {**player, "metric_source": "MoneyPuck", "workload_source": "NHL",
            "periods": periods, "workload": workload, "recent_games": recent}


def same_fixture(pair, game):
    return (isinstance(pair, dict) and pair.get("reference_start_time_utc") == game["startTimeUTC"]
            and pair.get("away", {}).get("team_id") == game["awayTeam"]["id"]
            and pair.get("home", {}).get("team_id") == game["homeTeam"]["id"])


def build(schedule, official, indexed, rosters, sources, previous=None, now=None, shot_index=None):
    now = now or datetime.now(timezone.utc)
    result = {
        "schema_version": 1, "date": schedule["date"], "updated_at": now.isoformat(),
        "timezone": "America/Caracas", "time_unit": "seconds",
        "calculation_version": 2, "danger_version": DANGER_VERSION, "metric_source": "MoneyPuck",
        "comparison_policy": "Las apariciones se contrastan con NHL. Los contadores "
                             "de cada fuente se conservan por separado; las métricas "
                             "usan exclusivamente MoneyPuck. Las diferencias no prueban "
                             "por sí solas cuál fuente es correcta.",
        "sources": sources, "coverage_reference": "NHL goalie/summary: todas las páginas",
        "cutoff_policy": "Fechas NHL anteriores al día de inicio en America/New_York; "
                         "temporada y fase del encuentro; incluye apariciones como suplente.",
        "periods": list(PERIODS), "situations": list(SITUATIONS), "games": {},
    }
    for game in schedule["games"]:
        gid = str(game["id"])
        start = instant(game["startTimeUTC"])
        cutoff = start.astimezone(ZoneInfo("America/New_York")).date().isoformat()
        old = (previous or {}).get("games", {}).get(gid)
        if start <= now and same_fixture(old, game) and old.get("status") == "ok":
            result["games"][gid] = dict(old, frozen=True)
            continue
        pair = {
            "game_id": gid, "reference_start_time_utc": game["startTimeUTC"],
            "cutoff_date": cutoff, "cutoff_exclusive": True,
            "observed_at": now.isoformat(), "frozen": False, "status": "ok",
            "danger_version": DANGER_VERSION, "sources": sources,
        }
        for side in ("away", "home"):
            team = game[f"{side}Team"]
            players, metadata = rosters.get((team["abbrev"], game["season"]), ([], {}))
            pair[side] = {"team_id": team["id"], "abbrev": team["abbrev"],
                          "roster_source": metadata, "goalies": {}}
            # Una consulta posterior al inicio no prueba la plantilla prepartido.
            if start <= now:
                pair["status"] = "no_pregame_snapshot"
                continue
            if not players:
                raise ValueError(f"Plantilla previa no disponible para {team['abbrev']}")
            for player in players:
                pair[side]["goalies"][player["id"]] = build_goalie(player, official, indexed, cutoff, gid, shot_index)
        pair["coverage_verified"] = pair["status"] == "ok" and all(
            period["coverage_verified"] for side in ("away", "home")
            for goalie in pair[side]["goalies"].values() for period in goalie["periods"].values())
        pair["danger_coverage_verified"] = pair["status"] == "ok" and all(
            sample.get("quality", {}).get("danger", {}).get("coverage_verified") is True
            for side in ("away", "home") for goalie in pair[side]["goalies"].values()
            for period in goalie["periods"].values() for sample in period["situations"].values())
        result["games"][gid] = pair
    result["danger_coverage_verified"] = all(p.get("danger_coverage_verified") is True for p in result["games"].values())
    result["coverage_verified"] = all(p["coverage_verified"] for p in result["games"].values())
    discrepancies = {}
    for pair in result["games"].values():
        for side in ("away", "home"):
            for goalie in pair[side]["goalies"].values():
                period = goalie["periods"]["season"]
                for gid, fields in period["counter_mismatches"].items():
                    if any(field in ("ongoal", "icetime", "goals") for field in fields):
                        discrepancies[(goalie["id"], gid)] = {
                            "player_id": goalie["id"], "name": goalie["name"], "game_id": gid,
                            "fields": fields, "values": period.get("counter_differences", {}).get(gid),
                        }
    result["source_discrepancies"] = list(discrepancies.values())
    result["source_discrepancy_count"] = len(discrepancies)
    return result


def write_atomic(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         suffix=".tmp", delete=False) as handle:
            temporary = Path(handle.name)
            json.dump(value, handle, ensure_ascii=False, indent=2, allow_nan=False)
            handle.write("\n")
        os.replace(temporary, path)
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)


def main(directory=None, official_fn=official_appearances,
         moneypuck_fn=moneypuck_games, roster_fn=roster):
    directory = Path(directory) if directory is not None else ROOT / "data/nhl"
    destination = directory / "goalies.json"
    schedule = json.loads((directory / "schedule.json").read_text())
    today = datetime.now(ZoneInfo("America/Caracas")).date().isoformat()
    if schedule["date"] != today:
        raise ValueError("Actualizar primero el calendario de hoy")
    games = schedule["games"]
    if any(game["gameType"] != 2 for game in games):
        raise ValueError("Esta versión valida temporada regular; falta verificar la fuente de otras fases")
    previous = json.loads(destination.read_text()) if destination.exists() else None
    official, mp_rows, sources, rosters = [], [], {"nhl": [], "moneypuck": []}, {}
    now = datetime.now(timezone.utc)
    upcoming = [game for game in games if instant(game["startTimeUTC"]) > now]
    try:
        for season in sorted({game["season"] for game in upcoming}):
            rows, meta = official_fn(season)
            official.extend(rows)
            sources["nhl"].append(meta)
            rows, meta = moneypuck_fn(str(season)[:4])
            mp_rows.extend(rows)
            sources["moneypuck"].append(meta)
        for game in upcoming:
            for side in ("away", "home"):
                key = (game[f"{side}Team"]["abbrev"], game["season"])
                if key not in rosters:
                    rosters[key] = roster_fn(*key)
    except NhlSourceUnavailable as error:
        if not destination.exists():
            raise
        print(
            "::warning::Porteros NHL sin actualizar: "
            f"{error}. Se conserva goalies.json anterior "
            "con su fecha de captura; se reintenta en el próximo "
            "ciclo y no se bloquean los pasos siguientes.",
            flush=True,
        )
        return
    needed = set()
    for game in upcoming:
        cutoff = instant(game["startTimeUTC"]).astimezone(ZoneInfo("America/New_York")).date().isoformat()
        for side in ("away", "home"):
            for player in rosters[(game[f"{side}Team"]["abbrev"], game["season"])][0]:
                needed.update((player["id"], row["game_id"]) for row in
                              selected_history(official, player["id"], cutoff, str(game["id"])))
    shot_index = {}
    sources["moneypuck_shots"] = []
    for year in sorted({gid[:4] for _, gid in needed}):
        try:
            current, metadata = download_shots(year, {(pid, gid) for pid, gid in needed if gid[:4] == year})
            shot_index.update(current)
            sources["moneypuck_shots"].append(metadata)
        except (OSError, ValueError, KeyError, BadZipFile) as error:
            sources["moneypuck_shots"].append({"url": f"https://peter-tanner.com/moneypuck/downloads/shots_{year}.zip",
                                              "checked_at": stamp(), "available": False, "error": str(error)[:200]})
            shot_index = None
            print(f"::warning::SV% por peligro: archivo de disparos no disponible: {error}", flush=True)
            break
    result = build(schedule, official, index_moneypuck(mp_rows), rosters, sources, previous, shot_index=shot_index)
    write_atomic(destination, result)
    available = sum(pair["status"] == "ok" for pair in result["games"].values())
    print(f"goalies.json: {len(games)} encuentros; {available} con plantilla prepartido; "
          f"cobertura completa: {result['coverage_verified']}", flush=True)
    for gid, pair in result["games"].items():
        if pair["status"] != "ok":
            print(f"{gid}: sin captura previa al inicio; no se reconstruye el titular ni la plantilla")
        for side in ("away", "home"):
            for goalie in pair[side]["goalies"].values():
                period = goalie["periods"]["last5"]
                print(f"{gid}/{pair[side]['abbrev']}/{goalie['name']}: "
                      f"{period['sample_games']} apariciones, {period['starts']} inicios, "
                      f"{period['relief_appearances']} relevos; "
                      f"cobertura={period['coverage_verified']}; "
                      f"concordancia de contadores={not period['counter_mismatches']}")
    if result["source_discrepancy_count"]:
        print("::warning::Hay diferencias NHL/MoneyPuck; las métricas usan MoneyPuck y el detalle queda en goalies.json")
        for item in result["source_discrepancies"]:
            print(f"{item['name']} | {item['game_id']} | {item['values']}")
    if not result["coverage_verified"]:
        print("::warning::Porteros con cobertura incompleta o sin captura prepartido; revisar goalies.json")
    print(f"SV% por peligro: cobertura completa={result['danger_coverage_verified']}")
    for gid, pair in result["games"].items():
        if pair.get("frozen") and pair.get("danger_version") != DANGER_VERSION:
            print(f"{gid}: captura anterior sin SV% por peligro; no se completa después del inicio")
        for side in ("away", "home"):
            for goalie in pair[side]["goalies"].values():
                for window, period in goalie["periods"].items():
                    for situation, sample in period["situations"].items():
                        danger = sample.get("quality", {}).get("danger", {})
                        if window != "last5" and danger.get("coverage_verified") is True:
                            continue
                        print(f"{gid}/{pair[side]['abbrev']}/{goalie['name']}/{window}/{situation}: "
                              f"SV% peligro={danger.get('status', 'captura anterior')}; "
                              f"alto={danger.get('tiers', {}).get('high', {}).get('sv_pct')}; "
                              f"incidencias={dict(list(danger.get('issues', {}).items())[:5])}")


if __name__ == "__main__":
    main()
