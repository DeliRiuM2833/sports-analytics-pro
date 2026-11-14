"""Prueba visual de la interfaz del modelo: ejecutar solo desde Actions."""
import copy
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import threading
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'diagnostics/model-ui'


class Handler(SimpleHTTPRequestHandler):
    fixture=None
    missing=set()
    production=False
    def log_message(self,*args):
        pass
    def do_GET(self):
        path=urlsplit(self.path).path
        mime='application/json'
        if path=='/__model_ui':
            body=(ROOT/'tests/fixtures/model-ui.html').read_bytes();mime='text/html; charset=utf-8'
        elif path=='/__model_fixture':
            body=json.dumps(dict(clock=self.fixture['clock'],schedule=self.fixture['schedule'])).encode()
        elif not self.production and path in {'/data/nhl/model_status.json','/data/nhl/model_shadow.json'}:
            name='status' if path.endswith('model_status.json') else 'ledger'
            if name in self.missing:
                self.send_error(404);return
            body=json.dumps(self.fixture[name]).encode()
        else:
            return super().do_GET()
        self.send_response(200);self.send_header('Content-Type',mime);self.send_header('Cache-Control','no-store')
        self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)


def main():
    if os.environ.get('GITHUB_ACTIONS')!='true':
        raise SystemExit('Ejecutar la prueba de interfaz desde GitHub Actions.')
    OUT.mkdir(parents=True,exist_ok=True)
    original=json.loads((ROOT/'tests/fixtures/model-ui.json').read_text())
    Handler.fixture=copy.deepcopy(original)
    server=ThreadingHTTPServer(('127.0.0.1',0),partial(Handler,directory=str(ROOT)))
    threading.Thread(target=server.serve_forever,daemon=True).start()
    report={'checks':[]}
    with sync_playwright() as p:
        browser=p.chromium.launch();page=browser.new_page(viewport={'width':1100,'height':1000})
        errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
        page.route('https://assets.nhle.com/**',lambda route:route.abort())
        base=f'http://127.0.0.1:{server.server_port}'
        root=page.locator('#sap-model')
        def load():
            page.goto(base+'/__model_ui');page.wait_for_function('document.body.dataset.ready === "true"')
        def choose(name):
            root.get_by_role('tab',name=name,exact=True).click()
        try:
            load()
            assert root.get_by_role('heading',name='Modelo predictivo',exact=True).count()==1
            assert root.get_by_role('tab').count()==6
            assert 'Bloque 6' not in root.inner_text()
            assert root.locator('.md-prob').all_inner_texts()==['—','—']
            assert page.locator('#prior-analysis').count()==1
            root.get_by_role('tab',name='Resumen',exact=True).focus()
            page.keyboard.press('ArrowRight')
            assert root.get_by_role('tab',name='Goles',exact=True).get_attribute('aria-selected')=='true'
            report['checks'].append('Título, seis pestañas, teclado y contenido anterior conservado')
            choose('Fiabilidad')
            assert root.locator('.md-stats .md-stat').nth(2).locator('strong').inner_text()=='0'
            assert root.locator('.md-stats .md-stat').nth(0).locator('strong').inner_text()=='—'
            assert 'No aplica' in root.inner_text()
            report['checks'].append('Cero evaluados real; Brier ausente y MAE no aplicable')
            # Valor sintético de prueba: comprueba que una estimación experimental no se filtre a la ficha.
            fake=copy.deepcopy(original)
            gid=str(fake['schedule']['games'][0]['id'])
            fake['status']['counts']['shadow_predictions']=1
            fake['ledger']['games'][gid]={'prediction':{'game_id':gid,'start_time_utc':'2026-11-14T03:00:00Z',
              'home_team_id':54,'away_team_id':18,'generated_at':'2026-11-14T02:30:00Z','p_home':.62,'p_away':.38},
              'frozen':False,'publication':None,'publication_status':'awaiting_commit_verification'}
            Handler.fixture=fake;load()
            for tab in ['Resumen','Mercados']:
                choose(tab);assert '62%' not in root.inner_text();assert '38%' not in root.inner_text()
            report['checks'].append('Los porcentajes experimentales permanecen ocultos')
            Handler.fixture=copy.deepcopy(original)
            for width in [320,375,768,1100]:
                page.set_viewport_size({'width':width,'height':1000});load()
                for tab in ['Resumen','Goles','Mercados','Jugadores','Escenarios','Fiabilidad']:
                    choose(tab)
                    for detail in root.locator('details').all():
                        detail.evaluate('(el)=>el.open=true')
                    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1'),f'Desborde {width}/{tab}'
                    assert root.get_by_role('tab').evaluate_all('(buttons)=>buttons.every(b=>b.getBoundingClientRect().height<=100)'),f'Pestañas ilegibles {width}'
                    root.screenshot(path=str(OUT/f'{tab.lower()}-{width}.png'))
            report['checks'].append('Seis vistas sin desborde a 320/375/768/1100 px')
            Handler.missing={'ledger'};load()
            assert 'Falta el registro' in root.locator('[role="status"]').inner_text()
            choose('Fiabilidad');assert root.locator('.md-stats .md-stat').nth(2).locator('strong').inner_text()=='—'
            Handler.missing=set();root.get_by_role('button',name='Volver a leer datos').click()
            page.wait_for_function('document.querySelector("#sap-model [role=status]").hidden === true')
            report['checks'].append('Archivo ausente, conteos desconocidos y recuperación por lectura')
            Handler.fixture['status']['counts']['shadow_predictions']=5;load()
            assert 'no coinciden' in root.locator('[role="status"]').inner_text()
            report['checks'].append('Registro y estado de versiones incoherentes se señalan')
            Handler.production=True
            schedule=json.loads((ROOT/'data/nhl/schedule.json').read_text())
            if schedule['games']:
                page.set_viewport_size({'width':375,'height':1000})
                page.goto(base+'/partido.html?id='+str(schedule['games'][0]['id']))
                page.wait_for_selector('#sap-model[aria-busy="false"]',timeout=60000)
                assert page.locator('#match-content > article').count()>=1
                assert 'No se pudo abrir el partido' not in page.locator('#match-content').inner_text()
                root.screenshot(path=str(OUT/'partido-real-375.png'))
                report['checks'].append('Integración en la ficha real junto al contenido existente')
            assert not errors,errors
            report['status']='passed'
        except Exception as error:
            report.update(status='failed',error=str(error))
            page.screenshot(path=str(OUT/'error.png'),full_page=True)
            raise
        finally:
            report['page_errors']=errors
            (OUT/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
            browser.close();server.shutdown()


if __name__=='__main__':
    main()
