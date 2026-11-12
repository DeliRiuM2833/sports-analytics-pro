"""Prueba de navegador con datos sintéticos, ejecutada desde GitHub Actions."""
import copy
import json
import os
import sys
import threading
from datetime import datetime, timezone
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from goalie_consensus import observation, resolve, SOURCE_NAME
from goalie_danger import empty_bucket
from goalie_sources import index_moneypuck
from update_goalies import build, build_goalie
from playwright.sync_api import sync_playwright

OUTPUT = ROOT / "diagnostics/goalies-ui"
GAME_ID = "2026020293"
MAIN, BACKUP, HOME, EMPTY = "7000001", "7000002", "7000003", "7000004"
CLOCK = "2026-11-11T23:35:00Z"


def fixture():
    game = {"id": int(GAME_ID), "season": 20262027, "startTimeUTC": "2026-11-12T00:00:00Z",
            "awayTeam": {"id": 14, "abbrev": "TBL", "placeName": {"default": "Tampa Bay"},
                         "commonName": {"default": "Lightning"}, "logo": "https://assets.nhle.com/logos/nhl/svg/TBL_light.svg"},
            "homeTeam": {"id": 7, "abbrev": "BUF", "placeName": {"default": "Buffalo"},
                         "commonName": {"default": "Sabres"}, "logo": "https://assets.nhle.com/logos/nhl/svg/BUF_light.svg"}}
    schedule = {"date": "2026-11-11", "games": [game]}
    names = {MAIN: "Portero visitante", BACKUP: "Portero alternativo", HOME: "Portero local"}
    players = {pid: {"id": pid, "name": name,
                    "headshot": f"https://assets.nhle.com/mugs/nhl/20262027/TBL/{pid}.png"}
               for pid, name in names.items()}
    rosters = {("TBL", 20262027): ([players[MAIN], players[BACKUP]], {}),
               ("BUF", 20262027): ([players[HOME]], {})}
    official, mp_rows, shot_index = [], [], {}
    for pid, days in ((MAIN, [1, 3, 5, 7, 9]), (BACKUP, [2, 4, 6]), (HOME, [1, 3, 5, 7, 9])):
        for day in days:
            gid = f"202602{day + (100 if pid == HOME else 0):04d}"
            shots, goals, xga = (20, 2, 1) if pid == MAIN else (20, 1, 3) if pid == BACKUP else (25, 1, 2)
            official.append({"player_id": pid, "game_id": gid, "date": f"2026-11-{day:02d}",
                             "name": names[pid], "team": "BUF" if pid == HOME else "TBL", "opponent": "TOR",
                             "home_or_away": "H", "started": True, "seconds": 3600,
                             "shots_against": shots, "goals_against": goals})
            for sit in ("all", "5on5", "4on5"):
                seconds = 3600 if sit == "all" else 3000 if sit == "5on5" else 0 if pid == MAIN else 300
                row = {"playerId": pid, "gameId": gid, "gameDate": f"202611{day:02d}", "situation": sit,
                       "icetime": seconds, "xGoals": xga if sit == "all" else 1 if seconds else 0,
                       "goals": goals if sit == "all" else 0, "ongoal": shots if sit == "all" else 4 if seconds else 0}
                sog, conceded = row["ongoal"], row["goals"]
                high_sog = 2 if sog else 0
                high_goals = min(conceded, 1)
                low_sog = sog - high_sog
                bucket = empty_bucket()
                bucket["low"].update(attempts=low_sog, shots_on_goal=low_sog, goals_against=conceded - high_goals)
                bucket["high"].update(attempts=high_sog + int(bool(seconds)), shots_on_goal=high_sog, goals_against=high_goals)
                low_xg = min(low_sog * .04, max(0, row["xGoals"] - .6))
                for tier in ("low", "medium", "high"):
                    row[tier + "DangerShots"] = bucket[tier]["attempts"]
                    row[tier + "DangerGoals"] = bucket[tier]["goals_against"]
                    row[tier + "DangerxGoals"] = low_xg if tier == "low" else row["xGoals"] - low_xg if tier == "high" else 0
                row["flurryAdjustedxGoals"] = row["xGoals"] * .98
                shot_index[(pid, gid, sit)] = bucket
                mp_rows.append(row)
    stats = build(schedule, official, index_moneypuck(mp_rows), rosters, {},
                  now=datetime(2026, 11, 11, 23, 0, tzinfo=timezone.utc), shot_index=shot_index)
    def starter(side, pid, state):
        return {"team_id": game[f"{side}Team"]["id"], "status": state, "goalie_name": names[pid],
                "player_id": pid, "identity_status": "matched", "status_reason": None,
                "source_name": "Fuente sintética", "source_url": "https://example.com/news",
                "checked_at": "2026-11-11T23:30:00Z", "reported_at": "2026-11-11T21:00:00Z"}
    starters = {"schema_version": 1, "date": schedule["date"], "updated_at": "2026-11-11T23:30:00Z",
                "source": {"name": "Daily Faceoff", "url": "https://www.dailyfaceoff.com/starting-goalies/2026-11-11"},
                "coverage_verified": True, "identity_verified": True, "games": {GAME_ID: {
                    "status": "ok", "source_status": "ok", "reference_start_time_utc": game["startTimeUTC"],
                    "checked_at": "2026-11-11T23:30:00Z", "away": starter("away", MAIN, "confirmed"),
                    "home": starter("home", HOME, "projected"), "frozen": False}}}
    return {"schedule": schedule, "stats": stats, "starters": starters}


