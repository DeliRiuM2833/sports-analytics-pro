"""Inspección manual de ESPN/NHL. No vota titulares ni modifica datos de la app."""
import json
import os
import re
from datetime import date, datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "diagnostics/goalie-verification-sources.json"
UA = "SportsAnalyticsPro/1.0"
SKIP = {"odds", "pickcenter", "predictor", "winprobability", "betting", "bettingodds", "tickets", "ads", "videos"}
TERMS = ("goalie", "goalkeeper", "probable", "starter", "starting", "confirmed")


def stamp():
    return datetime.now(timezone.utc).isoformat()


def instant(value):
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("Fecha sin zona horaria")
    return parsed


def brief(value, depth=0):
    if depth > 5:
        return {"type": type(value).__name__}
    if isinstance(value, dict):
        return {str(k): brief(v, depth + 1) for k, v in list(value.items())[:35]
                if str(k).lower() not in SKIP}
    if isinstance(value, list):
        return {"length": len(value), "sample": [brief(v, depth + 1) for v in value[:3]]}
    if isinstance(value, str):
        # Evitar copiar artículos, descripciones largas o textos comerciales.
        return value if len(value) <= 180 else {"type": "string", "length": len(value)}
    return value


def goalie_fields(value):
    found = []
    def visit(item, path, depth):
        if depth > 12 or len(found) >= 80:
            return
        if isinstance(item, dict):
            for key, child in item.items():
                if key.lower() in SKIP:
                    continue
                here = f"{path}.{key}"
                if any(term in key.lower() for term in TERMS):
                    found.append({"path": here, "value": brief(child)})
                visit(child, here, depth + 1)
            if item.get("name") in ("goalies", "goaltenders", "goalkeepers"):
                found.append({"path": path, "value": brief(item)})
        elif isinstance(item, list):
            for index, child in enumerate(item[:100]):
                visit(child, f"{path}[{index}]", depth + 1)
    visit(value, "$", 0)
    return found


def fetch(url, kind="json"):
    result = {"url": url, "checked_at": stamp(), "status": "unavailable"}
    payload = None
    try:
        request = Request(url, headers={"User-Agent": UA, "Accept": "application/json" if kind == "json" else "text/html"})
        with urlopen(request, timeout=45) as response:
            raw = response.read(10_000_001)
            if len(raw) > 10_000_000:
                raise ValueError("Respuesta supera 10 MB")
            result.update(http_status=response.status, content_type=response.headers.get("Content-Type"),
                          checked_at=stamp(), final_url=response.geturl(),
                          last_modified=response.headers.get("Last-Modified"),
                          cache_age=response.headers.get("Age"))
            payload = json.loads(raw) if kind == "json" else raw.decode("utf-8", errors="replace")
        result["status"] = "readable"
        if isinstance(payload, dict):
            result["root_keys"] = list(payload)
            result["goalie_fields"] = goalie_fields(payload)
    except HTTPError as exc:
        result.update(http_status=exc.code, error=f"HTTP {exc.code}")
        exc.close()
    except (OSError, ValueError, TypeError) as exc:
        result["error"] = f"{type(exc).__name__}: {str(exc)[:180]}"
    return payload, result


