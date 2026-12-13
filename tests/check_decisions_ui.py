"""Synthetic + production-shell UI checks. Execute only through GitHub Actions."""
import copy
from datetime import datetime, timedelta
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import hashlib
import json
import os
from pathlib import Path
import threading
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright
from decision_test_fixture import make_fixture

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'diagnostics/decision-ui'


class Handler(SimpleHTTPRequestHandler):
    sources={}
    missing=set()
    def log_message(self,*args):pass
    def do_GET(self):
        path=urlsplit(self.path).path
        name=Path(path).stem
        if path.startswith('/data/nhl/') and name in self.sources:
            if name in self.missing or self.sources[name] is None:
                self.send_error(404);return
            raw=json.dumps(self.sources[name]).encode()
            self.send_response(200);self.send_header('Content-Type','application/json')
            self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(raw)))
            self.end_headers();self.wfile.write(raw)
        else:super().do_GET()


def bind_sources(sources):
    data=sources['model_decisions']
    data['source_files']={name:dict(sha256=hashlib.sha256(json.dumps(sources[name]).encode()).hexdigest()) if sources[name] else None
        for name in ('schedule','model_core_score_status','model_suite_status','model_suite_checks','model_suite_reviews')}
    Handler.sources=sources


def main():
    if os.environ.get('GITHUB_ACTIONS')!='true':raise SystemExit('Ejecutar solo desde Actions')
    OUT.mkdir(parents=True,exist_ok=True)
    fixture=make_fixture();bind_sources(copy.deepcopy(fixture['sources']))
    server=ThreadingHTTPServer(('127.0.0.1',0),partial(Handler,directory=str(ROOT)))
    threading.Thread(target=server.serve_forever,daemon=True).start()
    report=dict(checks=[],page_errors=[])
    with sync_playwright() as p:
        browser=p.chromium.launch();page=browser.new_page(viewport=dict(width=1100,height=1000))
        page.on('pageerror',lambda e:report['page_errors'].append(str(e)))
        page.route('https://assets.nhle.com/**',lambda r:r.abort())
        page.clock.install(time=datetime.fromisoformat(fixture['clock']))
        url=f'http://127.0.0.1:{server.server_port}/index.html#decisiones'
        root=page.locator('#sap-decisions')
        navigation_id=0
        def load():
            nonlocal navigation_id
            navigation_id+=1
            # A unique document URL guarantees fresh requests, including after a tab change.
            page.goto(url.replace('#decisiones',f'?decision_test={navigation_id}#decisiones'))
            page.wait_for_selector('#sap-decisions[aria-busy="false"]')
            assert root.get_by_role('tab',name='Ranking',exact=True).get_attribute('aria-selected')=='true'
        def tab(label):root.get_by_role('tab',name=label,exact=True).click()
        try:
            load()
            assert root.get_by_role('heading',name='Centro de decisiones',exact=True).count()==1
            assert root.get_by_role('tab').count()==5
            assert 'Bloque 7' not in root.inner_text()
            assert '60.0%' in root.inner_text()
            assert 'Comparar manualmente' in root.inner_text()
            assert root.locator('[data-decision-candidate]').count()>0
            root.locator('[data-priority]').first.select_option('Alta')
            load()
            assert root.locator('[data-priority]').first.input_value()=='Alta'
            root.get_by_role('button',name='Ver análisis').first.click()
            assert root.get_by_role('tab',name='Análisis',exact=True).get_attribute('aria-selected')=='true'
            assert 'b'*40 in root.inner_text()
            root.get_by_text('Método de precios y limitaciones',exact=True).click()
            assert '1.08 / p' in root.inner_text()
            report['checks'].append('Cinco pestañas, navegación aprobada, precio decimal y evidencia; todos los datos son sintéticos')
            root.get_by_role('tab',name='Análisis',exact=True).focus();page.keyboard.press('ArrowRight')
            assert root.get_by_role('tab',name='Props',exact=True).get_attribute('aria-selected')=='true'
            assert 'DNP no es un cero' in root.inner_text()
            tab('Combinadas');assert 'Probabilidad conjunta' in root.inner_text()
            assert root.get_by_role('button',name='Combinada no habilitada').is_disabled()
            assert 'no se multiplican' in root.inner_text().lower()
            report['checks'].append('Teclado, props condicionales y combinada sin probabilidad conjunta bloqueada')
            tab('Seguimiento')
            page.locator('#dc-bank-form [name=bank]').fill('100')
            page.locator('#dc-bank-form [name=cap]').fill('3')
            root.get_by_role('button',name='Guardar configuración manual').click()
            form=page.locator('#dc-entry-form')
            form.locator('[name=selection]').fill('TEST SINTÉTICO · no es una recomendación')
            form.locator('[name=amount]').fill('1');form.locator('[name=odds]').fill('2')
            form.locator('[name=game_ids]').fill('2026020999')
            root.get_by_role('button',name='Guardar operación manual').click()
            assert root.locator('[data-settle]').count()==1
            root.get_by_role('button',name='Confirmar liquidación manual').click()
            assert root.locator('[data-settle]').count()==0
            assert 'Ganada' in root.inner_text()
            load();tab('Seguimiento');assert 'TEST SINTÉTICO' in root.inner_text()
            assert '101.00' in root.inner_text()
            with page.expect_download() as download:
                root.get_by_role('button',name='Exportar copia',exact=True).click()
            saved=download.value.path();backup=json.loads(Path(saved).read_text())
            assert len(backup['entries'])==len(backup['settlements'])==1
            assert fixture['sources']['model_suite_reviews']==Handler.sources['model_suite_reviews']
            report['checks'].append('Registro, liquidación única, persistencia y exportación manual sin activar modelos')
            # Revoked approval must hide values even when the derivative file still contains them.
            tab('Ranking')
            assert root.locator('[data-decision-candidate]').count()>0
            Handler.sources['model_suite_reviews']['channels']={}
            load()
            assert '60.0%' not in root.inner_text()
            assert root.locator('[data-decision-candidate]').count()==0
            assert 'Fuentes del Centro de decisiones cambiadas o sin verificar' in root.locator('#dc-status').inner_text()
            tab('Seguimiento')
            assert root.locator('[data-journal-entry]').count()==1
            assert 'TEST SINTÉTICO' in root.inner_text()
            # Even a coherent source digest cannot substitute a revoked explicit review.
            revoked=copy.deepcopy(fixture['sources'])
            revoked['model_suite_reviews']['channels']={}
            bind_sources(revoked);load()
            assert root.locator('[data-decision-candidate]').count()==0
            assert 'Revisión del modelo suspendida o pendiente' in root.locator('#dc-status').inner_text()
            report['checks'].append('Retirada de revisión y discrepancia de huellas bloquean precios anteriores')
            pending=copy.deepcopy(fixture['sources'])
            pending['model_core_score_status']['public_predictions_enabled']=False
            pending['model_suite_reviews']['channels']={}
            pending['model_decisions']['candidates']=[]
            pending['model_decisions']['counts']=dict(candidates=0,candidate_games=0,enabled_channels=0)
            for c in pending['model_decisions']['channels'].values():c.update(enabled=False,reason='Validación pendiente')
            bind_sources(pending);load()
            assert 'Modelo en evaluación' in root.inner_text()
            assert 'Las pruebas siguen en curso' in root.inner_text()
            assert root.locator('[data-decision-candidate]').count()==0
            for width in (320,375,768,1100):
                page.set_viewport_size(dict(width=width,height=1000));load()
                for label in ('Ranking','Análisis','Props','Combinadas','Seguimiento'):
                    tab(label)
                    for detail in root.locator('details').all():detail.evaluate('(el)=>el.open=true')
                    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),f'Desborde {width}/{label}'
                    assert root.get_by_role('tab').evaluate_all('(bs)=>bs.every(b=>b.getBoundingClientRect().height<=100)')
                    root.screenshot(path=str(OUT/f'{label.lower()}-{width}.png'))
            report['checks'].append('Cinco pestañas sin desborde a 320/375/768/1100 px')
            # Same responsive checks with published synthetic prices and long evidence.
            bind_sources(copy.deepcopy(fixture['sources']))
            page.set_viewport_size(dict(width=320,height=1000));load()
            root.get_by_role('button',name='Ver análisis').first.click()
            for detail in root.locator('details').all():detail.evaluate('(el)=>el.open=true')
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
            root.screenshot(path=str(OUT/'evidencia-sintetica-320.png'))
            Handler.missing={'model_decisions'};load()
            assert 'no disponible' in root.inner_text()
            assert root.locator('[data-decision-candidate]').count()==0
            tab('Seguimiento');assert 'TEST SINTÉTICO' in root.inner_text()
            Handler.missing=set()
            page.goto(url.replace('#decisiones','#jornada'))
            page.wait_for_selector('#games-list .game')
            assert page.locator('#decision-panel').is_hidden()
            page.get_by_role('link',name='Ver seguimiento completo',exact=True).click()
            assert root.get_by_role('tab',name='Seguimiento',exact=True).get_attribute('aria-selected')=='true'
            line=page.locator('.health-line').filter(has_text='Centro de decisiones')
            line.evaluate("el=>{const d=el.closest('details');if(d)d.open=true;}")
            line.wait_for()
            assert 'cuotas' in line.inner_text().lower()
            report['checks'].append('Ausencia de datos sin fuga; Jornada, Mi seguimiento y Estado/Vigencia integrados')
            late=datetime.fromisoformat(fixture['clock'])+timedelta(hours=3)
            page.clock.set_fixed_time(late);load()
            assert '60.0%' not in root.inner_text()
            assert root.locator('[data-decision-candidate]').count()==0
            assert not report['page_errors'],report['page_errors']
            report['checks'].append('Retirada de precios al vencer el estado o alcanzar el inicio')
            page.evaluate("localStorage.setItem('sap:nhl:decision-journal:v1','{broken')")
            load();tab('Seguimiento')
            assert 'No se pudo leer el registro' in root.inner_text()
            assert page.evaluate("localStorage.getItem('sap:nhl:decision-journal:v1')")=='{broken'
            report['checks'].append('Un registro local ilegible se conserva sin sobrescribir')
            report['status']='passed'
        except Exception as e:
            report.update(status='failed',error=str(e));page.screenshot(path=str(OUT/'error.png'),full_page=True);raise
        finally:
            (OUT/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
            browser.close();server.shutdown()


if __name__=='__main__':main()
