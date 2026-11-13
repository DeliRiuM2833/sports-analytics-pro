"""Inspección manual de fuentes de jugadores. No escribe datos de producción."""

import csv
import io
import json
import os
import re
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from moneypuck_download import open_moneypuck

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "diagnostics/player-sources"
UA = "SportsAnalyticsPro/1.0"
MAX_BYTES = 12_000_000
SKIP_FIELDS = {"odds", "pickcenter", "predictor", "winprobability", "betting", "bettingodds", "tickets", "ads", "videos"}
ESPN_ABBREVIATIONS = {"LAK": "LA", "NJD": "NJ", "SJS": "SJ", "TBL": "TB"}
SLUGS = {
    "ANA": "anaheim-ducks", "BOS": "boston-bruins", "BUF": "buffalo-sabres",
    "CAR": "carolina-hurricanes", "CBJ": "columbus-blue-jackets",
    "CGY": "calgary-flames", "CHI": "chicago-blackhawks",
    "COL": "colorado-avalanche", "DAL": "dallas-stars",
    "DET": "detroit-red-wings", "EDM": "edmonton-oilers",
    "FLA": "florida-panthers", "LAK": "los-angeles-kings",
    "MIN": "minnesota-wild", "MTL": "montreal-canadiens",
    "NJD": "new-jersey-devils", "NSH": "nashville-predators",
    "NYI": "new-york-islanders", "NYR": "new-york-rangers",
    "OTT": "ottawa-senators", "PHI": "philadelphia-flyers",
    "PIT": "pittsburgh-penguins", "SEA": "seattle-kraken",
    "SJS": "san-jose-sharks", "STL": "st-louis-blues",
    "TBL": "tampa-bay-lightning", "TOR": "toronto-maple-leafs",
    "UTA": "utah-mammoth", "VAN": "vancouver-canucks",
    "VGK": "vegas-golden-knights", "WPG": "winnipeg-jets",
    "WSH": "washington-capitals",
}


def stamp():
    return datetime.now(timezone.utc).isoformat()


def sports_fields(value):
    if isinstance(value, dict):
        return {key: sports_fields(child) for key, child in value.items() if key.lower() not in SKIP_FIELDS}
    if isinstance(value, list):
        return [sports_fields(child) for child in value]
    return value


def archive_identifier_fields(category, columns):
    if category not in {"skaters", "lines"}:
        raise ValueError("Categoría MoneyPuck no admitida")
    subject = "playerId" if category == "skaters" else "lineId"
    required = {"gameId", "gameDate", "playerTeam", "situation", subject}
    missing = required - set(columns)
    if missing:
        raise ValueError("Faltan columnas identificadoras: " + ", ".join(sorted(missing)))
    return {"team": "playerTeam", "subject": subject}


def missing_nhl_fields(name, entries):
    fields = {
        "nhl_skater_summary": {"playerId", "gameId", "gameDate", "teamAbbrev", "gamesPlayed",
                               "goals", "assists", "points", "shots", "timeOnIcePerGame"},
        "nhl_skater_timeonice": {"playerId", "gameId", "gameDate", "teamAbbrev", "gamesPlayed", "timeOnIce",
                                 "evTimeOnIce", "ppTimeOnIce", "shTimeOnIce"},
    }.get(name, set())
    if not entries:
        return sorted(fields)
    return sorted(set().union(*(fields - set(row) for row in entries)))


