"""Fetch and atomically publish the first NBA block from ESPN's own feeds."""
import argparse
import gzip
import json
import os
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.request import Request, urlopen

from nba_context import CARACAS, annotate_opponents, head_to_head, instant, normalize_event, pending_opponent, parse_injuries, parse_standings, team_context

from nba_official_injuries import INDEX as OFFICIAL_INDEX, FILE as OFFICIAL_FILE, enrich

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba"
STANDINGS = "https://site.api.espn.com/apis/v2/sports/basketball/nba/standings"


def fetch(url):
    for attempt in range(3):
        try:
            request = Request(url, headers={"User-Agent": "SportsAnalyticsPro/1.0", "Accept": "application/json",
                                            "Accept-Encoding": "identity"})
            with urlopen(request, timeout=35) as response:
                raw = response.read()
            if raw.startswith(b"\x1f\x8b"):
                raw = gzip.decompress(raw)
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ValueError("Respuesta ESPN sin objeto JSON")
            return data
        except Exception:
            if attempt == 2:
                raise
            time.sleep(attempt + 1)


def atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    name = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as output:
            name = output.name
            json.dump(value, output, ensure_ascii=False, indent=2, allow_nan=False)
            output.write("\n")
        os.replace(name, path)
    finally:
        if name:
            Path(name).unlink(missing_ok=True)


def build(today, fetcher=fetch):
    daily_url = BASE + "/scoreboard?dates=" + today.strftime("%Y%m%d") + "&limit=1000"
    daily = fetcher(daily_url)
    league = next((l for l in daily.get("leagues", []) if l.get("abbreviation") == "NBA"), None)
    if not league or not isinstance(daily.get("events"), list):
        raise ValueError("Jornada NBA inválida")
    season = league["season"]["year"]
    phase = int(league["season"].get("type", {}).get("type", 2))
    teams_payload = fetcher(BASE + "/teams?limit=100")
    rows = teams_payload["sports"][0]["leagues"][0]["teams"]
    team_ids = sorted({str(row["team"]["id"]) for row in rows})
    if len(team_ids) != 30:
        raise ValueError("Listado NBA sin los 30 equipos")

    def schedule(pair):
        team_id, stype = pair
        url = f"{BASE}/teams/{team_id}/schedule?season={season}&seasontype={stype}"
        payload = fetcher(url)
        if payload.get("season", {}).get("year") != season or str(payload.get("team", {}).get("id")) != team_id:
            raise ValueError("Calendario de equipo o temporada incorrectos")
        if int(payload.get("season", {}).get("type", -1)) != stype or not isinstance(payload.get("events"), list):
            raise ValueError("Cobertura de competición NBA incorrecta")
        events = []
        for event in payload["events"]:
            if pending_opponent(event):
                continue
            game = normalize_event(event, stype)
            if team_id not in (game["homeTeam"]["id"], game["awayTeam"]["id"]):
                raise ValueError("Partido ajeno al equipo consultado")
            events.append(game)
        if not events and stype == 2:
            raise ValueError("Calendario regular vacío: cobertura sin verificar")
        return events

    phases = {2, phase}
    # Early regular-season fatigue can include preseason. Postseason also needs regular-season games.
    if phase == 1 or today.month == 10:
        phases.add(1)
    pairs = [(t, p) for p in sorted(phases) for t in team_ids]
    with ThreadPoolExecutor(max_workers=4) as pool:
        batches = list(pool.map(schedule, pairs))
    merged = {}
    for batch in batches:
        for game in batch:
            old = merged.get(game["id"])
            if old and (old["homeTeam"]["id"], old["awayTeam"]["id"], old["startTimeUTC"]) != (
                    game["homeTeam"]["id"], game["awayTeam"]["id"], game["startTimeUTC"]):
                raise ValueError("Los calendarios discrepan sobre un encuentro")
            # A newer completed result beats a not-yet-updated copy of the opponent schedule.
            if old is None or game["status"] == "final" or old["status"] != "final":
                merged[game["id"]] = game
    # Daily scores/status take precedence and cover games around Caracas midnight via the full schedules.
    unresolved=0
    for event in daily["events"]:
        if pending_opponent(event):
            unresolved+=1
            continue
        game = normalize_event(event, phase)
        merged[game["id"]] = game
    all_games = sorted(merged.values(), key=lambda g: (instant(g["startTimeUTC"]), g["id"]))
    games = [g for g in all_games if g["date"] == today.isoformat()]
    now = datetime.now(timezone.utc).isoformat()
    sources = {"calendar": {"status": "ok", "source": "ESPN", "url": daily_url,
                             "updated_at": now, "teams": len(team_ids), "season_games": len(all_games),
                             "season_types": sorted(phases)},
               "standings": {"status": "pending", "source": "ESPN", "url": STANDINGS},
               "injuries": {"status": "pending", "source": "ESPN", "url": BASE + "/injuries"},
               "official_injuries": {"status": "pending", "source": "NBA",
                                     "url": OFFICIAL_INDEX}}
    warnings = ([f"{unresolved} partido(s) con rival por definir en ESPN; no se incluyen hasta confirmarse."] if unresolved else [])
    standings, injuries = {}, {}
    for name, parser, url in (("standings", parse_standings, STANDINGS + f"?season={season}"),
                              ("injuries", parse_injuries, BASE + "/injuries")):
        try:
            raw = fetcher(url)
            parsed = parser(raw, season)
            sources[name].update(status="ok", url=url, updated_at=now, provider_timestamp=raw.get("timestamp"))
            if name == "standings":
                standings = parsed
            else:
                injuries = parsed
        except Exception as error:
            sources[name].update(status="error", error=str(error)[:200])
            warnings.append(f"{name}: no se pudo verificar la fuente")
    before = annotate_opponents(all_games)
    contexts = {}
    for game in games:
        contexts[game["id"]] = {**{side: team_context(game, game[side + "Team"]["id"], all_games, before, standings, injuries)
                                    for side in ("away", "home")},
                                 "head_to_head": head_to_head(game, all_games)}
    return {"schema_version": 1, "sport": "NBA", "date": today.isoformat(), "timezone": "America/Caracas",
            "updated_at": now, "season": {"year": season, "label": league["season"].get("displayName"), "type": phase},
            "sources": sources, "warnings": warnings, "games": games, "contexts": contexts}


