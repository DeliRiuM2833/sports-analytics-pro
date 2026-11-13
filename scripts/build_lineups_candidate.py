"""Genera candidatos y un informe; ejecución exclusivamente manual desde Actions."""
import json
import os
from pathlib import Path
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from html.parser import HTMLParser

import probe_player_sources as probe
from lineup_data import (build_document, combine_team, dfo_observation, espn_observation,
                         instant, nhl_observation, registry)

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "diagnostics/lineups-b5"


def read(path, default=None):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def article_date(html):
    # Lee fechas de la estructura publicada; no se usa la hora de descarga como publicación.
    class StructuredScripts(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.scripts, self.parts, self.capture = [], [], False

        def handle_starttag(self, tag, attrs):
            if tag == "script" and dict(attrs).get("type", "").lower() == "application/ld+json":
                self.capture, self.parts = True, []

        def handle_data(self, text):
            if self.capture:
                self.parts.append(text)

        def handle_endtag(self, tag):
            if tag == "script" and self.capture:
                self.scripts.append("".join(self.parts))
                self.capture = False

    parser = StructuredScripts()
    parser.feed(html)
    dates = []
    for raw in parser.scripts:
        try:
            value = json.loads(raw)
        except ValueError:
            continue
        def walk(node):
            if isinstance(node, dict):
                kind = node.get("@type")
                if (isinstance(kind, str) and kind in {"NewsArticle", "Article"}) or (isinstance(kind, list) and any(x in {"NewsArticle", "Article"} for x in kind if isinstance(x, str))):
                    date = node.get("dateModified") or node.get("datePublished")
                    if date:
                        dates.append(date)
                for child in node.values():
                    walk(child)
            elif isinstance(node, list):
                for child in node:
                    walk(child)
        walk(value)
    valid = []
    for date in dates:
        try:
            valid.append((instant(date), date))
        except (ValueError, TypeError):
            continue
    return max(valid)[1] if valid else None


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    evidence_dir = OUT / "sources"
    evidence_dir.mkdir(exist_ok=True)
    probe.OUT = evidence_dir
    schedule = read(ROOT / "data/nhl/schedule.json")
    if not isinstance(schedule, dict) or not isinstance(schedule.get("games"), list):
        raise ValueError("Calendario guardado inválido")
    started = datetime.now(timezone.utc)
    upcoming = [g for g in schedule["games"] if instant(g["startTimeUTC"]) > started]
    teams = {(g[side + "Team"]["abbrev"], str(g["season"])): g[side + "Team"]
             for g in upcoming for side in ("away", "home")}
    metas, jobs = {}, []
    with ThreadPoolExecutor(max_workers=4) as pool:
        if upcoming:
            jobs.append(pool.submit(probe.fetch_source, "espn_injuries",
                                    "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/injuries"))
            for season in {str(g["season"]) for g in upcoming}:
                jobs.append(pool.submit(probe.fetch_source, "nhl_article_" + season,
                                        f"https://www.nhl.com/news/nhl-lineup-projections-{season[:4]}-{season[-2:]}-season", "html"))
        for team, season in teams:
            key = team + "_" + season
            jobs.append(pool.submit(probe.fetch_source, "roster_" + key,
                                    f"https://api-web.nhle.com/v1/roster/{team}/{season}"))
            if team in probe.SLUGS:
                jobs.append(pool.submit(probe.fetch_source, "dfo_" + key,
                                        f"https://www.dailyfaceoff.com/teams/{probe.SLUGS[team]}/line-combinations", "html"))
        for game in upcoming:
            gid = str(game["id"])
            jobs.append(pool.submit(probe.fetch_source, "nhl_boxscore_" + gid,
                                    f"https://api-web.nhle.com/v1/gamecenter/{gid}/boxscore"))
        for job in jobs:
            name, meta = job.result()
            metas[name] = meta
            print(f"{name}: {meta['status']}", flush=True)
    if upcoming and not metas.get("espn_injuries", {}).get("status", "").startswith("json_received"):
        name, meta = probe.fetch_source("espn_injuries_fallback",
                                       "https://site.web.api.espn.com/apis/site/v2/sports/hockey/nhl/injuries?region=us&lang=en&contentorigin=espn&limit=1000")
        metas["espn_injuries"] = meta
        espn = read(evidence_dir / "espn_injuries_fallback.json", {})
    else:
        espn = read(evidence_dir / "espn_injuries.json", {})
    espn_games = {}
    for game in upcoming:
        event_dir = evidence_dir / "events" / str(game["id"])
        event_dir.mkdir(parents=True, exist_ok=True)
        probe.OUT = event_dir
        espn_games[str(game["id"])] = probe.inspect_espn_game(game, schedule["date"])
    probe.OUT = evidence_dir
    finished = datetime.now(timezone.utc)
    built, issues = {}, []
    for game in upcoming:
        gid, start, season = str(game["id"]), instant(game["startTimeUTC"]), str(game["season"])
        if start <= finished:
            continue
        built[gid] = {}
        article_key = "nhl_article_" + season
        article_path = evidence_dir / (article_key + "-text.txt")
        article = article_path.read_text(encoding="utf-8") if article_path.exists() else ""
        article_html = evidence_dir / (article_key + ".html")
        article_meta = dict(metas.get(article_key, {}))
        article_meta["reported_at"] = article_date(article_html.read_text(encoding="utf-8")) if article_html.exists() else None
        for side, other in (("away", "home"), ("home", "away")):
            team, opponent = game[side + "Team"], game[other + "Team"]
            key = team["abbrev"] + "_" + season
            try:
                roster_meta = metas.get("roster_" + key, {})
                if not roster_meta.get("status", "").startswith("json_received"):
                    raise ValueError("Plantilla NHL no disponible")
                players = registry(read(evidence_dir / ("roster_" + key + ".json"), {}))
                observations = [
                    dfo_observation(read(evidence_dir / ("dfo_" + key + "-next-data.json"), {}),
                                    metas.get("dfo_" + key, {}), team, players, finished, start),
                    nhl_observation(article, article_meta, team, opponent, players, finished, start),
                    espn_observation(espn, metas.get("espn_injuries", {}), team, players, finished, start),
                ]
                combined = combine_team(team, players, observations)
                combined["roster_source"] = roster_meta
                combined["espn_game_source"] = espn_games.get(gid, {})
                combined["nhl_boxscore_source"] = metas.get("nhl_boxscore_" + gid, {})
                combined["pregame_announcement_note"] = "Las muestras verificadas de ESPN y boxscore NHL no contienen anuncios explícitos de alineación. No se infieren de estadísticas o plantilla."
                built[gid][side] = combined
            except (ValueError, TypeError, KeyError) as error:
                issues.append({"game_id": gid, "side": side, "error": str(error)})
    previous = read(ROOT / "data/nhl/lineups.json")
    result = build_document(schedule, built, previous, finished)
    result["build_issues"] = issues
    probe.OUT = OUT
    probe.save("lineups-candidate.json", result)
    rows = []
    for game in schedule["games"]:
        pair = result["games"][str(game["id"]) ]
        for side in ("away", "home"):
            team = pair.get(side, {})
            rows.append({"game_id": pair["game_id"], "team": game[side + "Team"]["abbrev"],
                         "snapshot_status": pair["status"], "lineup_status": team.get("lineup_status", "no_snapshot"),
                         "sources_observed": [s["provider"] for s in team.get("sources", []) if s["status"] == "observed"],
                         "unmatched_names": sorted({p["name"] for s in team.get("sources", []) for people in s.get("groups", {}).values()
                                                    for p in people if p["identity_status"] != "matched"}),
                         "injury_discrepancies": [p["name"] for p in team.get("injuries", []) if p["status"] == "disputed"]})
    probe.save("validation.json", {"structural_coverage_complete": result["structural_coverage_complete"], "issues": issues, "teams": rows})
    summary = ["# Alineaciones y bajas NHL: datos candidatos", "",
               "Este paso genera evidencia y candidatos. La página y las actualizaciones automáticas siguen sin cambios.", "",
               "| Partido | Equipo | Alineación | Fuentes observadas |", "| --- | --- | --- | --- |"]
    for row in rows:
        summary.append(f"| {row['game_id']} | {row['team']} | {row['lineup_status']} | {', '.join(row['sources_observed']) or 'Sin captura'} |")
        print(json.dumps(row, ensure_ascii=False), flush=True)
    summary.append("\nLas discrepancias y los nombres sin identidad resuelta permanecen visibles en el artefacto.")
    text = "\n".join(summary) + "\n"
    (OUT / "summary.md").write_text(text, encoding="utf-8")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as stream:
            stream.write(text)
    if issues:
        raise SystemExit("No se pudieron preparar todos los equipos; revisar validation.json")


if __name__ == "__main__":
    main()
