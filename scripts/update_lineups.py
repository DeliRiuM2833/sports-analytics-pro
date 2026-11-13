"""Publica capturas de alineaciones; conservar identidad, evidencia y corte prepartido."""
import copy
import json
import os
from pathlib import Path
import tempfile
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from lineup_data import instant, valid_previous
import build_lineups_candidate as builder

ROOT = Path(__file__).resolve().parents[1]
DESTINATION = ROOT / "data/nhl/lineups.json"


def atomic_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, suffix=".tmp", delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def promote(schedule, candidate, previous, now):
    if candidate.get("schema_version") != 1 or candidate.get("date") != schedule["date"]:
        raise ValueError("El candidato no corresponde a la jornada y formato esperados")
    if instant(candidate["updated_at"]) > now:
        raise ValueError("El candidato tiene una fecha futura")
    result = copy.deepcopy(candidate)
    result.update(mode="production", updated_at=now.isoformat(), polling_interval_minutes=15,
                  freshness_limit_minutes=45)
    same_previous = previous if (previous or {}).get("date") == schedule["date"] else {}
    for game in schedule["games"]:
        gid = str(game["id"])
        pair = result.get("games", {}).get(gid)
        old = same_previous.get("games", {}).get(gid)
        started = now >= instant(game["startTimeUTC"]) or game.get("gameState") in {"LIVE", "CRIT", "FINAL", "OFF"}
        if started:
            early_live = now < instant(game["startTimeUTC"])
            safe = old if valid_previous(old, game) else pair if not early_live and valid_previous(pair, game) else None
            if safe is not None:
                result["games"][gid] = copy.deepcopy(safe)
                result["games"][gid]["frozen"] = True
            else:
                result["games"][gid] = {"game_id": gid, "start_time_utc": game["startTimeUTC"],
                                        "status": "no_pregame_snapshot", "frozen": True, "observed_at": None}
        elif not valid_previous(pair, game) and valid_previous(old, game):
            result["games"][gid] = copy.deepcopy(old)
            result["games"][gid]["refresh_error"] = "Se conserva la última captura válida; consulta nueva incompleta"
    result["structural_coverage_complete"] = all(valid_previous(result["games"].get(str(g["id"])), g) for g in schedule["games"])
    result["all_lineups_confirmed"] = bool(schedule["games"]) and all(
        pair.get(side, {}).get("lineup_status") == "confirmed" for pair in result["games"].values() for side in ("away", "home"))
    return result


def main():
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise SystemExit("Ejecutar la actualización de alineaciones desde GitHub Actions.")
    schedule = json.loads((ROOT / "data/nhl/schedule.json").read_text(encoding="utf-8"))
    today = datetime.now(ZoneInfo("America/Caracas")).date().isoformat()
    if schedule.get("date") != today:
        raise ValueError("Primero debe actualizarse el calendario de la jornada de Caracas")
    previous = json.loads(DESTINATION.read_text(encoding="utf-8")) if DESTINATION.exists() else None
    attempted_at = datetime.now(timezone.utc)
    try:
        builder.main()
    except SystemExit as error:
        if error.code not in (None, 0):
            print(f"::warning::Fuentes incompletas: {error}", flush=True)
    path = ROOT / "diagnostics/lineups-b5/lineups-candidate.json"
    candidate = json.loads(path.read_text(encoding="utf-8"))
    if instant(candidate["updated_at"]) < attempted_at:
        raise ValueError("El candidato es anterior al intento actual; se conserva el archivo de producción")
    result = promote(schedule, candidate, previous, datetime.now(timezone.utc))
    atomic_json(DESTINATION, result)
    for gid, pair in result["games"].items():
        print(gid, pair["status"], "congelada=" + str(pair["frozen"]), flush=True)
        for side in ("away", "home"):
            team = pair.get(side, {})
            if team:
                print(" ", team.get("abbrev"), team.get("lineup_status"), flush=True)
    print("lineups.json guardado; cobertura estructural:", result["structural_coverage_complete"], flush=True)


if __name__ == "__main__":
    main()
