"""Mobile smoke test for cross-league decision navigation and NBA safeguards."""
import hashlib
import json
import os
import threading
from functools import partial
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path

from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
DAY = "2026-12-06"
GID = "401937096"
VERSION = "nba-team-pace-efficiency-v0.1"
def main():
    with ThreadingHTTPServer(("127.0.0.1",0), partial(SimpleHTTPRequestHandler,directory=ROOT)) as server:
        threading.Thread(target=server.serve_forever,daemon=True).start()
        url = f"http://127.0.0.1:{server.server_port}"
        with sync_playwright() as pw:
            b = pw.chromium.launch(executable_path=os.environ.get("SAP_CHROMIUM"),
                args=["--no-sandbox","--no-zygote","--single-process"] if os.environ.get("SAP_CHROMIUM") else [])
            page=b.new_page(viewport={"width":800,"height":1050},device_scale_factor=1)
            page.clock.set_fixed_time("2026-12-06T17:00:00Z")
            context={"schema_version":1,"sport":"NBA","date":DAY,"contexts":{},"updated_at":"2026-12-06T16:00:00Z","games":[]}
            for i, status in enumerate(("scheduled","final","scheduled","scheduled")):
                gid=str(int(GID)+i)
                if i == 3:
                    game=json.loads(json.dumps(context["games"][0]))
                    game.update(id=gid,startTimeUTC=DAY+"T16:00Z")
                    context["games"].append(game)
                    continue
                def team(abbr,name,ident):
                    return {"id":ident,"name":name,"abbrev":abbr,"score":0}
                visitors=[team("PHX","Suns","21"),team("MIL","Bucks","15"),team("ORL","Magic","19")]
                locals_=[team("HOU","Rockets","10"),team("UTA","Jazz","26"),team("CLE","Cavaliers","5")]
                context["games"].append({"id":gid,"status":status,"date":DAY,"time_valid":True,
                    "startTimeUTC":DAY+"T20:30Z","venue":{},"awayTeam":visitors[i],"homeTeam":locals_[i]})
            page.route("**/data/nba/context.json",lambda route:route.fulfill(json=context))
            game=context["games"][0]
            rec={"version":VERSION,"captured_at":DAY+"T16:00:00Z",
                "game":{"date":DAY,"id":GID,"start":game["startTimeUTC"],"teams":{"away":"21","home":"10"}},
                "forecast":{"home_win":.63,"total":221.4}}
            snap={"schema_version":1,"date":DAY,"model":VERSION,"preview":False,"experimental":True,"updated_at":DAY+"T16:15:00Z",
                "games":{GID:{"state":"captured","record":rec},str(int(GID)+2):{"state":"fixture_changed","record":rec}},
                "evaluation":{"games":0}}
            supply={"snapshot":None}
            def snapshot(route):
                value=supply["snapshot"]
                if value is None:route.fulfill(status=404,body="")
                else:route.fulfill(json=value)
            page.route("**/data/nba/model_status.json",snapshot)
            page.goto(url+"/nba.html#decisiones",wait_until="domcontentloaded")
            expect(page.get_by_text("Aún no hay pronósticos prepartido verificables para esta jornada.")).to_be_visible()
            expect(page.locator("#nba-dc-games article")).to_have_count(2)
            expect(page.get_by_text("Sin jugada",exact=True)).to_be_visible()
            expect(page.locator("#jornada-panel")).to_be_hidden()
            expect(page.locator("#nba-following")).to_be_visible()
            if os.environ.get("B7_SCREENSHOT"):
                page.screenshot(path=os.environ["B7_SCREENSHOT"],animations="disabled")
            supply["snapshot"]=snap
            page.get_by_role("link",name="Jornada",exact=True).click()
            expect(page.locator("#jornada-panel")).to_be_visible()
            page.get_by_role("link",name="Centro de decisiones",exact=True).click()
            expect(page.get_by_text("63 %",exact=True)).to_be_visible()
            expect(page.get_by_text("Cambió el encuentro. No se usa el registro anterior.")).to_be_visible()
            expect(page.locator("#nba-dc-games").get_by_text("Bucks",exact=False)).to_have_count(0)
            expect(page.locator("#nba-dc-games").get_by_role("link",name="Ver modelo del partido").first).to_have_attribute("href",f"nba-partido.html?id={GID}#nba-model")
            for field,value in (("preview",True),("date","2026-12-05"),("updated_at",DAY+"T18:00:00Z")):
                supply["snapshot"]={**snap,field:value}
                page.reload(wait_until="domcontentloaded")
                expect(page.get_by_text("Aún no hay pronósticos prepartido verificables para esta jornada.")).to_be_visible()
                expect(page.get_by_text("63 %",exact=True)).to_have_count(0)
            supply["snapshot"]=snap
            page.set_viewport_size({"width":390,"height":844})
            page.reload(wait_until="domcontentloaded")
            expect(page.get_by_text("63 %",exact=True)).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            nhl_game={"id":2026020479,"startTimeUTC":"2026-12-07T00:00:00Z","gameState":"FUT",
                "awayTeam":{"abbrev":"EDM","id":22},"homeTeam":{"abbrev":"CHI","id":16}}
            nhl_schedule=json.dumps({"date":DAY,"updated_at":DAY+"T16:55:00Z","games":[nhl_game]})
            sources=dict.fromkeys(("model_core_score_status","model_suite_status","model_suite_checks","model_suite_reviews"))
            sources["schedule"]={"sha256":hashlib.sha256(nhl_schedule.encode()).hexdigest()}
            version="nhl-player-counts-usage-v0.1"
            channels={"core_score":"nhl-final-score-context-5v5-v0.1","score":"nhl-final-score-enriched-v0.2",
                "shots":version,"goals":version,"assists":version,"points":version}
            nhl={"schema_version":1,"version":"nhl-decisions-v1","date":DAY,"updated_at":DAY+"T16:55:00Z",
                "confidence":None,"external_odds":False,"joint_probabilities":None,"candidates":[],"games":{},"limitations":[],
                "source_files":sources,"counts":{"candidates":0,"candidate_games":0,"enabled_channels":0},
                "price_policy":{"version":"nhl-binary-price-v1","target_return":"0.08","uncertainty_adjustment":None},
                "channels":{key:{"model_version":v,"enabled":False,"reason":"Pendiente"} for key,v in channels.items()}}
            def nhl_route(route):
                name=route.request.url.rsplit("/",1)[-1]
                if name=="schedule.json":route.fulfill(body=nhl_schedule,content_type="application/json")
                elif name=="model_decisions.json":route.fulfill(json=nhl)
                else:route.fulfill(status=404,body="")
            page.route("**/data/nhl/*.json",nhl_route)
            page.get_by_role("navigation",name="Liga del Centro de decisiones").get_by_role("link",name="NHL").click()
            expect(page.get_by_role("heading",name="Centro de decisiones",exact=True)).to_be_visible()
            expect(page.locator("#nav-decisions")).to_have_attribute("aria-selected","true")
            expect(page.get_by_text("Modelo en evaluación",exact=True)).to_be_visible()
            expect(page.get_by_text("Sin jugada",exact=True)).to_be_visible()
            expect(page.locator(".dc-game-tile")).to_have_count(1)
            expect(page.locator(".dc-game-tile a")).to_have_attribute("href","partido.html?id=2026020479")
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            page.get_by_role("tab",name="Seguimiento",exact=True).click()
            expect(page.get_by_role("heading",name="Banca y exposición")).to_be_visible()
            page.get_by_role("tab",name="Combinadas",exact=True).click()
            expect(page.get_by_role("button",name="Combinada no habilitada")).to_be_disabled()
            nhl["updated_at"]=DAY+"T13:00:00Z"
            page.reload(wait_until="domcontentloaded")
            expect(page.get_by_text("Datos por verificar",exact=True)).to_be_visible()
            expect(page.locator(".dc-game-tile")).to_have_count(1)

            page.get_by_role("navigation",name="Liga del Centro de decisiones").get_by_role("link",name="NBA").click()
            expect(page.get_by_text("63 %",exact=True)).to_be_visible()
            b.close()
    print("NBA/NHL: navegación, móvil, pronóstico válido y fallos seguros verificados.")

if __name__ == "__main__":
    main()