def consensus_fixture(base, disputed=False):
    data = copy.deepcopy(base)
    game = data["schedule"]["games"][0]
    document = data["starters"]
    document.update(verification_version=2, providers=["ESPN", "Daily Faceoff", "NHL"],
                    source={"name": SOURCE_NAME, "checked_at": "2026-11-11T23:30:00Z"})
    pair = document["games"][GAME_ID]; pair["verification_version"] = 2
    for side, pid in (("away", MAIN), ("home", HOME)):
        team = game[f"{side}Team"]
        sources = []
        for provider in ("ESPN", "Daily Faceoff", "NHL"):
            source = observation(provider, team, pair["checked_at"], True,
                                 "no_starting_goalie_field" if provider == "NHL" else None)
            if provider != "NHL":
                chosen = BACKUP if disputed and side == "away" and provider == "Daily Faceoff" else pid
                source.update(can_vote=True, status="confirmed" if side == "away" and (provider == "ESPN" or disputed) else "projected",
                              player_id=chosen, goalie_name=data["stats"]["games"][GAME_ID][side]["goalies"][chosen]["name"],
                              identity_status="matched", source_url="https://example.com/" + provider.replace(" ", ""))
            sources.append(source)
        pair[side] = resolve(team, sources, game["startTimeUTC"], pair["checked_at"])
    return data


class Handler(SimpleHTTPRequestHandler):
    current = None
    missing_stats = False

    def log_message(self, *_):
        pass

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/__goalie_ui":
            data = (ROOT / "tests/fixtures/goalies-ui.html").read_bytes()
            mime = "text/html; charset=utf-8"
        elif path in ("/__goalie_fixture", "/data/nhl/goalies.json", "/data/nhl/goalie_starters.json"):
            if path == "/data/nhl/goalies.json" and self.missing_stats:
                self.send_error(404); return
            value = {"schedule": self.current["schedule"]} if path == "/__goalie_fixture" else self.current[
                "stats" if path.endswith("/goalies.json") else "starters"]
            data, mime = json.dumps(value).encode(), "application/json"
        else:
            return super().do_GET()
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers(); self.wfile.write(data)


