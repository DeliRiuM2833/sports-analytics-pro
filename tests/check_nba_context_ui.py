"""Run in GitHub Actions. Production-data smoke check + deterministic interaction QA."""
import functools
import json
import sys
import threading
from datetime import datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from nba_context import annotate_opponents, head_to_head, team_context
from test_nba_context import event


def fixture():
    target = event(900015, 15, state="scheduled")
    games = [event(900000+i, d) for i,d in enumerate([7,9,11,13,14])] + [target]
    before = annotate_opponents(games)
    doc = {"schema_version":1,"sport":"NBA","date":"2026-11-15","updated_at":datetime.now(timezone.utc).isoformat(),
            "sources":{"calendar":{"status":"ok","source":"ESPN","teams":30,"season_games":82}},"games":[target],
            "contexts":{target["id"]:{side:team_context(target,target[side+"Team"]["id"],games,before,{}, {}) for side in ("away","home")}}}
    doc["contexts"][target["id"]]["head_to_head"]=head_to_head(target,games)
    doc["contexts"][target["id"]]["away"]["official_availability"]={
        "state":"reported","published_at":"2026-11-15T18:00:00+00:00",
        "url":"https://ak-static.cms.nba.com/referee/injury/Injury-Report_2026-11-15_01_00PM.pdf",
        "players":[{"player":"Ejemplo, Jugador","status":"Questionable"}]}
    return doc


def main():
    output = ROOT / "diagnostics/nba-context-ui"
    output.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer(("127.0.0.1",0),functools.partial(SimpleHTTPRequestHandler,directory=str(ROOT)))
    threading.Thread(target=server.serve_forever,daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    errors = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            # Real downloaded data: no fixture interception in this context.
            live = browser.new_context(viewport={"width":390,"height":844})
            page = live.new_page();page.on("pageerror",lambda error:errors.append(str(error)))
            page.goto(base+"/nba.html");page.wait_for_function("document.querySelector('#nba-updated').textContent.includes('ESPN')")
            data = json.loads((ROOT / "data/nba/context.json").read_text())
            if data["games"]:
                page.get_by_role("link",name="Ver partido",exact=True).first.click()
                page.get_by_role("heading",name="Cómo llegan hoy",exact=True).wait_for()
                page.get_by_role("heading",name="Enfrentamiento directo de la temporada",exact=True).wait_for()
            page.screenshot(path=str(output/"datos-produccion.png"),full_page=True)
            live.close()
            for width in (390,768,1280):
                context = browser.new_context(viewport={"width":width,"height":900})
                context.route("**/data/nba/context.json",lambda route:route.fulfill(json=fixture()))
                context.route("**/data/nba/status.json",lambda route:route.fulfill(json={"status":"ok"}))
                page = context.new_page();page.on("pageerror",lambda error:errors.append(str(error)))
                page.goto(base+"/nba.html")
                page.get_by_role("link",name="Ver partido",exact=True).click()
                page.get_by_role("heading",name="Cómo llegan hoy",exact=True).wait_for()
                page.get_by_role("heading",name="Enfrentamiento directo de la temporada",exact=True).wait_for()
                page.get_by_text("Serie de la temporada: Lakers 5–0 Celtics · 5 partido(s) previo(s)",exact=True).wait_for()
                page.get_by_role("cell",name="Lakers 110–100 Celtics",exact=True).first.wait_for()
                page.get_by_role("rowheader",name="3 partidos en 4 días",exact=True).wait_for()
                page.get_by_role("button",name="Guardar partido",exact=True).click()
                page.reload();page.get_by_role("button",name="Quitar de seguimiento",exact=True).wait_for()
                page.locator("#nba-tabs").get_by_role("tab",name="Calendario y viajes",exact=True).click()
                page.get_by_role("button",name="Celtics",exact=True).click()
                page.get_by_role("heading",name="Carga incluyendo este partido",exact=True).wait_for()
                page.locator("#nba-tabs").get_by_role("tab",name="Forma y clasificación",exact=True).click()
                page.locator("#nba-view").get_by_role("button",name="Últimos 10",exact=True).click()
                if page.locator("#nba-view").get_by_role("button",name="Últimos 10",exact=True).get_attribute("aria-pressed") != "true":
                    raise AssertionError("Ventana no seleccionada")
                page.locator("#nba-tabs").get_by_role("tab",name="Disponibilidad",exact=True).click()
                page.get_by_role("heading",name="Disponibilidad · Reporte oficial NBA",exact=True).wait_for()
                page.get_by_text("— · No hay reporte oficial verificable para este equipo.",exact=True).first.wait_for()
                page.get_by_role("heading",name="Ejemplo, Jugador",exact=True).wait_for()
                page.get_by_text("Cuestionable",exact=True).wait_for()
                page.get_by_role("link",name="Abrir reporte oficial (PDF)",exact=True).wait_for()
                page.locator("#nba-tabs").get_by_role("tab",name="Resumen",exact=True).click()
                overflow = page.evaluate("document.documentElement.scrollWidth > window.innerWidth + 1")
                if overflow:
                    raise AssertionError(f"Desbordamiento horizontal a {width}px")
                page.screenshot(path=str(output/f"contexto-{width}.png"),full_page=True)
                context.close()
            for meetings, text in (([], "Todavía no se han enfrentado esta temporada en esta competición, según el calendario guardado antes de este partido."),
                                   (None, "Sin datos guardados del enfrentamiento directo para esta jornada. No se afirma que no se hayan enfrentado: falta la próxima actualización del contexto NBA.")):
                context = browser.new_context(viewport={"width":390,"height":900})
                # Playwright pasa (route, request): el valor del fixture
                # va en el cierre, no como segundo argumento.
                def make_route(meetings):
                    def route_context(route):
                        doc = fixture()
                        entry = doc["contexts"][next(iter(doc["contexts"]))]
                        if meetings is None:
                            del entry["head_to_head"]
                        else:
                            entry["head_to_head"] = meetings
                        route.fulfill(json=doc)
                    return route_context
                context.route("**/data/nba/context.json", make_route(meetings))
                context.route("**/data/nba/status.json", lambda route: route.fulfill(json={"status":"ok"}))
                page = context.new_page();page.on("pageerror",lambda error:errors.append(str(error)))
                page.goto(base+"/nba.html")
                page.get_by_role("link",name="Ver partido",exact=True).click()
                page.get_by_role("heading",name="Enfrentamiento directo de la temporada",exact=True).wait_for()
                page.get_by_text(text,exact=True).wait_for()
                context.close()
            browser.close()
        if errors:
            raise AssertionError("Errores JS: " + "; ".join(errors))
        (output/"resultado.json").write_text(json.dumps({"status":"ok","widths":[390,768,1280],"production_games":len(data["games"])}))
        print("NBA: jornada real, pestañas, seguimiento persistente, ventanas, enfrentamiento directo, ausencia de datos y móvil verificados")
    finally:
        server.shutdown();server.server_close()


if __name__ == "__main__":
    try:
        main()
    except Exception as error:  # visible en anotaciones de Actions
        print(f"::error title=check_nba_context_ui::{type(error).__name__}: {error}")
        raise
