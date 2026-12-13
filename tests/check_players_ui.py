"""Prueba de navegador y capturas; ejecutar únicamente desde GitHub Actions."""
import copy
import json
import os
from pathlib import Path
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import threading
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'diagnostics/players-ui'


class Handler(SimpleHTTPRequestHandler):
    fixture = None
    game_index = 0
    missing = False
    def log_message(self, *args):
        pass
    def do_GET(self):
        path = urlsplit(self.path).path
        mime = 'application/json'
        if path == '/__players_ui':
            body = (ROOT / 'tests/fixtures/players-ui.html').read_bytes(); mime = 'text/html; charset=utf-8'
        elif path == '/__players_fixture':
            body = json.dumps(dict(schedule=self.fixture['schedule'], clock=self.fixture['clock'], gameIndex=self.game_index)).encode()
        elif path == '/data/nhl/players.json' and self.fixture:
            if self.missing:
                self.send_error(404); return
            body = json.dumps(self.fixture['data']).encode()
        elif path == '/data/nhl/lineups.json' and self.fixture:
            # Solo estructura de navegación con identidades reales. No crea líneas proyectadas de prueba.
            data = dict(schema_version=1, mode='production', date=self.fixture['schedule']['date'], games={})
            for gid, pair in self.fixture['data']['games'].items():
                shell = {k: copy.deepcopy(pair[k]) for k in ['game_id','start_time_utc','observed_at','status']}
                shell['status'] = 'pregame_snapshot'
                for side in ['away','home']:
                    team = pair[side]
                    shell[side] = dict(team_id=team['team_id'], players={pid:dict(p,name=p['name']) for pid,p in team['players'].items()}, groups=[], special_units=[], injuries=[], sources=[], lineup_status='pending')
                data['games'][gid] = shell
            body = json.dumps(data).encode()
        else:
            return super().do_GET()
        self.send_response(200); self.send_header('Content-Type', mime); self.send_header('Content-Length',str(len(body))); self.end_headers(); self.wfile.write(body)


def main():
    if os.environ.get('GITHUB_ACTIONS') != 'true':
        raise SystemExit('Ejecutar las pruebas de interfaz desde GitHub Actions.')
    OUT.mkdir(parents=True, exist_ok=True)
    fixture = json.loads((ROOT/'tests/fixtures/players-ui.json').read_text())
    Handler.fixture = copy.deepcopy(fixture)
    server = ThreadingHTTPServer(('127.0.0.1',0), partial(Handler,directory=str(ROOT)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    report = {'checks':[]}
    with sync_playwright() as p:
        browser=p.chromium.launch();page=browser.new_page(viewport={'width':1100,'height':1000})
        errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
        page.route('https://assets.nhle.com/**',lambda route:route.abort())
        base=f'http://127.0.0.1:{server.server_port}'
        root=page.locator('#sap-players')
        def load():
            page.goto(base+'/__players_ui');page.wait_for_function('document.body.dataset.ready === "true"')
        def choose(tab,player=None,window=None,situation=None):
            root.locator(f'[data-tab="{tab}"]').click()
            if player:root.locator('[data-control="player"]').select_option(player)
            if window:root.locator('[data-control="window"]').select_option(window)
            if situation:root.locator('[data-control="situation"]').select_option(situation)
        try:
            load();assert root.locator('[role="tab"]').count()==7
            choose('stats','8478446');assert '1 apariciones del jugador' in root.locator('.ps-sample').inner_text()
            choose('stats','8483669');assert 'Sin apariciones previas' in root.inner_text()
            assert '—' in root.locator('.ps-kpis').inner_text()
            choose('stats','8478446',situation='4v5')
            assert 'Cero minutos reales' in root.inner_text()
            assert '—' in root.locator('.ps-kpis').inner_text()
            report['checks'].append('Una aparición, sin apariciones y cero minutos reales se distinguen')
            choose('shots','8478446');assert root.locator('.ps-bar-row').count()==1
            choose('form');assert 'se solapan' in root.inner_text()
            choose('props');assert root.locator('[data-control="situation"]').count()==0
            for market in ['shots','points','goals','assists']:
                root.locator('[data-control="market"]').select_option(market)
                assert 'Frecuencia histórica' in root.locator('th').all_inner_texts()
            report['checks'].append('Frecuencias General de tiros, puntos, goles y asistencias')
            Handler.game_index=1;load();root.locator('[data-side="home"]').click()
            choose('stats','8479353','season')
            assert 'Cobertura parcial' in root.inner_text()
            assert 'Diferencia de SOG' in root.inner_text()
            assert root.locator('.ps-kpi').nth(1).locator('strong').inner_text()=='—'
            choose('stats',window='last5')
            assert root.locator('.ps-kpi').nth(1).locator('strong').inner_text()!='—'
            report['checks'].append('Howden: diferencia localizada en temporada; últimos 5 conservados')
            for width in [320,375,768,1100]:
                page.set_viewport_size({'width':width,'height':1000})
                for tab in ['stats','shots','matchup','form','props']:
                    choose(tab,'8479353')
                    for detail in root.locator('details').all():detail.evaluate('(el)=>el.open=true')
                    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1'),f'Desborde {width}/{tab}'
                    assert root.locator('[role="tab"]').evaluate_all('(buttons)=>buttons.every(button=>button.getBoundingClientRect().height<=100)'),f'Pestañas ilegibles a {width}px'
                    root.screenshot(path=str(OUT/f'{tab}-{width}.png'))
            report['checks'].append('Cinco vistas sin desborde y con pestañas legibles a 320/375/768/1100 px')
            Handler.missing=True;load();choose('stats');page.wait_for_function("document.querySelector('#sap-players').innerText.includes('todavía no disponible')",timeout=60000)
            Handler.missing=False
            Handler.fixture['data']['games']['2026020311']['status']='no_pregame_snapshot'
            load();choose('stats');page.wait_for_function("document.querySelector('#sap-players').innerText.includes('Sin captura prepartido')",timeout=60000)
            report['checks'].append('Sin archivo y sin captura: mensajes explícitos')
            # Página completa con datos de producción y los bloques ya existentes.
            Handler.fixture=None
            schedule=json.loads((ROOT/'data/nhl/schedule.json').read_text())
            if schedule['games']:
                page.set_viewport_size({'width':375,'height':1000})
                page.goto(base+f'/partido.html?id={schedule["games"][0]["id"]}')
                page.wait_for_selector('#sap-players[aria-busy="false"]',timeout=60000)
                assert page.locator('#sap-goalies').count()==1
                assert page.locator('#sap-matchup').count()==1
                if root.locator('[data-tab="stats"]').count():choose('stats')
                root.screenshot(path=str(OUT/'partido-real-375.png'))
                report['checks'].append('Ficha real junto a porteros y Matchup táctico')
            # Estado/Vigencia pertenece al panel de Inicio, no al HTML de la ficha.
            page.goto(base+'/index.html')
            health=page.locator('aside .side .health-line',has_text='Rendimiento individual:')
            health.evaluate("el=>{const d=el.closest('details');if(d)d.open=true;}")
            health.wait_for(state='visible',timeout=60000)
            assert health.count()==1,'Debe existir una única fila de rendimiento en Estado/Vigencia de Inicio'
            assert 'G/A/P' in health.inner_text(),'La fila debe identificar las métricas individuales supervisadas'
            page.locator('aside').screenshot(path=str(OUT/'estado-inicio-375.png'))
            report['checks'].append('Rendimiento individual en Estado/Vigencia de Inicio, tras completar la carga')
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
