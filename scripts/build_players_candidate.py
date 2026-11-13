"""Prepara rendimiento individual y líneas históricas; no publica datos de producción."""
import json
import os
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from lineup_data import instant, registry
from player_metrics import SITUATIONS, historical_units, player_report
from player_sources import fetch_money, fetch_nhl_cohort, request_json

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "diagnostics/players-b5"


def save(name, data):
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def read(name):
    path = ROOT / "data/nhl" / name
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def build():
    schedule = read("schedule.json")
    started = datetime.now(timezone.utc)
    games = [game for game in schedule.get("games", []) if instant(game["startTimeUTC"]) > started
             and game.get("gameState") not in {"LIVE", "CRIT", "FINAL", "OFF"}]
    result = {"schema_version": 1, "calculation_version": 2, "official_coverage_policy": "per_player_team_reference_v1",
              "date": schedule["date"], "updated_at": started.isoformat(), "mode": "candidate_only",
              "time_unit": "seconds", "windows": ["season", "last10", "last5"], "situations": SITUATIONS,
              "games": {}, "sources": {}, "source_issues": [], "source_notes": [],
              "definitions": {
                  "player_windows": "Últimas apariciones oficiales del jugador dentro de esta temporada y fase; pueden incluir otro equipo si fue traspasado.",
                  "unit_windows": "Últimos partidos oficiales del equipo dentro de esta temporada y fase.",
                  "general": "Todas las situaciones; goles, asistencias, puntos, SOG y minutos oficiales NHL.",
                  "situations": "5v5, 5v4 y 4v5 son situaciones exactas MoneyPuck; 5v4 no representa todo el power play.",
                  "ixg": "Suma I_F_xGoals de MoneyPuck; modelo de los tiros propios del jugador.",
                  "assists": "Asistencias reales; MoneyPuck primaryAssists + secondaryAssists.",
                  "on_off": "Rendimiento colectivo con este jugador en hielo o en el banco. No equivale a con/sin un compañero concreto.",
                  "frequencies": "Frecuencias históricas descriptivas, en General; no son probabilidades modeladas.",
                  "no_sample": "Sin apariciones previas; las métricas quedan ausentes, no se convierten en ceros.",
                  "incompatible_official_counts": "Se conserva la aparición y sus valores originales. Los campos afectados quedan ausentes; no se elimina el partido ni se transforma en un cero.",
                  "goals_without_sog": "Un gol concedido puede registrarse sin tiro a puerta. Se conservan los contadores oficiales y una nota de contexto.",
                  "official_coverage": "Consultas por jugador, contrastadas con una referencia por equipo; no se acepta la descarga global limitada a 10.000 filas.",
              }, "unsupported_metrics": {"xA": "No se ha verificado una variable de asistencias esperadas ni su definición en estas fuentes.",
                                           "teammate_specific_with_without": "Sin cálculo validado de parejas concretas; no se deduce de líneas proyectadas."}}
    rosters, roster_meta = {}, {}
    keys = {(g[side + "Team"]["abbrev"], str(g["season"])) for g in games for side in ("away", "home")}
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs = {key: pool.submit(request_json, f"https://api-web.nhle.com/v1/roster/{key[0]}/{key[1]}") for key in keys}
        for key, job in jobs.items():
            payload, meta = job.result()
            rosters[key] = {pid: p for pid, p in registry(payload).items() if p["position"] != "G"}
            roster_meta[key] = meta
    contexts = {}
    for season, phase in sorted({(str(g["season"]), int(g["gameType"])) for g in games}):
        selected_keys = [key for key in keys if key[1] == season]
        wanted_players = {pid for key in selected_keys for pid in rosters[key]}
        wanted_teams = {key[0] for key in selected_keys}
        team_ids = {game[side + "Team"]["abbrev"]: game[side + "Team"]["id"] for game in games if str(game["season"]) == season
                    for side in ("away", "home")}
        with ThreadPoolExecutor(max_workers=4) as pool:
            summary_job = pool.submit(fetch_nhl_cohort, "summary", season, phase, wanted_players, team_ids)
            time_job = pool.submit(fetch_nhl_cohort, "timeonice", season, phase, wanted_players)
            money_job = pool.submit(fetch_money, "skaters", season, phase, wanted_players, wanted_teams)
            units_job = pool.submit(fetch_money, "lines", season, phase, wanted_players, wanted_teams)
            official, team_games, summary_meta = summary_job.result()
            times, _, time_meta = time_job.result()
            money, money_errors, money_meta = money_job.result()
            units, unit_errors, unit_meta = units_job.result()
        contexts[(season, phase)] = {"official": list(official.values()), "times": times, "money": money,
                                      "units": list(units.values()), "team_games": team_games}
        result["sources"][season + "_" + str(phase)] = {"nhl_summary": summary_meta, "nhl_timeonice": time_meta,
                                                         "moneypuck_skaters": money_meta, "moneypuck_lines": unit_meta}
        result["source_issues"].extend(summary_meta.get("quality_issues", []) + money_errors + unit_errors)
        result["source_notes"].extend(summary_meta.get("scoring_notes", []))
    finished = datetime.now(timezone.utc)
    advanced = read("advanced.json")
    for game in schedule.get("games", []):
        gid, start, season, phase = str(game["id"]), instant(game["startTimeUTC"]), str(game["season"]), int(game["gameType"])
        if game not in games or start <= finished:
            result["games"][gid] = {"game_id": gid, "status": "no_pregame_candidate", "start_time_utc": game["startTimeUTC"]}
            continue
        context = contexts[(season, phase)]
        cutoff = start.astimezone(ZoneInfo("America/New_York")).date().isoformat()
        pair = {"game_id": gid, "start_time_utc": game["startTimeUTC"], "observed_at": finished.isoformat(),
                "cutoff_date": cutoff, "cutoff_exclusive": True, "status": "pregame_candidate"}
        for side, other in (("away", "home"), ("home", "away")):
            team = game[side + "Team"]
            players = rosters[(team["abbrev"], season)]
            pair[side] = {"team_id": team["id"], "abbrev": team["abbrev"], "roster_source": roster_meta[(team["abbrev"], season)],
                          "players": {pid: player_report(p, context["official"], context["money"], context["times"], cutoff, gid) for pid, p in players.items()},
                          "historical_units": historical_units(context["units"], team["abbrev"], context["team_games"].get(team["abbrev"], []), cutoff, gid)}
            advanced_pair = advanced.get("games", {}).get(gid, {})
            opponent = advanced_pair.get(other, {})
            pair[side]["rival_context"] = {"status": "unavailable"}
            if (advanced.get("date") == schedule["date"] and opponent.get("team_id") == game[other + "Team"]["id"] and
                advanced_pair.get("cutoff_exclusive") is True and advanced_pair.get("cutoff_date") == cutoff and
                instant(advanced["updated_at"]) <= finished):
                pair[side]["rival_context"] = {"status": "available", "source": "Bloque de equipos 5v5", "updated_at": advanced["updated_at"],
                                               "team_id": opponent["team_id"], "situation": "5v5", "periods": {
                                                   key: {"sample_games": value.get("sample_games"), "sample_minutes": value.get("sample_minutes"),
                                                         "coverage_verified": value.get("coverage_verified"),
                                                         "metrics": {metric: value.get("metrics", {}).get(metric) for metric in ("xga_per60", "sog_against_per60", "hd_against_per60")}}
                                                   for key, value in opponent.get("periods", {}).items()},
                                               "note": "Son tasas colectivas del rival; no se convierten directamente en probabilidad del prop individual."}
        result["games"][gid] = pair
    result["updated_at"] = finished.isoformat()
    all_players = [player for pair in result["games"].values() for side in ("away", "home") for player in pair.get(side, {}).get("players", {}).values()]
    result["counts"] = {"players": len(all_players), "players_with_sample": sum(p["periods"]["season"]["sample_appearances"] > 0 for p in all_players),
                        "players_without_sample": sum(p["periods"]["season"]["sample_appearances"] == 0 for p in all_players)}
    incomplete = []
    for pair in result["games"].values():
        for side in ("away", "home"):
            for player in pair.get(side, {}).get("players", {}).values():
                for window, period in player["periods"].items():
                    for situation, data in period["situations"].items():
                        if data["sample_appearances"] and not data["coverage_verified"]:
                            incomplete.append({"game_id": pair["game_id"], "team": pair[side]["abbrev"], "player_id": player["player_id"],
                                               "name": player["name"], "window": window, "situation": situation, "issues": data["issues"]})
                    if period["sample_appearances"] and not period.get("usage_coverage_verified"):
                        incomplete.append({"game_id": pair["game_id"], "team": pair[side]["abbrev"], "player_id": player["player_id"],
                                           "name": player["name"], "window": window, "situation": "official_usage", "issues": [{"reason": "incomplete_official_usage"}]})
    result["coverage_verified"] = not incomplete and not result["source_issues"]
    save("players-candidate.json", result)
    report = {"status": "candidate_ready" if result["coverage_verified"] else "candidate_partial_requires_review", "counts": result["counts"],
              "coverage_verified": result["coverage_verified"], "incomplete_windows": incomplete, "source_issues": result["source_issues"], "source_notes": result["source_notes"],
              "note": "La comprobación de acceso y cálculo no sustituye la validación del modelo. No se han publicado datos ni probabilidades."}
    save("validation.json", report)
    lines = ["# Rendimiento individual NHL: datos candidatos", "", f"Jugadores: {result['counts']['players']}",
             f"Con muestra: {result['counts']['players_with_sample']}; sin muestra: {result['counts']['players_without_sample']}",
             f"Ventanas con cobertura parcial: {len(incomplete)}", "", "Apariciones del jugador y partidos del equipo tienen ventanas separadas.",
             "xA y con/sin un compañero específico siguen sin cobertura validada."]
    summary = "\n".join(lines) + "\n"
    (OUT / "summary.md").write_text(summary, encoding="utf-8")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as stream:
            stream.write(summary)
    print(json.dumps(report["counts"], ensure_ascii=False), flush=True)
    print("Cobertura:", result["coverage_verified"], "| Ventanas parciales:", len(incomplete), flush=True)


def main():
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise SystemExit("Ejecutar la preparación de estadísticas desde GitHub Actions.")
    try:
        build()
    except Exception as error:
        save("error.json", {"error": type(error).__name__ + ": " + str(error), "details": getattr(error, "details", None)})
        raise


if __name__ == "__main__":
    main()
