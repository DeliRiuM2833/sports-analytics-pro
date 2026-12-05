"""Verify the NBA detail view, both teams, ranges, fallback, and mobile layout."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import threading
from playwright.sync_api import expect, sync_playwright

root=Path(__file__).resolve().parents[1]
fixture=root/"tests/fixtures/nba-performance"
context=json.loads((fixture/"context.json").read_text())
performance=json.loads((fixture/"performance.json").read_text())
game=context["games"][0]
case={"cutoff":game["startTimeUTC"],"teams":{}}
for side,a,b in [("away","Alineación A","Reserva A"),("home","Alineación B","Reserva B")]:
    windows={}
    major={"on":{"games":3,"values":[415800,58,50,55,52]},
           "off":{"games":3,"values":[132000,28,30,29,27]},
           "absent":{"games":2,"values":[576000,200,195,170,165]}}
    minor={"on":{"games":1,"values":[6000,2,0,1,1]},
           "off":major["on"],"absent":{"games":0,"values":[0]*5}}
    for n,label in [(5,"five"),(10,"ten"),(18,"season")]:
        windows[label]={"expected":n,"verified":n-1,"players":{"10":major,"20":minor}}
    case["teams"][side]={"team_id":game[side+"Team"]["id"],"players":{"10":a,"20":b},"windows":windows}
report={"schema_version":1,"date":context["date"],"source":"NBA","updated_at":context["updated_at"],
        "games":{game["id"]:case},"coverage":{"expected":10,"verified":7}}

server=ThreadingHTTPServer(("127.0.0.1",0),partial(SimpleHTTPRequestHandler,directory=root))
threading.Thread(target=server.serve_forever,daemon=True).start()
url=f"http://127.0.0.1:{server.server_port}/nba-partido.html?id={game['id']}"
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
            page.route("**/data/nba/onoff.json",lambda r:r.fulfill(json=report))
            page.goto(url)
            section=page.locator("#nba-onoff")
            expect(section.get_by_role("heading",name="Con/sin jugador")).to_be_visible()
            expect(section.get_by_text("4 de 5 partidos del equipo verificados",exact=False)).to_be_visible()
            expect(section.locator(".nba-oo-on").get_by_text("105,5",exact=True)).to_be_visible()
            expect(section.locator(".nba-oo-on").get_by_text("3 PJ · 69,3 min",exact=True)).to_be_visible()
            section.get_by_text("Partidos completos sin jugar",exact=True).click()
            expect(section.locator(".nba-oo-absent").get_by_text("2 PJ · 96,0 min")).to_be_visible()
            section.get_by_role("combobox",name="Jugador").select_option("20")
            expect(section.get_by_text("Muestra corta",exact=False)).to_be_visible()
            expect(section.locator(".nba-oo-on").get_by_text("2 pts / 1 pos.")).to_be_visible()
            section.locator('[data-onoff-team="home"]').click()
            expect(section.get_by_role("combobox",name="Jugador")).to_have_value("10")
            section.get_by_role("button",name="Temporada").click()
            expect(section.get_by_text("17 de 18 partidos del equipo verificados",exact=False)).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert not errors,errors
            page.unroute("**/data/nba/onoff.json")
            page.route("**/data/nba/onoff.json",lambda r:r.fulfill(json={**report,"date":"1999-01-01"}))
            page.reload()
            expect(section.get_by_text("Comparación sin datos verificados",exact=False)).to_be_visible()
            expect(page.locator("#nba-performance")).to_be_visible()
            page.close()
        browser.close()
finally:
    server.shutdown()
