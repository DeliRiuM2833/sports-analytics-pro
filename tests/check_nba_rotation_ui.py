"""Mobile/desktop NBA detail smoke test, independent of ESPN availability."""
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
game=next(g for g in context["games"] if g["id"] in performance["games"])
row={"cutoff":game["startTimeUTC"],"teams":{}}
for side,name in (("away","Reserva A"),("home","Reserva B")):
    windows={}
    for label,n in (("five",5),("ten",10),("season",15)):
        windows[label]={"expected":n,"verified":n if side=="away" else n-1,"first_sample":n-1,
                        "players":[{"id":"101","name":name,"played":3,"starts":0,"bench":3,"minutes":21.5,"first":2}],
                        "absences":[],"official_known":side=="away"}
    row["teams"][side]={"team_id":game[side+"Team"]["id"],"windows":windows}
report={"schema_version":1,"date":context["date"],"updated_at":context["updated_at"],"source":"ESPN",
        "coverage":{"verified":29,"expected":30},"games":{game["id"]:row}}
server=ThreadingHTTPServer(("127.0.0.1",0),partial(SimpleHTTPRequestHandler,directory=root))
threading.Thread(target=server.serve_forever,daemon=True).start()
url=f"http://127.0.0.1:{server.server_port}/nba-partido.html?"+urlencode({"id":game["id"]})
try:
    with sync_playwright() as p:
        browser=p.chromium.launch(**({"executable_path":os.environ["SAP_CHROMIUM"]} if os.getenv("SAP_CHROMIUM") else {}))
        for width in (320,390,820,1360):
            page=browser.new_page(viewport={"width":width,"height":900})
            errors=[]
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.route("https://**/*",lambda r:r.abort())
            page.route("**/data/nba/context.json",lambda r:r.fulfill(json=context))
            page.route("**/data/nba/performance.json",lambda r:r.fulfill(json=performance))
            page.route("**/data/nba/rotation.json",lambda r:r.fulfill(json=report))
            page.goto(url)
            s=page.locator("#nba-rotation")
            expect(s.get_by_role("heading",name="Rotación y minutos")).to_be_visible()
            expect(s.locator(".nba-rot-score:not(.nba-rot-score-focus) .nba-rot-value")).to_have_text("5 de 5")
            expect(s.get_by_role("rowheader",name="Reserva A")).to_be_visible()
            expect(s.locator(".nba-rot-reserve").filter(has_text="Reserva A").get_by_text("2 de 4 partidos")).to_be_visible()
            expect(s.get_by_text("21,5 min")).to_be_visible()
            expect(s.locator(".nba-rot-meter span")).to_have_count(1)
            assert s.locator(".nba-rot-meter").evaluate("bar => getComputedStyle(bar).height") == "4px"
            s.locator('[data-rotation-team="home"]').click()
            expect(s.locator(".nba-rot-score:not(.nba-rot-score-focus) .nba-rot-value")).to_have_text("4 de 5")
            expect(s.get_by_role("rowheader",name="Reserva B")).to_be_visible()
            s.get_by_role("button",name="Últimos 10").click()
            expect(s.locator(".nba-rot-score:not(.nba-rot-score-focus) .nba-rot-value")).to_have_text("9 de 10")
            s.get_by_role("button",name="Temporada").click()
            expect(s.locator(".nba-rot-score:not(.nba-rot-score-focus) .nba-rot-value")).to_have_text("14 de 15")
            expect(page.locator("#nba-performance")).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), width
            assert not errors, errors
            page.unroute("**/data/nba/rotation.json")
            page.route("**/data/nba/rotation.json",lambda r:r.fulfill(json={**report,"date":"1999-01-01"}))
            page.reload()
            expect(s.get_by_text("El historial de rotación aún no está disponible",exact=False)).to_be_visible()
            expect(page.locator("#nba-performance")).to_be_visible()
            page.close()
        browser.close()
finally:
    server.shutdown()
