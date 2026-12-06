"""Use the NBA match page and exercise range, direction, and missing data."""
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
for i,s in enumerate(("away","home"),1):
    windows={}
    for j,key in enumerate(("five","ten","season"),1):
        windows[key]={"expected":j*5,"verified":j*4,
                      "for":{"attempts":100,"zones":{"rim":[i*5,j*10]},"fast_break":[i*9,1]},
                      "against":{"attempts":100,"zones":{"rim":[i*8,j*20]},"fast_break":[i*5,1]}}
    case["teams"][s]={"team_id":game[s+"Team"]["id"],"windows":windows}
document={"schema_version":1,"date":context["date"],"updated_at":context["updated_at"],"games":{game["id"]:case}}
sty={"schema_version":1,"date":context["date"],"games":{game["id"]:{
    "cutoff":game["startTimeUTC"],"date":context["date"],"phase":game["season_type"],
    "captured_at":"2000-01-01T00:00:00Z",
    "teams":{s:{"team_id":game[s+"Team"]["id"],
                "offensive":{"transition":{"freq":.2 if s=="away" else .18,"ppp":1.1,"poss":110,"games":12}},
                "defensive":{"transition":{"freq":.15 if s=="away" else .23,"ppp":.9,"poss":93,"games":11}}}
                for s in ("away","home")}}}}
server=ThreadingHTTPServer(("127.0.0.1",0),partial(SimpleHTTPRequestHandler,directory=root))
threading.Thread(target=server.serve_forever,daemon=True).start()
url=f"http://127.0.0.1:{server.server_port}/nba-partido.html?id={game['id']}"
try:
    with sync_playwright() as p:
        browser=p.chromium.launch(**({"executable_path":os.environ["SAP_CHROMIUM"]} if os.getenv("SAP_CHROMIUM") else {}))
        for width in (320,390,820,1360):
            page=browser.new_page(viewport={"width":width,"height":950})
            errors=[]
            page.on("pageerror",lambda error:errors.append(str(error)))
            page.route("https://**/*",lambda r:r.abort())
            page.route("**/data/nba/context.json",lambda r:r.fulfill(json=context))
            page.route("**/data/nba/performance.json",lambda r:r.fulfill(json=performance))
            page.route("**/data/nba/matchup.json",lambda r:r.fulfill(json=document))
            page.route("**/data/nba/styles.json",lambda r:r.fulfill(json=sty))
            page.goto(url)
            mt=page.locator("#nba-matchup")
            expect(mt.get_by_role("heading",name="Matchup táctico")).to_be_visible()
            mt.get_by_role("button",name="Últimos 5").click()
            mt.get_by_role("button",name="Zonas").click()
            expect(mt.get_by_text("5/10",exact=False)).to_be_visible()
            expect(mt.get_by_text("16/20",exact=False)).to_be_visible()
            mt.locator('[data-side="home"]').click()
            expect(mt.get_by_text("10/10",exact=False)).to_be_visible()
            expect(mt.get_by_text("8/20",exact=False)).to_be_visible()
            expect(mt.get_by_text("4/5 PJ de ataque",exact=False)).to_be_visible()
            mt.get_by_role("button",name="Estilos").click()
            expect(mt.get_by_text("18,0 · 1 PJ",exact=True)).to_be_visible()
            expect(mt.get_by_text("5,0 · 1 PJ",exact=True)).to_be_visible()
            expect(mt.get_by_role("row",name="Pick-and-roll · Manejador — —")).to_be_visible()
            expect(mt.get_by_text("18,0% frec. · 1,10 PPP",exact=False)).to_be_visible()
            expect(mt.get_by_text("15,0% frec. · 0,90 PPP",exact=False)).to_be_visible()
            expect(mt.get_by_role("heading",name="Tipos de jugada · Temporada")).to_be_visible()
            mt.get_by_role("button",name="Temporada").click()
            expect(mt.get_by_text("18,0% frec. · 1,10 PPP",exact=False)).to_be_visible()
            late=json.loads(json.dumps(sty))
            late["games"][game["id"]]["captured_at"]=game["startTimeUTC"]
            page.unroute("**/data/nba/styles.json")
            page.route("**/data/nba/styles.json",lambda r:r.fulfill(json=late))
            page.reload()
            mt.get_by_role("button",name="Estilos").click()
            expect(mt.get_by_text("Sin captura de temporada verificable",exact=False)).to_be_visible()
            for name in ("Rebote y balón","Ritmo"):
                mt.get_by_role("button",name=name).click()
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert not errors,errors
            page.unroute("**/data/nba/matchup.json")
            page.route("**/data/nba/matchup.json",lambda r:r.fulfill(json={**document,"date":"1990-01-01"}))
            page.reload()
            expect(mt.get_by_text("Faltan tiros verificados",exact=False)).to_be_visible()
            expect(page.locator("#nba-performance")).to_be_visible()
            page.close()
        browser.close()
finally:
    server.shutdown()
