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
        elif not self.production and path in {'/data/nhl/model_status.json','/data/nhl/model_shadow.json','/data/nhl/model_goals_status.json','/data/nhl/model_goals_shadow.json','/data/nhl/model_totals_status.json','/data/nhl/model_totals_shadow.json','/data/nhl/model_risk.json','/data/nhl/model_suite_status.json','/data/nhl/model_core_score_status.json'}:
            name={'/data/nhl/model_status.json':'status','/data/nhl/model_shadow.json':'ledger','/data/nhl/model_goals_status.json':'goal_status','/data/nhl/model_goals_shadow.json':'goal_ledger','/data/nhl/model_totals_status.json':'totals_status','/data/nhl/model_totals_shadow.json':'totals_ledger','/data/nhl/model_risk.json':'risk','/data/nhl/model_suite_status.json':'suite','/data/nhl/model_core_score_status.json':'core'}[path]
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
    original['goal_status']=dict(schema_version=1,phase='shadow_goals_evaluation',model_version='nhl-goals-final-context-5v5-v0.1',
        scope='official_final_score_including_ot_so',date=original['schedule']['date'],updated_at=original['clock'],
        validation_status='Validación pendiente',evaluation_kind='prospective_published_predictions_only',
        counts=dict(registered=0,frozen=0,evaluated=0,publication_errors=0,review_cases=0),latest_training_games=23,
        confidence=None,prediction_interval=None,over_under_probabilities=None,
        evaluation=dict(n_oos=0,n_dates=0,mae_model=None,mae_baseline_mean=None,mae_baseline_median=None,
                        brier=None,calibration=None,confidence=None,prediction_interval=None))
    original['goal_ledger']=dict(schema_version=1,model_version=original['goal_status']['model_version'],
        scope=original['goal_status']['scope'],updated_at=original['clock'],games={})
    original.update(json.loads((ROOT/'tests/fixtures/totals-risk.json').read_text()))
    original['suite']=json.loads((ROOT/'tests/fixtures/model-suite.json').read_text())
    original['core']=json.loads((ROOT/'tests/fixtures/core-score.json').read_text())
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
            choose('Goles')
            assert root.locator('.md-goals-tracking .md-stat strong').all_inner_texts()==['0','0','0']
            Handler.missing={'goal_ledger'};load();choose('Goles')
            assert root.locator('.md-goals-tracking .md-stat strong').all_inner_texts()==['—','—','—']
            assert 'Falta el registro' in root.inner_text()
            Handler.missing=set();load()
            fake_goals=copy.deepcopy(original)
            goal_gid=str(fake_goals['schedule']['games'][0]['id'])
            fake_goals['goal_status']['counts']['registered']=1
            fake_goals['goal_ledger']['games'][goal_gid]={'frozen':False,'publication':None,'publication_status':'awaiting_commit_verification',
                'prediction':{'game_id':goal_gid,'start_time_utc':'2026-11-14T03:00:00Z','home_team_id':54,'away_team_id':18,
                              'expected_goals':{'home':3.42,'away':2.12,'total':5.54}}}
            Handler.fixture=fake_goals;load()
            for tab in ['Goles','Fiabilidad']:
                choose(tab)
                assert '3.42' not in root.inner_text()
                assert '5.54' not in root.inner_text()
            Handler.fixture=copy.deepcopy(original)
            Handler.fixture['goal_status']['counts']['registered']=5;load();choose('Goles')
            assert 'no coinciden' in root.inner_text()
            assert root.locator('.md-goals-tracking .md-stat strong').all_inner_texts()==['—','—','—']
            Handler.fixture=copy.deepcopy(original);load();choose('Fiabilidad')
            assert 'Goles · MAE prospectivo' in root.inner_text()
            assert root.locator('.md-goals-tracking .md-stat strong').all_inner_texts()==['0','0','0']
            report['checks'].append('Goles: ceros reales, archivo ausente, incoherencia y cifras experimentales ocultas')
            choose('Mercados')
            assert root.locator('.md-totals-tracking .md-stat strong').all_inner_texts()==['0','0','0']
            assert '25 partidos' in root.locator('.md-totals-tracking').inner_text()
            Handler.missing={'totals_ledger'};load();choose('Mercados')
            assert root.locator('.md-totals-tracking .md-stat strong').all_inner_texts()==['—','—','—']
            Handler.missing=set();load();choose('Escenarios')
            assert 'Riesgo y cobertura' in root.inner_text()
            assert 'Dos alineaciones proyectadas no confirman' in root.inner_text()
            assert 'Sin pronóstico' in root.inner_text()
            Handler.missing={'risk'};load();choose('Escenarios')
            assert 'Contexto de riesgo no disponible' in root.inner_text()
            Handler.missing=set();load()
            report['checks'].append('Totales y riesgo: ceros reales, muestras, archivos ausentes y efectos sin cuantificar')
            choose('Jugadores')
            assert 'Jugador sintético de prueba' in root.inner_text()
            assert 'Proyectado' in root.inner_text()
            assert root.locator('#model-player-selector').count()==1
            assert root.locator('.md-player-card').count()==1
            assert root.locator('.md-player-card table').count()==0
            two=copy.deepcopy(original);gid=str(two['schedule']['games'][0]['id'])
            extra_player=copy.deepcopy(two['suite']['games'][gid]['players'][0]);extra_player.update(player_id='999002',name='Segundo jugador sintético')
            two['suite']['games'][gid]['players'].append(extra_player)
            Handler.fixture=two;load();choose('Jugadores')
            root.locator('#model-player-selector').select_option('999002')
            assert 'Segundo jugador sintético' in root.locator('.md-player-card').inner_text()
            Handler.fixture=copy.deepcopy(original);load();choose('Jugadores')

            assert 'Condicionales a participar' in root.inner_text()
            props=copy.deepcopy(original);player_game=props['suite']['games'][gid]
            pid=player_game['players'][0]['player_id']
            player_game['registered_channels']=['shots']
            player_game['forecasts']['shots']=dict(training_games=25,scenario_count=0,extrapolations=0,publication_verified=True)
            player_game['experimental_player_forecasts']={'shots':{pid:dict(
                mean=2.26,probabilities={'1.5':.66,'2.5':.3939,'3.5':.193},conditional_on_participation=True)}}
            props['suite']['counts']['shots']['registered']=1
            Handler.fixture=props;load();choose('Jugadores')
            card=root.locator('.md-player-card')
            assert 'Experimental · Media: 2.26' in card.inner_text()
            assert 'Over 2.5: 39.39% / Under 2.5: 60.61%' in card.inner_text()
            assert card.get_by_text('Probabilidad: — · Sin pronóstico verificado',exact=True).count()==3
            player_game['forecasts']['shots']['publication_verified']=False
            load();choose('Jugadores')
            assert card.get_by_text('Probabilidad: — · Sin pronóstico verificado',exact=True).count()==4
            Handler.fixture=copy.deepcopy(original);load()
            report['checks'].append('Probabilidades individuales experimentales solo con pronóstico prepartido verificado')
            choose('Mercados')
            for label in ['-1.5 · final','+1.5 · final']:
                assert label in root.inner_text()
            assert root.locator('.md-suite-tracking[data-channel="score"] .md-stat strong').all_inner_texts()==['0','0','0']
            Handler.missing={'suite'};load();choose('Jugadores')
            assert 'Seguimiento ampliado no disponible' in root.inner_text()
            assert 'Jugador sintético de prueba' not in root.inner_text()
            Handler.missing=set();load();choose('Escenarios')
            assert 'TOI hipotético' in root.inner_text()
            assert 'no efectos causales' in root.inner_text()
            fake_suite=copy.deepcopy(original)
            gid=str(fake_suite['schedule']['games'][0]['id'])
            fake_suite['suite']['games'][gid]['published_forecasts']={'score':{'prediction':{'probabilities':{'home_win':.6291},'means':{'total':6.7291}}}}
            Handler.fixture=fake_suite;load()
            for tab in ['Resumen','Goles','Mercados','Escenarios']:
                choose(tab);assert '63%' not in root.inner_text();assert '6.7291' not in root.inner_text()
            Handler.fixture=copy.deepcopy(original);load()
            report['checks'].append('Ampliación: puck line, totales por equipo, jugadores condicionales, muestras, escenarios y bloqueo de cifras sin revisión')
            choose('Mercados')
            assert root.locator('.md-core-tracking .md-stat strong').all_inner_texts()==['1','0','0']
            assert 'Historial con resultado verificable: 25' in root.locator('.md-core-tracking').inner_text()
            assert 'No requiere datos individuales de los 18 jugadores' in root.inner_text()
            Handler.missing={'core'};load();choose('Mercados')
            assert 'Marcador base no disponible' in root.locator('.md-core-tracking').inner_text()
            assert root.locator('.md-suite-tracking').count()==1
            Handler.missing=set();load()
            fake_core=copy.deepcopy(original);gid=str(fake_core['schedule']['games'][0]['id'])
            fake_core['core']['games'][gid]['published_forecast']={'prediction':{'probabilities':{'home_win':.6291},'means':{'total':6.7291}}}
            Handler.fixture=fake_core;load()
            for tab in ['Resumen','Goles','Mercados']:
                choose(tab);assert '63%' not in root.inner_text();assert '6.7291' not in root.inner_text()
            experimental=copy.deepcopy(original)
            game=experimental['core']['games'][gid]
            game.update(registered=True,publication_verified=True,experimental_market_probabilities=dict(
                home_win=.4974,home_minus_1_5=.3189,home_plus_1_5=.6768,away_minus_1_5=.3232,away_plus_1_5=.6811,
                total_over_4_5=.7744,total_over_5_5=.59,total_over_6_5=.4585,
                home_over_1_5=.8,home_over_2_5=.6,home_over_3_5=.39,
                away_over_1_5=.81,away_over_2_5=.61,away_over_3_5=.4))
            experimental['core']['counts']['registered']=1
            game['experimental_goal_means']=dict(away=3.19,home=2.75,total=5.94)
            Handler.fixture=experimental;load();choose('Mercados')
            markets=root.get_by_role('table').first
            rows=markets.locator('tbody tr')
            assert rows.count()==24
            assert rows.locator('td:nth-child(3)').all_inner_texts()==['Experimental']*24
            for index,pct in [(0,'49.74%'),(1,'50.26%'),(2,'31.89%'),(4,'32.32%'),(8,'59.00%'),(9,'41.00%'),(14,'61.00%'),(15,'39.00%')]:
                assert rows.nth(index).locator('td').nth(1).inner_text()==pct
            choose('Resumen')
            assert root.locator('.md-prob').all_inner_texts()==['50.26%','49.74%']
            assert 'Pronóstico prepartido experimental del marcador base' in root.inner_text()
            choose('Goles')
            goal_cards=root.locator('#model-panel-view .md-stats').first.locator('strong')
            assert goal_cards.all_inner_texts()==['3.2','2.8','5.9']
            assert 'Pronóstico prepartido experimental del marcador base' in root.inner_text()
            game['publication_verified']=False
            load()
            assert root.locator('.md-prob').all_inner_texts()==['—','—']
            choose('Mercados')
            assert rows.locator('td:nth-child(2)').all_inner_texts()==['—']*24
            choose('Goles')
            assert goal_cards.all_inner_texts()==['—','—','—']
            Handler.fixture=copy.deepcopy(original);load()
            report['checks'].append('Marcador base: porcentajes experimentales de Resumen y Mercados con publicación prepartido verificada')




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
            choose('Mercados')
            for line in ['4.5','5.5','6.5']:
                for direction in ['Over','Under']:
                    row=root.locator('tr').filter(has_text=direction+' '+line+' · final')
                    assert row.count()==1
                    assert row.locator('td').nth(1).inner_text()=='—'
                    assert 'Candidato experimental' in row.inner_text()
            report['checks'].append('Totales 4.5/5.5/6.5 identificados como candidatos con probabilidades ocultas')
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
            page.goto(base+'/index.html')
            goal_health=page.locator('.health-line').filter(has_text='Proyección de goles')
            goal_health.evaluate("el=>{const d=el.closest('details');if(d)d.open=true;}")
            goal_health.wait_for(timeout=60000)
            assert 'MAE' in goal_health.inner_text()
            goal_health.screenshot(path=str(OUT/'estado-goles-375.png'))
            report['checks'].append('Estado/Vigencia incluye la fila independiente de goles y MAE')
            totals_health=page.locator('.health-line').filter(has_text='Modelo predictivo')
            totals_health.evaluate("el=>{const d=el.closest('details');if(d)d.open=true;}")
            assert 'Totales 4.5/5.5/6.5' in totals_health.inner_text()
            assert 'nhl-totals-final-context-5v5-v0.1' in totals_health.inner_text()
            totals_health.screenshot(path=str(OUT/'estado-totales-375.png'))
            report['checks'].append('Estado/Vigencia identifica el candidato de totales con Brier y calibración pendientes')
            # Esta sección usa datos reales de producción a propósito (integración
            # con index.html/partido.html), así que el detalle depende de la
            # vigencia: con datos frescos (≤90 min) incluye «Brier por línea» y
            # con datos vencidos la interfaz muestra el respaldo «pendientes de
            # verificar». Ambos estados son válidos y no deben hacer fallar la CI
            # según la hora; el texto exacto de cada estado se fija con datos
            # sintéticos en tests/test_totals_risk_health.mjs,
            # tests/test_suite_health.mjs y tests/test_core_score_health.mjs.
            auto_totals=page.locator('.health-line').filter(has_text='Totales de goles')
            auto_totals.evaluate("el=>{const d=el.closest('details');if(d)d.open=true;}")
            auto_totals.wait_for(timeout=60000)
            auto_totals_text=auto_totals.inner_text()
            assert 'Totales 4.5/5.5/6.5' in auto_totals_text
            assert 'Brier por línea:' in auto_totals_text or 'registro y métricas pendientes de verificar' in auto_totals_text,auto_totals_text
            auto_totals.screenshot(path=str(OUT/'estado-totales-auto-375.png'))
            risk_health=page.locator('.health-line').filter(has_text='Riesgo del modelo')
            risk_health.evaluate("el=>{const d=el.closest('details');if(d)d.open=true;}")
            risk_health.wait_for(timeout=60000)
            assert 'confianza' in risk_health.inner_text()
            risk_health.screenshot(path=str(OUT/'estado-riesgo-375.png'))
            report['checks'].append('Estado/Vigencia identifica totales automáticos y contexto de riesgo')


            # Mismo patrón que «Totales de goles»: frescos muestran «confianza»
            # y vencidos muestran su texto de respaldo exacto.
            fallbacks={'Marcador ampliado':'Capturas, resultados oficiales y validación pendientes de verificar.',
                       'Props modeladas':'Capturas, resultados oficiales y validación pendientes de verificar.',
                       'Escenarios del modelo':'Capturas, resultados oficiales y validación pendientes de verificar.',
                       'Marcador base':'Contexto, 5v5, capturas y validación pendientes de verificar.'}
            for title,fallback in fallbacks.items():
                line=page.locator('.health-line').filter(has_text=title);line.evaluate("el=>{const d=el.closest('details');if(d)d.open=true;}");line.wait_for(timeout=60000)
                line_text=line.inner_text()
                assert 'confianza' in line_text.lower() or fallback in line_text,f'{title}: {line_text}'
                line.screenshot(path=str(OUT/(title.lower().replace(' ','-')+'-375.png')))
            report['checks'].append('Estado/Vigencia supervisa todas las salidas ampliadas')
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
