"""Controles, avisos y diseño móvil: ejecutar únicamente en GitHub Actions."""
import copy
import json
import os
from pathlib import Path
import sys
import threading
from datetime import timedelta
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from lineup_data import build_document, combine_team, dfo_observation, espn_observation, instant, nhl_observation, registry

OUT = ROOT / "diagnostics/lineups-ui"


def fixture():
    f = json.loads((ROOT / "tests/fixtures/lineup-sources.json").read_text(encoding="utf-8"))
    game = f["game"]
    now, start = instant(f["observed_at"]) + timedelta(minutes=1), instant(game["startTimeUTC"])
    teams = {}
    for side, other in (("away", "home"), ("home", "away")):
        players = registry(f["rosters"][side])
        sources = [dfo_observation(f["dfo"][side],f["metadata"]["dfo_"+side],game[side+"Team"],players,now,start),
                   nhl_observation(f["article_text"],f["metadata"]["nhl"],game[side+"Team"],game[other+"Team"],players,now,start),
                   espn_observation(f["espn"],f["metadata"]["espn"],game[side+"Team"],players,now,start)]
        teams[side] = combine_team(game[side+"Team"],players,sources)
    schedule = {"date":"2026-11-13","games":[game]}
    data = build_document(schedule,{str(game["id"]):teams},now=now)
    data["mode"]="production"
    return {"schedule":schedule,"data":data,"clock":now.isoformat()}


class Handler(SimpleHTTPRequestHandler):
    current = None
    missing = False
    def log_message(self,*args):
        pass
    def do_GET(self):
        path=urlsplit(self.path).path
        if path=='/__lineups_ui':
            body=(ROOT/'tests/fixtures/lineups-ui.html').read_bytes();mime='text/html; charset=utf-8'
        elif path=='/__lineups_fixture':
            body=json.dumps({'schedule':self.current['schedule'],'clock':self.current['clock']}).encode();mime='application/json'
        elif path=='/data/nhl/lineups.json' and self.current is not None:
            if self.missing:
                self.send_error(404);return
            body=json.dumps(self.current['data']).encode();mime='application/json'
        else:
            return super().do_GET()
        self.send_response(200);self.send_header('Content-Type',mime);self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)


def main():
    if os.environ.get('GITHUB_ACTIONS')!='true':
        raise SystemExit('Ejecutar la prueba de interfaz desde GitHub Actions.')
    OUT.mkdir(parents=True,exist_ok=True)
    base=fixture();Handler.current=copy.deepcopy(base)
    server=ThreadingHTTPServer(('127.0.0.1',0),partial(Handler,directory=str(ROOT)))
    threading.Thread(target=server.serve_forever,daemon=True).start()
    report={'checks':[]}
    with sync_playwright() as playwright:
        browser=playwright.chromium.launch()
        page=browser.new_page(viewport={'width':1100,'height':1000})
        errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        page.route('https://assets.nhle.com/**',lambda route:route.abort())
        url=f'http://127.0.0.1:{server.server_port}/__lineups_ui'
        root=page.locator('#sap-players')
        def load():
            page.goto(url);page.wait_for_function('document.body.dataset.ready === "true"')
            assert root.get_attribute('aria-busy')=='false'
            assert 'bloque 5' not in root.locator('h2').inner_text().lower()
        try:
            load()
            assert root.locator('[data-group^="f"]').count()==4
            assert root.locator('[data-group^="d"]').count()==3
            root.locator('[data-group="f1"] .lp-person').first.click()
            assert root.locator('.lp-selected').is_visible()
            root.locator('.lp-close').click()
            root.locator('details[data-units="pp"] > summary').click()
            assert root.locator('[data-group="pp1"] .lp-person').count()==5
            root.locator('details[data-units="pk"] > summary').click()
            assert root.locator('[data-group="pk1"] .lp-person').count()==4
            root.locator('[data-side="home"]').click()
            root.locator('[data-tab="injuries"]').click()
            chytil=root.locator('[data-injury-id="8480078"]')
            assert 'Por verificar' in chytil.inner_text()
            assert 'Baja publicada' not in chytil.locator('.lp-badge').inner_text()
            chytil.locator('summary').click()
            assert 'ESPN' in chytil.inner_text()
            report['checks'].append('Controles, roles especiales y lesión en disputa')
            root.screenshot(path=str(OUT/'bajas-desktop.png'))
            for width in [320,375,768,1100]:
                page.set_viewport_size({'width':width,'height':1000});load()
                for detail in root.locator('details').all():detail.evaluate('(el)=>el.open=true')
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1'),f'Desborde horizontal a {width}px'
                root.screenshot(path=str(OUT/f'alineaciones-{width}.png'))
            report['checks'].append('Sin desborde a 320, 375, 768 y 1100 px')
            Handler.missing=True;load()
            assert 'Alineaciones y bajas no disponibles' in root.inner_text()
            Handler.missing=False
            Handler.current=copy.deepcopy(base)
            pair=next(iter(Handler.current['data']['games'].values()))
            pair['status']='no_pregame_snapshot';load()
            assert 'Sin captura prepartido' in root.inner_text()
            report['checks'].append('Archivo ausente y ausencia de captura previa')
            # Comprobación del encuentro real de producción y su integración con los bloques previos.
            schedule=json.loads((ROOT/'data/nhl/schedule.json').read_text())
            data=json.loads((ROOT/'data/nhl/lineups.json').read_text())
            Handler.current={'schedule':schedule,'data':data,'clock':data['updated_at']}
            if schedule['games']:
                gid=str(schedule['games'][0]['id'])
                page.set_viewport_size({'width':375,'height':1000})
                page.goto(f'http://127.0.0.1:{server.server_port}/partido.html?id={gid}')
                page.wait_for_selector('#sap-players[aria-busy="false"]',timeout=60000)
                assert page.locator('#sap-matchup').count()==1
                assert page.locator('#sap-goalies').count()==1
                root.screenshot(path=str(OUT/'partido-real-375.png'))
                report['checks'].append('Sección real junto a porteros y Matchup táctico')
            assert not errors,errors
            report['status']='passed'
        except Exception as error:
            report.update(status='failed',error=str(error));page.screenshot(path=str(OUT/'error.png'),full_page=True);raise
        finally:
            report['page_errors']=errors
            (OUT/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
            browser.close();server.shutdown()


if __name__=='__main__':
    main()