def joined_time_samples(summary_rows, time_rows):
    """Contrasta apariciones; EV no equivale exclusivamente a 5v5."""
    def key(row):
        return (str(row.get("playerId")), str(row.get("gameId")), row.get("teamAbbrev"))
    def index(rows):
        result = {}
        for row in rows:
            identity = key(row)
            if identity in result:
                raise ValueError("Aparición NHL duplicada en la muestra")
            result[identity] = row
        return result
    summaries, times = index(summary_rows), index(time_rows)
    checks = []
    for identity in sorted(set(summaries) & set(times)):
        summary, timed = summaries[identity], times[identity]
        if summary.get("gamesPlayed") != 1 or timed.get("gamesPlayed") != 1:
            raise ValueError("No se puede comparar un promedio con un total sin una sola aparición")
        average, total = summary.get("timeOnIcePerGame"), timed.get("timeOnIce")
        if any(isinstance(x, bool) or not isinstance(x, (int, float)) for x in (average, total)):
            raise ValueError("Falta tiempo NHL numérico; no se sustituye por cero")
        checks.append({"player_id": identity[0], "game_id": identity[1], "team": identity[2],
                       "summary_seconds_per_game": average, "timeonice_seconds": total,
                       "matches": abs(average - total) < 0.01})
    return {"matched_appearances": checks, "summary_sample_count": len(summary_rows),
            "time_sample_count": len(time_rows),
            "status": "compared" if checks else "no_shared_appearance_in_sample",
            "note": "La unión usa jugador, partido y equipo; no el orden de las filas. EV no es 5v5."}


def dictionary_tables(text):
    rows = list(csv.reader(io.StringIO(text)))
    columns, terms, section = [], [], None
    for row in rows:
        if len(row) < 2:
            continue
        name, description = row[0].strip(), row[1].strip()
        if name == "General Terms" and description == "Description":
            section = terms
        elif name == "Column Name" and description == "Description":
            section = columns
        elif section is not None and name and description:
            section.append({"name": name, "description": description})
    if not columns:
        raise ValueError("No se encontró la tabla Column Name / Description")
    return columns, terms


