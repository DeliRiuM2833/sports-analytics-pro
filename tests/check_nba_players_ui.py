"""Smoke-test the supported NBA entry point with an isolated fixture."""
import json
import os
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parents[1]
FIELDS=["pts","reb","ast","tov","stl","blk","oreb","dreb","pf","fgm","fga","tpm","tpa","ftm","fta","usage_num","usage_den"]

def run():
    context=json.loads((ROOT/"data/nba/context.json").read_text())
    if not context["games"]:
        print("No hay jornada NBA para comprobar la UI; no se simula un encuentro en producción.")
        return
    game=context["games"][0]
    side_fixture=lambda side: {"team_id":game[side+"Team"]["id"],"expected":4,"verified":3,
          "games":[[str(i),f"2026-01-0{i}","DAL",False] for i in range(1,4)],
          "players":[{"id":"101","name":"Fixture Player","status":"Questionable","pos":"F",
                      "rows":[[i,1800,1,p,4,3,0,0,0,0,4,0,0,0,0,0,0,0,10,100] for i,p in enumerate([20,19,18])]},
                     {"id":"102","name":"No Appearance","status":"Out","rows":[]}]}
    report={"schema_version":1,"date":context["date"],"fields":FIELDS,"updated_at":context["updated_at"],
            "games":{game["id"]:{"cutoff":game["startTimeUTC"],"teams":{s:side_fixture(s) for s in ("home","away")}}}}
    tracking={"schema_version":1,"date":context["date"],"updated_at":context["updated_at"],
              "games":{game["id"]:{"cutoff":game["startTimeUTC"],"teams":{
              k:{"team_id":side_fixture(k)["team_id"],"players":{"101":{"1":[0,12],"3":[8,None]}}}
              for k in ("away","home")}}}}
    server=ThreadingHTTPServer(("127.0.0.1",0),partial(SimpleHTTPRequestHandler,directory=str(ROOT)))
    threading.Thread(target=server.serve_forever,daemon=True).start()
    try:
        with sync_playwright() as api:
            exe=os.getenv("SAP_CHROMIUM")
            browser=api.chromium.launch(executable_path=exe,args=["--no-sandbox","--no-zygote","--single-process"] if exe else [])
            page=browser.new_page()
            # Exercise real browser image load and missing-photo fallback locally.
            png=bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010802000000907753de0000000c49444154789c63606060000000040001f61738550000000049454e44ae426082")
            page.route("https://a.espncdn.com/**",lambda route:route.fulfill(content_type="image/png",body=png)
                       if route.request.url.endswith("/101.png") else route.abort())
            page.route("**/data/nba/players.json",lambda route:route.fulfill(json=report))
            page.route("**/data/nba/player_tracking.json",lambda route:route.fulfill(json=tracking))
            for width in (390,820):
                page.set_viewport_size({"width":width,"height":1000})
                page.goto(f"http://127.0.0.1:{server.server_port}/nba-partido.html?id={game['id']}")
                panel=page.locator("#nba-players")
                expect(panel.get_by_role("heading",name="Fixture Player")).to_be_visible()
                expect(panel.locator(".np-avatar img")).to_be_visible()
                panel.get_by_role("button",name="Oportunidades",exact=True).click()
                expect(panel.get_by_role("row",name="Asistencias potenciales 4,0 2 de 3")).to_be_visible()
                expect(panel.get_by_role("row",name="Oportunidades de rebote 12,0 1 de 3")).to_be_visible()
                expect(panel.get_by_role("row",name="Rebotes logrados 4,0 1 de 3")).to_be_visible()
                panel.get_by_role("button",name="Líneas",exact=True).click()
                panel.get_by_label("Escribir otra línea").fill("19,5")
                panel.get_by_role("button",name="Aplicar").click()
                expect(panel.locator(".np-result")).to_contain_text("1 de 3")
                panel.get_by_label("Escribir otra línea").fill("19")
                panel.get_by_role("button",name="Aplicar").click()
                expect(panel.locator(".np-result")).to_contain_text("1 igualaron")
                panel.get_by_label("Escribir otra línea").fill("19,2")
                panel.get_by_role("button",name="Aplicar").click()
                expect(panel.get_by_role("alert")).to_be_visible()
                panel.get_by_label("Estadística",exact=True).select_option("pra")
                expect(panel.locator(".np-result")).to_contain_text("0 de 3")
                expect(panel.locator(".np-game strong")).to_have_text(["27","26","25"])
                expect(panel).to_contain_text("Muestra parcial")
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
                panel.get_by_label("Seleccionar jugador").select_option("102")
                expect(panel).to_contain_text("Sin apariciones verificadas")
                expect(panel.locator(".np-avatar")).to_have_text("NA")
            page.unroute("**/data/nba/players.json")
            stale=page
            stale.route("**/data/nba/players.json",lambda route:route.fulfill(json={**report,"date":"1999-01-01"}))
            stale.goto(f"http://127.0.0.1:{server.server_port}/nba-partido.html?id={game['id']}")
            expect(stale.locator("#nba-players")).to_contain_text("Aún no hay datos")
            expect(stale.locator("#nba-view")).to_be_visible()
            browser.close()
    finally:
        server.shutdown()

if __name__=="__main__":run()
