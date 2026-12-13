"""Use the real game page with a clearly isolated toy forecast."""
import json
import os
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1]

def run():
    context=json.loads((ROOT/"data/nba/context.json").read_text())
    # Test the same native HTML entry point, even if the repository has rolled over to an off day.
    games=context["games"]
    if not games:
        print("No hay jornada para comprobar la UI; no se simula un encuentro en producción.")
        return
    g=games[0];gid=g["id"]
    version="nba-team-pace-efficiency-v0.1"
    record={"version":version,"game":{"id":gid,"start":g["startTimeUTC"],"teams":{s:g[s+"Team"]["id"] for s in ("home","away")}},
            "captured_at":"2020-01-01T00:00:00Z","forecast":{
                "home_win":.57,"points":{"home":115.2,"away":112},"total":227.2,
                "simulations":6000,"bins":[600,900,1400,1500,1000,600]}}
    report={"model":version,"schema_version":1,"experimental":True,"preview":False,"date":context["date"],
            "games":{gid:{"state":"captured","record":record}},"evaluation":{
                "games":0,"dates":0,"metrics":{"model":{},"baseline":{}}}}
    # La v0.2 también se aísla: su archivo real puede no existir aún (la
    # captura automática arranca al fusionar) y la prueba no debe depender
    # de datos de producción ni de la fecha de la semilla.
    report02={"model":"nba-team-context-v0.2","base_model":version,"schema_version":1,
              "experimental":True,"preview":False,"date":context["date"],"games":{},
              "evaluation":{"games":0,"dates":0,"metrics":{"model":{},"base_v01":{},"baseline":{}}}}
    server=ThreadingHTTPServer(("127.0.0.1",0),partial(SimpleHTTPRequestHandler,directory=str(ROOT)))
    threading.Thread(target=server.serve_forever,daemon=True).start()
    try:
        with sync_playwright() as api:
            exe=os.getenv("SAP_CHROMIUM")
            browser=api.chromium.launch(executable_path=exe,args=["--no-sandbox","--no-zygote","--single-process"] if exe else [])
            page=browser.new_page()
            page.route("**/data/nba/model_status.json",lambda route:route.fulfill(json=report))
            page.route("**/data/nba/model_v02_status.json",lambda route:route.fulfill(json=report02))
            url=f"http://127.0.0.1:{server.server_port}/nba-partido.html?id={gid}"
            for width in (390,820):
                page.set_viewport_size({"width":width,"height":1000})
                page.goto(url,wait_until="domcontentloaded")
                panel=page.locator("#nba-model")
                expect(panel.get_by_role("heading",name="Probabilidad de ganar")).to_be_visible()
                expect(panel.get_by_text("57,0 %",exact=True)).to_be_visible()
                panel.get_by_role("tab",name="Puntos",exact=True).click()
                expect(panel.get_by_role("heading",name="Distribución del total")).to_be_visible()
                expect(panel.locator(".np6-dist")).to_have_count(6)
                panel.get_by_role("tab",name="Fiabilidad",exact=True).click()
                # v0.1 y v0.2 conviven en la pestaña: acotar cada nota a su tarjeta.
                quality=panel.locator(".np6-card").filter(
                    has=page.get_by_role("heading",name="Fiabilidad y registro prepartido"))
                expect(quality.get_by_text("Partidos evaluados: 0",exact=False)).to_be_visible()
                expect(quality.get_by_text("50/50",exact=True)).to_be_visible()
                v02=panel.locator(".np6-card").filter(
                    has=page.get_by_role("heading",name="Versión experimental v0.2 · con contexto"))
                expect(v02.get_by_text("Partidos evaluados: 0",exact=False)).to_be_visible()
                panel.get_by_role("tab",name="Props de jugadores",exact=True).click()
                expect(panel.get_by_text("MÁS ADELANTE",exact=True)).to_be_visible()
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            page.unroute("**/data/nba/model_status.json")
            page.route("**/data/nba/model_status.json",lambda route:route.fulfill(json={**report,"preview":True}))
            page.goto(url,wait_until="domcontentloaded")
            expect(panel).to_contain_text("Aún no hay un pronóstico prepartido")
            expect(panel.get_by_text("57,0 %",exact=True)).to_have_count(0)
            browser.close()
    finally:
        server.shutdown()

if __name__=="__main__":run()