def validate(document, today=None):
    if document.get("schema_version") != 1 or document.get("sport") != "NBA":
        raise ValueError("Documento NBA inválido")
    if today and document.get("date") != today.isoformat():
        raise ValueError("Documento NBA de otra fecha")
    instant(document["updated_at"])
    if not isinstance(document.get("games"), list) or not isinstance(document.get("contexts"), dict):
        raise ValueError("Jornada o contextos inválidos")
    ids = set()
    for game in document["games"]:
        if game["id"] in ids or game["date"] != document["date"]:
            raise ValueError("Partido repetido o de otra fecha")
        ids.add(game["id"])
        context = document["contexts"][game["id"]]
        # Contextos guardados antes de este campo no lo traen: la UI lo
        # muestra como «sin datos guardados» y la próxima captura lo llena.
        # Solo se valida cuando viene presente.
        meetings = context.get("head_to_head") or []
        if not isinstance(meetings, list):
            raise ValueError("Enfrentamiento directo de la temporada inválido")
        pair = {game["awayTeam"]["id"], game["homeTeam"]["id"]}
        for meeting in meetings:
            if (meeting.get("id") == game["id"] or meeting.get("season_type") != game["season_type"]
                    or {meeting.get("away", {}).get("id"), meeting.get("home", {}).get("id")} != pair
                    or instant(meeting["startTimeUTC"]) >= instant(game["startTimeUTC"])):
                raise ValueError("Enfrentamiento directo ajeno o posterior al corte")
            away_score, home_score = meeting["away"].get("score"), meeting["home"].get("score")
            if (not isinstance(away_score, int) or not isinstance(home_score, int) or away_score == home_score
                    or meeting.get("winner_id") != (meeting["away"]["id"] if away_score > home_score
                                                     else meeting["home"]["id"])):
                raise ValueError("Marcador o ganador del enfrentamiento directo inválido")
        for side in ("away", "home"):
            c = context[side]
            if c["team_id"] != game[side + "Team"]["id"] or c["cutoff"] != game["startTimeUTC"]:
                raise ValueError("Contexto de equipo incorrecto")
            injury = c.get("official_availability")
            if injury is not None:
                if (not OFFICIAL_FILE.fullmatch(injury["url"])
                        or instant(injury["published_at"]) >= instant(c["cutoff"])
                        or injury["state"] not in {"unknown", "clear", "not_submitted", "reported"}
                        or (injury["state"] == "reported") != bool(injury["players"])):
                    raise ValueError("Reporte de lesiones NBA inválido o posterior al corte")
                if any(not p["player"] or p["status"] not in {"Available", "Out", "Doubtful", "Probable", "Questionable"}
                       for p in injury["players"]):
                    raise ValueError("Estado de disponibilidad oficial inválido")
            for window in c["windows"].values():
                if window["wins"] + window["losses"] != window["n"]:
                    raise ValueError("Muestra NBA inconsistente")
            if any(instant(g["startTimeUTC"]) >= instant(c["cutoff"]) for g in c["last_five"]):
                raise ValueError("Resultados posteriores al corte prepartido")
    return document


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", type=date.fromisoformat)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "data/nba")
    parser.add_argument("--validate", type=Path)
    args = parser.parse_args()
    today = args.date or datetime.now(CARACAS).date()
    if args.validate:
        document = validate(json.loads(args.validate.read_text()), today)
        print(f"NBA: {len(document['games'])} encuentros, cobertura y cortes verificados")
        return
    try:
        document = build(today)
        enrich(document, datetime.now(timezone.utc))
        document = validate(document, today)
        atomic_json(args.output_dir / "context.json", document)
        atomic_json(args.output_dir / "status.json", {"status": "partial" if document["warnings"] else "ok",
                    "attempted_at": datetime.now(timezone.utc).isoformat(), "date": today.isoformat(),
                    "warnings": document["warnings"]})
        print(f"NBA: {today} | {len(document['games'])} partidos | 30 equipos consultados")
        for warning in document["warnings"]:
            print("Aviso:", warning)
    except Exception as error:
        atomic_json(args.output_dir / "status.json", {"status": "error", "date": today.isoformat(),
                    "attempted_at": datetime.now(timezone.utc).isoformat(), "error": str(error)[:300]})
        raise SystemExit(f"NBA: se conserva el último contexto válido. {error}") from error


if __name__ == "__main__":
    main()