def save(name, value):
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_text(
        json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.next_data = []
        self.text = []
        self.capture = False
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in {"script", "style"}:
            self.skip += 1
        if tag == "script" and attrs.get("id") == "__NEXT_DATA__":
            self.capture = True

    def handle_endtag(self, tag):
        if tag == "script":
            self.capture = False
        if tag in {"script", "style"}:
            self.skip = max(0, self.skip - 1)

    def handle_data(self, data):
        if self.capture:
            self.next_data.append(data)
        elif not self.skip and data.strip():
            self.text.append(" ".join(data.split()))


def paths(value, prefix="", depth=0):
    """Rutas de campos sobre una muestra, sin asumir su definición."""
    found = []
    if depth > 7:
        return found
    if isinstance(value, dict):
        for key, item in value.items():
            path = f"{prefix}.{key}" if prefix else str(key)
            found.append(path)
            found.extend(paths(item, path, depth + 1))
    elif isinstance(value, list):
        for item in value[:2]:
            found.extend(paths(item, prefix + "[]", depth + 1))
    return sorted(set(found))[:1800]


def fetch_source(name, url, kind="json"):
    meta = {"url": url, "checked_at": stamp(), "status": "error"}
    try:
        accept = "text/html" if kind == "html" else "application/json"
        request = Request(url, headers={"User-Agent": UA, "Accept": accept})
        with urlopen(request, timeout=30) as response:
            raw = response.read(MAX_BYTES + 1)
            meta.update(http_status=response.status, final_url=response.geturl(),
                        content_type=response.headers.get("Content-Type"),
                        last_modified=response.headers.get("Last-Modified"),
                        checked_at=stamp(), bytes=len(raw))
        if len(raw) > MAX_BYTES:
            raise ValueError("Respuesta superior al límite de 12 MB")
        text = raw.decode("utf-8-sig")
        if kind == "html":
            page = Page()
            page.feed(text)
            visible = "\n".join(page.text)
            (OUT / f"{name}.html").write_text(text, encoding="utf-8")
            (OUT / f"{name}-text.txt").write_text(visible, encoding="utf-8")
            meta["visible_excerpt"] = visible[:18000]
            meta["next_data_found"] = bool(page.next_data)
            if page.next_data:
                data = json.loads("".join(page.next_data))
                save(f"{name}-next-data.json", data)
                meta["field_paths"] = paths(data)
            relevant = [line for line in page.text if re.search(
                r"updated|last game|source|confirm|project|powerplay|penalty kill|injur|scratched",
                line, re.I)]
            meta["published_labels"] = relevant[:100]
            meta["status"] = "html_received_requires_schema_review"
        elif kind == "csv":
            columns, terms = dictionary_tables(text)
            meta["columns"] = ["Column Name", "Description"]
            meta["rows"] = len(columns)
            meta["general_terms"] = terms
            meta["relevant_rows"] = [row for row in columns if re.search(
                r"assist|xgoal|shotattempt|ongoal|icetime|off.?ice|on.?ice|playerid|gameid",
                row["name"] + " " + row["description"], re.I)][:180]
            (OUT / f"{name}.csv").write_text(text, encoding="utf-8")
            meta["status"] = "csv_received_requires_definition_review"
        else:
            data = json.loads(text)
            if not isinstance(data, (dict, list)):
                raise ValueError("La raíz JSON no es un objeto ni una lista")
            data = sports_fields(data)
            save(f"{name}.json", data)
            meta["root_fields"] = list(data) if isinstance(data, dict) else ["array"]
            meta["field_paths"] = paths(data)
            if isinstance(data, dict):
                meta["declared_total"] = data.get("total")
                if isinstance(data.get("data"), list):
                    meta["sample_rows"] = data["data"][:6]
            if name.startswith("nhl_roster_"):
                entries = (data.get("forwards", []) + data.get("defensemen", [])) if isinstance(data, dict) else []
                meta["skater_sample_count"] = len(entries)
                meta["roster_identifiers_present"] = bool(entries) and all(
                    isinstance(row, dict) and str(row.get("id", "")).isdigit() for row in entries)
            if name in {"nhl_skater_summary", "nhl_skater_timeonice"}:
                entries = data.get("data", []) if isinstance(data, dict) else []
                meta["missing_core_fields"] = missing_nhl_fields(name, entries)
            meta["status"] = "json_received_requires_schema_review"
    except HTTPError as error:
        meta.update(http_status=error.code, error=f"HTTP {error.code}")
        error.close()
    except (OSError, ValueError, TypeError, UnicodeError) as error:
        meta["error"] = f"{type(error).__name__}: {str(error)[:240]}"
    return name, meta


def inspect_espn_game(game, day):
    """ESPN y NHL usan IDs distintos; nunca se deduce uno a partir del otro."""
    name, meta = fetch_source(
        "espn_scoreboard", "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/scoreboard?dates=" + day.replace("-", ""))
    results = {name: meta}
    path = OUT / "espn_scoreboard.json"
    if not meta["status"].startswith("json_received"):
        results["espn_game_summary"] = {"status": "not_requested_scoreboard_unavailable"}
        return results
    payload = json.loads(path.read_text(encoding="utf-8"))
    expected = {
        side: ESPN_ABBREVIATIONS.get(game[side + "Team"]["abbrev"], game[side + "Team"]["abbrev"])
        for side in ("away", "home")
    }
    start = datetime.fromisoformat(game["startTimeUTC"].replace("Z", "+00:00"))
    matches = set()
    for event in payload.get("events", []):
        for competition in event.get("competitions", []):
            teams = {row.get("homeAway"): row.get("team", {}).get("abbreviation")
                     for row in competition.get("competitors", [])}
            try:
                when = datetime.fromisoformat(str(competition.get("date") or event.get("date")).replace("Z", "+00:00"))
            except ValueError:
                continue
            if all(teams.get(side) == expected[side] for side in expected) and when == start:
                event_id = str(event.get("id", ""))
                if event_id.isdigit():
                    matches.add(event_id)
    if len(matches) != 1:
        results["espn_game_summary"] = {
            "status": "not_requested_event_unmatched_or_ambiguous", "candidate_event_ids": sorted(matches),
            "expected_teams": expected, "expected_start": game["startTimeUTC"],
        }
        return results
    event_id = next(iter(matches))
    name, meta = fetch_source(
        "espn_game_summary", "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/summary?event=" + event_id)
    meta.update(espn_event_id=event_id, nhl_game_id=str(game["id"]),
                identity_match="away_home_and_exact_start_time")
    results[name] = meta
    return results


def inspect_archive(category, year, team, cutoff, game_type=2):
    name = f"moneypuck_{category}"
    url = f"https://peter-tanner.com/moneypuck/downloads/seasonPlayersSummary/{category}/{year}.zip"
    meta = {"url": url, "checked_at": stamp(), "status": "error",
            "sample_only": True, "coverage_verified": False}
    try:
        request = Request(url, headers={"User-Agent": UA, "Accept": "application/zip"})
        with open_moneypuck(request, timeout=75) as response:
            raw = response.read(40_000_001)
            meta.update(final_url=response.geturl(), http_status=response.status,
                        last_modified=response.headers.get("Last-Modified"), checked_at=stamp())
        if len(raw) > 40_000_000:
            raise ValueError("El ZIP supera 40 MB; revisar otro método de lectura")
        examples = []
        situations = {"5on5"} if category == "lines" else {"all", "5on5", "5on4", "4on5"}
        seen_situations, anchor = set(), None
        scanned = 0
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            meta["members"] = [x.filename for x in archive.infolist()][:20]
            candidates = [x for x in archive.infolist() if x.filename.lower().endswith(".csv")]
            if len(candidates) != 1:
                raise ValueError("Se esperaba un único CSV en el ZIP")
            member = candidates[0]
            if member.file_size > 400_000_000:
                raise ValueError("El CSV supera 400 MB")
            with archive.open(member) as stream:
                reader = csv.DictReader(io.TextIOWrapper(stream, encoding="utf-8-sig"))
                meta["columns"] = reader.fieldnames or []
                expected = {"gameId", "gameDate", "playerTeam", "situation",
                            "playerId" if category == "skaters" else "lineId"}
                meta["missing_identifier_columns"] = sorted(expected - set(meta["columns"]))
                fields = archive_identifier_fields(category, meta["columns"])
                meta["identifier_fields"] = fields
                for row in reader:
                    scanned += 1
                    day = str(row.get("gameDate", "")).replace("-", "")
                    situation = row.get("situation")
                    gid = str(row.get("gameId", ""))
                    if (row.get(fields["team"]) != team or
                        not (len(day) == 8 and day.isdigit() and day < cutoff) or
                        not (gid.isdigit() and len(gid) == 10 and gid.startswith(str(year) + f"{game_type:02d}"))):
                        continue
                    subject = str(row.get(fields["subject"], ""))
                    if not subject.isdigit() or situation not in situations:
                        continue
                    if anchor is None:
                        anchor = (subject, gid)
                    if (subject, gid) != anchor:
                        continue
                    if situation in situations and situation not in seen_situations:
                        examples.append(row)
                        seen_situations.add(situation)
                    if seen_situations == situations:
                        break
        meta.update(status="csv_received_requires_definition_review", examples=examples,
                    sample_situations=sorted(seen_situations), scanned_rows=scanned,
                    missing_sample_situations=sorted(situations - seen_situations),
                    sample_subject_id=anchor[0] if anchor else None,
                    sample_game_id=anchor[1] if anchor else None)
        meta["optional_assist_fields"] = [key for key in meta["columns"] if "assist" in key.lower()]
        meta["definition_policy"] = "Los nombres de columnas no verifican por sí solos la definición de xA."
        if not examples:
            meta["status"] = "no_matching_pregame_sample"
        save(f"{name}-sample.json", meta)
    except HTTPError as error:
        meta.update(http_status=error.code, error=f"HTTP {error.code}")
        error.close()
    except (OSError, ValueError, KeyError, zipfile.BadZipFile, UnicodeError) as error:
        meta["error"] = f"{type(error).__name__}: {str(error)[:240]}"
    return name, meta


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    schedule = json.loads((ROOT / "data/nhl/schedule.json").read_text(encoding="utf-8"))
    games = schedule.get("games", [])
    game_id = os.environ.get("PLAYER_PROBE_GAME_ID", "").strip()
    if game_id and not game_id.isdigit():
        raise ValueError("El identificador debe contener solo dígitos")
    game = next((g for g in games if str(g["id"]) == game_id), None) if game_id else next(iter(games), None)
    if game is None:
        raise ValueError("El partido indicado no está en el calendario guardado, o la jornada está vacía")
    season, phase = int(game["season"]), int(game["gameType"])
    start = datetime.fromisoformat(game["startTimeUTC"].replace("Z", "+00:00"))
    cutoff = start.astimezone(ZoneInfo("America/New_York")).strftime("%Y%m%d")
    away = game["awayTeam"]
    if not re.fullmatch(r"[A-Z]{2,3}", away["abbrev"]):
        raise ValueError("Abreviatura NHL inválida")
    report = {
        "schema_version": 1, "checked_at": stamp(), "mode": "manual_read_only_diagnostic",
        "lineup_and_injury_providers": ["ESPN", "NHL", "Daily Faceoff"],
        "sample_only": True, "coverage_verified": False, "schedule_date": schedule["date"],
        "schedule_updated_at": schedule["updated_at"], "target": game,
        "observed_before_start": datetime.now(timezone.utc) < start,
        "notes": [
            "No modifica data/nhl, la interfaz ni los workflows automáticos existentes.",
            "Las muestras NHL no equivalen a una descarga paginada completa.",
            "Las situaciones de cada muestra MoneyPuck corresponden al mismo jugador o línea y al mismo partido previo.",
            "No se infieren confirmaciones ni roles por orden de plantilla o por minutos.",
            "Se contrastan alineaciones y lesiones entre ESPN, NHL y Daily Faceoff por separado.",
            "Plantilla, líneas del último partido y proyección no equivalen a confirmación del partido objetivo.",
            "No figurar en un listado de lesiones no confirma disponibilidad médica.",
            "Se conservarán origen, fecha publicada y consulta; las republicaciones no son evidencia independiente.",
            "Los datos actuales publicados no se usarán para reconstruir capturas prepartido pasadas.",
            "Sin alta de estadísticas de producción; Estado/Vigencia se añadirá al integrarlas.",
        ], "sources": {},
    }
    jobs = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        espn_job = pool.submit(inspect_espn_game, game, schedule["date"])
        for route in ("landing", "boxscore"):
            jobs.append(pool.submit(fetch_source, f"nhl_game_{route}",
                                    f"https://api-web.nhle.com/v1/gamecenter/{game['id']}/{route}"))
        year = str(season)[:4]
        next_year = str(season)[-2:]
        jobs.append(pool.submit(fetch_source, "nhl_lineup_projection_article",
                                f"https://www.nhl.com/news/nhl-lineup-projections-{year}-{next_year}-season", "html"))
        for side in ("away", "home"):
            team = game[side + "Team"]["abbrev"]
            jobs.append(pool.submit(fetch_source, f"nhl_roster_{side}",
                                    f"https://api-web.nhle.com/v1/roster/{team}/{season}"))
            slug = SLUGS.get(team)
            if slug:
                jobs.append(pool.submit(fetch_source, f"dailyfaceoff_{side}",
                                        f"https://www.dailyfaceoff.com/teams/{slug}/line-combinations", "html"))
        for endpoint in ("summary", "timeonice", "realtime", "powerplay", "penaltykill"):
            query = urlencode({
                "isAggregate": "false", "isGame": "true", "start": 0, "limit": 6,
                "cayenneExp": f"seasonId={season} and gameTypeId={phase} and teamId={int(away['id'])}",
                "sort": json.dumps([{"property": "gameId", "direction": "DESC"},
                                    {"property": "playerId", "direction": "ASC"}]),
            })
            jobs.append(pool.submit(fetch_source, f"nhl_skater_{endpoint}",
                                    "https://api.nhle.com/stats/rest/en/skater/" + endpoint + "?" + query))
        jobs.append(pool.submit(fetch_source, "espn_injuries_site",
                                "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/injuries"))
        jobs.append(pool.submit(fetch_source, "espn_injuries_web",
                                "https://site.web.api.espn.com/apis/site/v2/sports/hockey/nhl/injuries?region=us&lang=en&contentorigin=espn&limit=1000"))
        jobs.append(pool.submit(fetch_source, "moneypuck_dictionary",
                                "https://peter-tanner.com/moneypuck/downloads/MoneyPuckDataDictionaryForPlayers.csv", "csv"))
        for category in ("skaters", "lines"):
            jobs.append(pool.submit(inspect_archive, category, str(season)[:4], away["abbrev"], cutoff, phase))
        for job in jobs:
            name, meta = job.result()
            report["sources"][name] = meta
            print(f"{name}: {meta['status']} | HTTP {meta.get('http_status', '—')}", flush=True)
            if meta.get("error"):
                print(f"::warning::{name}: {meta['error']}", flush=True)
        for name, meta in espn_job.result().items():
            report["sources"][name] = meta
            print(f"{name}: {meta['status']} | HTTP {meta.get('http_status', '—')}", flush=True)
            if meta.get("error"):
                print(f"::warning::{name}: {meta['error']}", flush=True)
    core = ("nhl_roster_away", "nhl_skater_summary", "nhl_skater_timeonice", "moneypuck_skaters")
    report["core_http_access_ok"] = all(report["sources"][name].get("http_status") == 200 for name in core)
    report["core_schema_ok"] = all(
        report["sources"][name]["status"].startswith(("json_received", "csv_received")) for name in core)
    report["core_schema_ok"] = bool(
        report["core_schema_ok"]
        and report["sources"]["nhl_roster_away"].get("roster_identifiers_present")
        and report["sources"]["nhl_skater_summary"].get("sample_rows")
        and report["sources"]["nhl_skater_timeonice"].get("sample_rows")
        and not report["sources"]["nhl_skater_summary"].get("missing_core_fields")
        and not report["sources"]["nhl_skater_timeonice"].get("missing_core_fields"))
    try:
        report["nhl_time_comparison"] = joined_time_samples(
            report["sources"]["nhl_skater_summary"].get("sample_rows", []),
            report["sources"]["nhl_skater_timeonice"].get("sample_rows", []))
        if any(not row["matches"] for row in report["nhl_time_comparison"]["matched_appearances"]):
            report["core_schema_ok"] = False
    except (ValueError, TypeError) as error:
        report["nhl_time_comparison"] = {"status": "error", "error": str(error)}
        report["core_schema_ok"] = False
    report["core_access_ok"] = report["core_http_access_ok"]
    report["status"] = "diagnostic_completed_requires_review"
    save("report.json", report)
    lines = ["# Fuentes de jugadores: diagnóstico manual", "",
             "Acceso y campos de muestra; no valida todavía estadísticas ni alineaciones.", "",
             "| Fuente | Resultado | HTTP |", "| --- | --- | --- |"]
    for name, meta in report["sources"].items():
        lines.append(f"| {name} | {meta['status']} | {meta.get('http_status', '—')} |")
    lines += ["", "Descarga el artefacto `fuentes-jugadores-b5` para revisar respuestas y definiciones."]
    summary = "\n".join(lines) + "\n"
    (OUT / "summary.md").write_text(summary, encoding="utf-8")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as stream:
            stream.write(summary)
    print("Informe: diagnostics/player-sources/report.json", flush=True)
    print("Acceso HTTP básico:", report["core_http_access_ok"], "| Campos mínimos:", report["core_schema_ok"], flush=True)
    print("Definiciones, confirmaciones y cobertura completa: pendientes de revisión", flush=True)
    if not report["core_schema_ok"]:
        raise SystemExit("La muestra básica no cumple el formato esperado; revisar campos y respuestas en el artefacto")


if __name__ == "__main__":
    main()
