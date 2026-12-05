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
context=json.loads((root/"tests/fixtures/nba-performance/context.json").read_text())
performance=json.loads((root/"tests/fixtures/nba-performance/performance.json").read_text())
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
        for width in (390,820,1360):
            page=browser.new_page(viewport={"width":width,"height":960})
            page.route("https://**/*",lambda r:r.abort())
            page.route("**/data/nba/context.json",lambda r:r.fulfill(json=context))
            page.route("**/data/nba/status.json",lambda r:r.fulfill(json={"status":"ok","date":context["date"],"attempted_at":context["updated_at"],"warnings":[]}))
            page.route("**/data/nba/performance.json",lambda r:r.fulfill(json=performance))
            page.goto(url)
            ui=page.locator("#nba-performance")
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
            expect(page.get_by_text("Cómo llegan hoy")).to_be_visible()
            page.close()
        browser.close()
finally:
    server.shutdown()
