"""Verify the block renders, switches views, and cannot hide Contexto if unavailable."""
import json
import os
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlencode

from playwright.sync_api import expect, sync_playwright

root=Path(__file__).resolve().parents[1]
fixture=Path(os.environ.get("NBA_UI_FIXTURE", root/"tests/fixtures/nba-performance"))
snapshots=Path(os.environ["NBA_UI_SNAPSHOTS"]) if os.environ.get("NBA_UI_SNAPSHOTS") else None
if snapshots: snapshots.mkdir(parents=True,exist_ok=True)
context=json.loads((fixture/"context.json").read_text())
performance=json.loads((fixture/"performance.json").read_text())
case=next(g for g in context["games"] if g["id"] in performance["games"] and
          all((row["windows"] or {}).get("all",{}).get("five",{}).get("stats")
              for row in performance["games"][g["id"]]["teams"].values()))
server=ThreadingHTTPServer(("127.0.0.1",0),partial(SimpleHTTPRequestHandler,directory=root))
threading.Thread(target=server.serve_forever,daemon=True).start()
url=f"http://127.0.0.1:{server.server_port}/nba-partido.html?"+urlencode({"id":case["id"]})
try:
    with sync_playwright() as p:
        opts={"executable_path":os.environ["SAP_CHROMIUM"]} if os.getenv("SAP_CHROMIUM") else {}
        browser=p.chromium.launch(**opts)
        for width in (320,390,820,1360):
            page=browser.new_page(viewport={"width":width,"height":960})
            page.route("https://**/*",lambda r:r.abort())
            page.route("**/data/nba/context.json",lambda r:r.fulfill(json=context))
            page.route("**/data/nba/status.json",lambda r:r.fulfill(json={"status":"ok","date":context["date"],"attempted_at":context["updated_at"],"warnings":[]}))
            page.route("**/data/nba/performance.json",lambda r:r.fulfill(json=performance))
            page.goto(url)
            ui=page.locator("#nba-performance")
            expect(ui.locator(".perf-team")).to_have_count(2)
            expect(ui.locator(".perf-sample").first).to_contain_text("PJ")
            expect(ui.locator(".perf-kpi")).to_have_count(3)
            expect(ui.locator(".perf-kpi").first).to_contain_text("Ataque")
            assert ui.evaluate("node => getComputedStyle(node.querySelector('.perf-kpis')).display")=="grid"
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            for kpi in ui.locator(".perf-kpi").all():
                assert kpi.evaluate("node => node.scrollWidth <= node.clientWidth + 1")
            if snapshots and width in (390,820): ui.screenshot(path=str(snapshots/f"rendimiento-nba-{width}.png"),animations="disabled")
            expect(ui.get_by_text("Eficiencia y ritmo")).to_be_visible()
            expect(ui.get_by_role("rowheader",name="Puntos recibidos por partido")).to_be_visible()
            ui.get_by_role("button",name="Últimos 5").click()
            expect(ui.get_by_role("button",name="Últimos 5")).to_have_attribute("aria-pressed","true")
            ui.get_by_role("button",name="Tiro",exact=True).click()
            expect(ui.get_by_text("Tiro permitido · Por partido")).to_be_visible()
            ui.get_by_role("combobox").select_option("split")
            ui.get_by_role("button",name="Posesiones").click()
            expect(ui.get_by_text("Cuidado del balón y rebote")).to_be_visible()
            ui.get_by_role("button",name="Datos",exact=True).click()
            expect(ui.get_by_text("Fuente y método")).to_be_visible()
            expect(page.get_by_text("Cómo llegan hoy")).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.route("**/data/nba/performance.json",lambda r:r.fulfill(status=503,body=""))
            page.reload()
            expect(ui.get_by_text("Sin datos verificados",exact=False)).to_be_visible()
            expect(ui.get_by_role("heading",name="Rendimiento de los equipos")).to_be_visible()
            expect(page.get_by_text("Cómo llegan hoy")).to_be_visible()
            page.close()
        browser.close()
finally:
    server.shutdown()