class ArticleProbe(HTMLParser):
    def __init__(self):
        super().__init__()
        self.skip = 0
        self.parts, self.metadata = [], {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ("script", "style"):
            self.skip += 1
        if tag == "meta":
            key = attrs.get("property") or attrs.get("name")
            if key in ("og:title", "article:published_time", "article:modified_time", "date", "datePublished", "dateModified"):
                self.metadata[key] = attrs.get("content")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip = max(0, self.skip - 1)

    def handle_data(self, value):
        if not self.skip:
            self.parts.append(value)


def espn_event(event, checked_at):
    comps = event.get("competitions", [])
    result = {"id": event.get("id"), "name": event.get("name"), "date": event.get("date"),
              "game_status": brief(event.get("status")), "teams": []}
    try:
        result["observed_before_start"] = instant(checked_at) < instant(event["date"])
    except (ValueError, TypeError, KeyError):
        result["observed_before_start"] = None
    for comp in comps:
        for team in comp.get("competitors", []):
            result["teams"].append({
                "home_away": team.get("homeAway"), "provider_team_id": team.get("team", {}).get("id"),
                "abbrev": team.get("team", {}).get("abbreviation"),
                "name": team.get("team", {}).get("displayName"),
                "competitor_keys": list(team), "probables": brief(team.get("probables")),
            })
    return result


def print_source(name, result):
    print(f"\n{name}: {result['status']} | HTTP {result.get('http_status', 'sin respuesta')}", flush=True)
    print("URL:", result["url"], flush=True)
    if result.get("error"):
        print("::warning::" + name + ": " + result["error"], flush=True)
    if "observed_before_start" in result:
        print("Consulta anterior al inicio:", result["observed_before_start"], flush=True)
    for field in result.get("goalie_fields", [])[:8]:
        print(field["path"], "=", json.dumps(field["value"], ensure_ascii=False)[:450], flush=True)


def main():
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise SystemExit("Ejecutar esta comprobación desde GitHub Actions.")
    local_path = ROOT / "data/nhl/schedule.json"
    local = json.loads(local_path.read_text()) if local_path.exists() else {}
    day = date.fromisoformat(os.environ.get("PROBE_DATE", "").strip() or local.get("date") or
                            datetime.now(ZoneInfo("America/Caracas")).date().isoformat()).isoformat()
    report = {"checked_at": stamp(), "date": day, "diagnostic_only": True,
              "does_not_modify_application_data": True, "sources": {}}
    try:
        calendar, calendar_meta = fetch(f"https://api-web.nhle.com/v1/schedule/{day}")
        if not isinstance(calendar, dict) or not isinstance(calendar.get("gameWeek"), list):
            if calendar_meta["status"] == "readable":
                calendar_meta.update(status="unexpected_schema", error="Falta gameWeek en la respuesta NHL")
            calendar = None
        report["sources"]["nhl_schedule"] = calendar_meta
        print_source("NHL calendario", calendar_meta)
        selected_day = next((item for item in (calendar or {}).get("gameWeek", []) if item.get("date") == day), None)
        games = selected_day.get("games", []) if selected_day else local.get("games", []) if local.get("date") == day else []
        report["calendar_origin"] = "nhl_response" if selected_day else "saved_schedule"
        preferred = os.environ.get("PROBE_GAME_ID", "").strip()
        if preferred and not re.fullmatch(r"\d{10}", preferred):
            raise ValueError("El identificador NHL debe tener 10 dígitos")
        explicit = next((game for game in games if str(game["id"]) == preferred), None) if preferred else None
        if preferred and explicit is None:
            raise ValueError("El partido indicado no pertenece a la fecha consultada")
        now = datetime.now(timezone.utc)
        phi = next((game for game in games if str(game["id"]) == "2026020295"), None)
        future = next((game for game in games if instant(game["startTimeUTC"]) > now), None)
        target = explicit or (phi if phi and instant(phi["startTimeUTC"]) > now else None) or future or phi or (games[0] if games else None)
        report["nhl_games"] = [{"id": str(g["id"]), "start": g["startTimeUTC"],
                                "away": g["awayTeam"]["abbrev"], "home": g["homeTeam"]["abbrev"]} for g in games]
        espn, espn_meta = fetch("https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/scoreboard?dates=" + day.replace("-", ""))
        if not isinstance(espn, dict) or not isinstance(espn.get("events"), list):
            if espn_meta["status"] == "readable":
                espn_meta.update(status="unexpected_schema", error="Falta events en la respuesta ESPN")
            espn = None
        report["sources"]["espn_scoreboard"] = espn_meta
        events = (espn or {}).get("events", [])
        report["espn_events"] = [espn_event(event, espn_meta["checked_at"]) for event in events]
        print_source("ESPN scoreboard", espn_meta)
        for event in report["espn_events"]:
            print(f"ESPN {event['id']} | {event['name']} | {event['date']} | prepartido={event['observed_before_start']}", flush=True)
            for team in event["teams"]:
                print(f"  {team['abbrev']} | probables=" + json.dumps(team["probables"], ensure_ascii=False)[:900], flush=True)
        if target:
            gid = str(target["id"])
            report["target"] = {"game_id": gid, "start": target["startTimeUTC"],
                                "away": target["awayTeam"]["abbrev"], "home": target["homeTeam"]["abbrev"]}
            print("\nPartido NHL elegido:", report["target"], flush=True)
            for route in ("landing", "boxscore"):
                payload, meta = fetch(f"https://api-web.nhle.com/v1/gamecenter/{gid}/{route}")
                meta["observed_before_start"] = instant(meta["checked_at"]) < instant(target["startTimeUTC"])
                report["sources"]["nhl_" + route] = meta
                print_source("NHL " + route, meta)
            # Los IDs ESPN y NHL son distintos: buscar por fecha, equipos y hora.
            matching = []
            for event in events:
                for comp in event.get("competitions", []):
                    teams = {t.get("homeAway"): t.get("team", {}).get("abbreviation") for t in comp.get("competitors", [])}
                    if (teams.get("away") == target["awayTeam"]["abbrev"] and teams.get("home") == target["homeTeam"]["abbrev"]
                            and instant(event["date"]) == instant(target["startTimeUTC"])):
                        matching.append(event)
            if len(matching) == 1 and re.fullmatch(r"\d+", str(matching[0].get("id"))):
                eid = str(matching[0]["id"])
                payload, meta = fetch(f"https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/summary?event={eid}")
                meta["event_id"] = eid
                meta["observed_before_start"] = instant(meta["checked_at"]) < instant(target["startTimeUTC"])
                report["sources"]["espn_summary"] = meta
                print_source("ESPN summary", meta)
            else:
                report["espn_target_matching"] = f"Coincidencias exactas: {len(matching)}; no se adivina el ID"
                print(report["espn_target_matching"], flush=True)
            season = str(target.get("season") or gid[:4] + str(int(gid[:4]) + 1))
            article_url = f"https://www.nhl.com/news/nhl-lineup-projections-{season[:4]}-{season[-2:]}-season"
            html, meta = fetch(article_url, "html")
            if isinstance(html, str):
                parser = ArticleProbe(); parser.feed(html)
                body = " ".join(" ".join(parser.parts).split()).lower()
                meta["article_metadata"] = parser.metadata
                meta["contains_projected_lineup"] = "projected lineup" in body
                meta["term_counts"] = {term: body.count(term) for term in ("projected", "confirmed", "will start")}
                meta["automatic_confirmation_inferred"] = False
            report["sources"]["nhl_lineups_article"] = meta
            print_source("NHL artículo de alineaciones", meta)
            print("Metadatos del artículo:", meta.get("article_metadata"), flush=True)
            print("Contiene listas proyectadas:", meta.get("contains_projected_lineup"), flush=True)
        dfo_path = ROOT / "data/nhl/goalie_starters.json"
        if dfo_path.exists():
            saved = json.loads(dfo_path.read_text())
            if saved.get("date") == day:
                report["saved_dailyfaceoff"] = saved
        report["status"] = "readable_sources" if all(s["status"] == "readable" for s in report["sources"].values()) else "partial_access"
        print("\nResultado del acceso:", report["status"], flush=True)
        print("Esto verifica campos y acceso; no confirma titulares ni cuenta votos.", flush=True)
    finally:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        print("Informe guardado:", OUT.relative_to(ROOT), flush=True)


if __name__ == "__main__":
    main()