def main():
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise SystemExit("Ejecutar esta prueba desde GitHub Actions.")
    OUTPUT.mkdir(parents=True, exist_ok=True)
    base = fixture(); Handler.current = copy.deepcopy(base)
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=str(ROOT)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            context = browser.new_context(viewport={"width": 1100, "height": 1000})
            page = context.new_page(); errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.add_init_script(f"Date.now = () => Date.parse('{CLOCK}');")
            svg = '<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100"><rect width="100" height="100" fill="#243b52"/><text x="15" y="55" fill="white">Prueba</text></svg>'
            page.route("https://assets.nhle.com/**", lambda route: route.fulfill(status=200, content_type="image/svg+xml", body=svg))
            url = f"http://127.0.0.1:{server.server_port}/__goalie_ui"
            root = page.locator("#sap-goalies")
            def load():
                page.goto(url)
                root.wait_for()
                page.wait_for_function("document.querySelector('#sap-goalies')?.getAttribute('aria-busy') === 'false'")
            try:
                load()
                assert page.locator("#goalie-away option").count() == 2
                assert page.locator("#goalie-home option").count() == 1
                assert page.locator("#goalie-away").input_value() == MAIN
                announced = root.locator('[data-announced="away"]').inner_text()
                status = root.locator('[data-starter-status="away"]').inner_text()
                assert status == "Confirmado"
                assert root.locator('[data-starter-status="home"]').inner_text() == "Proyectado"
                assert "-" in root.locator('[data-metric="gsax"] .values > span').first.inner_text()
                widths = root.locator('[data-metric="gsax"] .tracks > span').evaluate_all("els => els.map(e => parseFloat(e.style.width))")
                assert all(width >= 0 for width in widths) and abs(sum(widths) - 100) < .001
                page.select_option("#goalie-away", BACKUP)
                assert root.locator('[data-announced="away"]').inner_text() == announced
                assert root.locator('[data-starter-status="away"]').inner_text() == status
                assert "Portero alternativo" in root.locator('[data-goalie-side="away"] .name').inner_text()
                root.locator('[data-period="last5"]').click()
                load()
                assert page.locator("#goalie-away").input_value() == BACKUP
                assert root.locator('[data-period="last5"]').get_attribute("aria-pressed") == "true"
                page.select_option("#goalie-away", MAIN)
                root.locator('[data-situation="4on5"]').click()
                assert root.locator('[data-metric="gsax"] .values > span').first.inner_text() == "—"
                assert root.locator('[data-metric="sv_pct"] .values > span').first.inner_text() == "—"
                assert "sin tiempo en 4v5" in root.locator('[data-sample-notice]').inner_text()
                assert root.locator('[data-row="minutes"] > span').nth(1).inner_text() == "0,0"
                root.locator('[data-situation="all"]').click()
                page.set_viewport_size({"width": 390, "height": 844})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
                page.screenshot(path=str(OUTPUT / "porteros-prueba-movil.png"), full_page=True)
                page.set_viewport_size({"width": 1100, "height": 1000})
                page.screenshot(path=str(OUTPUT / "porteros-prueba-escritorio.png"), full_page=True)
                # Un candidato listado sin estado de confirmación continúa pendiente.
                Handler.current = copy.deepcopy(base)
                Handler.current["starters"]["games"][GAME_ID]["away"]["status"] = "pending"
                page.evaluate("sessionStorage.clear()")
                load()
                assert root.locator('[data-starter-status="away"]').inner_text() == "Pendiente"
                assert "Titular pendiente" in root.locator('[data-announced="away"]').inner_text()
                # Datos ausentes no se convierten en rendimiento cero.
                Handler.current = copy.deepcopy(base)
                missing = Handler.current["stats"]["games"][GAME_ID]["away"]["goalies"][MAIN]["periods"]["season"]
                missing["coverage_verified"] = False
                missing["situations"]["all"]["coverage_verified"] = False
                missing["situations"]["all"]["status"] = "partial"
                load()
                assert root.locator('[data-metric="gsax"] .values > span').first.inner_text() == "—"
                assert "muestra incompleta" in root.locator('[data-sample-notice]').inner_text()
                # Un tercer portero solo aparece si está presente en la plantilla.
                Handler.current = copy.deepcopy(base)
                empty = build_goalie({"id": EMPTY, "name": "Portero sin apariciones", "headshot": None}, [], {}, "2026-11-11", GAME_ID)
                Handler.current["stats"]["games"][GAME_ID]["away"]["goalies"][EMPTY] = empty
                load(); page.select_option("#goalie-away", EMPTY)
                assert page.locator("#goalie-away option").count() == 3
                assert root.locator('[data-metric="gsax"] .values > span').first.inner_text() == "—"
                assert "sin apariciones previas" in root.locator('[data-sample-notice]').inner_text()
                assert root.locator('[data-goalie-side="away"] .photo-placeholder').is_visible()
                # Un fallo del archivo de estadísticas deja visibles los anuncios y el contexto.
                Handler.current = copy.deepcopy(base); Handler.missing_stats = True
                load()
                assert page.locator("#existing-block").is_visible()
                assert page.locator("#goalie-away").is_disabled()
                assert "Portero visitante" in root.locator('[data-announced="away"]').inner_text()
                Handler.missing_stats = False
                # No se presenta como prepartido una consulta posterior al inicio.
                Handler.current = copy.deepcopy(base)
                Handler.current["starters"]["games"][GAME_ID]["checked_at"] = "2026-11-12T00:01:00Z"
                load()
                assert root.locator('[data-starter-status="away"]').inner_text() == "Pendiente"
                # El consenso distingue dos proyecciones de una confirmación explícita.
                Handler.current = consensus_fixture(base)
                page.evaluate("sessionStorage.clear()")
                load()
                assert root.locator('[data-starter-status="away"]').inner_text() == "Confirmado · respaldo 2/3"
                assert root.locator('[data-starter-status="home"]').inner_text() == "Previsto · consenso 2/3"
                root.locator('[data-detail="reliability"] summary').click()
                for side in ("away", "home"):
                    sources = root.locator(f'[data-starter-sources="{side}"]')
                    assert sources.locator('[data-provider]').count() == 3
                    assert "no vota" in sources.locator('[data-provider="NHL"]').inner_text()
                    assert "Sin anuncio verificable" in sources.locator('[data-provider="NHL"]').inner_text()
                announced = root.locator('[data-announced="away"]').inner_text()
                page.select_option("#goalie-away", BACKUP)
                assert root.locator('[data-announced="away"]').inner_text() == announced
                assert root.locator('[data-starter-status="away"]').inner_text() == "Confirmado · respaldo 2/3"
                page.set_viewport_size({"width": 390, "height": 844})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
                page.screenshot(path=str(OUTPUT / "consenso-prueba-movil.png"), full_page=True)
                page.set_viewport_size({"width": 1100, "height": 1000})
                page.screenshot(path=str(OUTPUT / "consenso-prueba-escritorio.png"), full_page=True)
                Handler.current = consensus_fixture(base, disputed=True)
                page.evaluate("sessionStorage.clear()")
                load()
                assert root.locator('[data-starter-status="away"]').inner_text() == "En disputa"
                assert "discrepan" in root.locator('.alert').first.inner_text()
                assert "Titular del partido: pendiente" in root.locator('[data-announced="away"]').inner_text()
                # SV% por peligro respeta los filtros y muestra el denominador.
                Handler.current = copy.deepcopy(base)
                page.evaluate("sessionStorage.clear()")
                load()
                root.locator('[data-detail="danger"] summary').click()
                assert root.locator('[data-row="danger-high-sv_pct"] > span').nth(1).inner_text() == "50,00%"
                assert root.locator('[data-row="danger-high-sample"] > span').nth(1).inner_text() == "5 / 10"
                root.locator('[data-period="last5"]').click()
                root.locator('[data-situation="4on5"]').click()
                assert root.locator('[data-row="danger-high-sv_pct"] > span').nth(1).inner_text() == "—"
                assert root.locator('[data-row="danger-high-sample"] > span').nth(1).inner_text() == "0 / 0"
                root.locator('[data-situation="all"]').click()
                page.set_viewport_size({"width": 390, "height": 844})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
                page.screenshot(path=str(OUTPUT / "peligro-prueba-movil.png"), full_page=True)
                page.set_viewport_size({"width": 1100, "height": 1000})
                page.screenshot(path=str(OUTPUT / "peligro-prueba-escritorio.png"), full_page=True)
                Handler.current = copy.deepcopy(base)
                for period in Handler.current["stats"]["games"][GAME_ID]["away"]["goalies"][MAIN]["periods"].values():
                    period["situations"]["all"]["quality"]["danger"]["coverage_verified"] = False
                load()
                root.locator('[data-detail="danger"] summary').click()
                assert root.locator('[data-row="danger-high-sv_pct"] > span').nth(1).inner_text() == "—"
                assert "SV% por peligro no disponible" in root.locator('[data-detail="danger"]').inner_text()
                assert not errors, errors
            except BaseException:
                page.screenshot(path=str(OUTPUT / "fallo-interfaz.png"), full_page=True)
                (OUTPUT / "fallo-interfaz.txt").write_text(page.locator("body").inner_text(), encoding="utf-8")
                raise
            browser.close()
            print("Interfaz comprobada: selección independiente, persistencia, filtros, estados ausentes, corte prepartido, consenso, fuentes, discrepancias, SV% por peligro y vista móvil.")
    finally:
        server.shutdown(); server.server_close()


if __name__ == "__main__":
    main()
