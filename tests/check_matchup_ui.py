"""Navegador y datos reales: ejecutar únicamente desde GitHub Actions."""
import copy
import json
import os
import sys
import threading
from datetime import datetime,timezone
from functools import partial
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from update_advanced import aggregate as advanced_aggregate,FIELDS
from update_special_teams import aggregate as special_aggregate,REPORTS
from playwright.sync_api import sync_playwright

OUT=ROOT/'diagnostics/matchup-ui'
GID='2026020310'
CLOCK='2026-11-13T15:00:00Z'

def fixtures():
    game={'id':int(GID),'startTimeUTC':'2026-11-13T23:00:00Z',
          'awayTeam':{'id':14,'abbrev':'TBL','commonName':{'default':'Lightning'},'logo':'https://assets.nhle.com/logos/nhl/svg/TBL_light.svg'},
          'homeTeam':{'id':7,'abbrev':'BUF','commonName':{'default':'Sabres'},'logo':'https://assets.nhle.com/logos/nhl/svg/BUF_light.svg'}}
    schedule={'date':'2026-11-13','games':[game]}
    advanced={'schema_version':1,'time_unit':'seconds','situation':'5on5','source':{'name':'MoneyPuck'},'matchup_data_version':1,'date':schedule['date'],'updated_at':CLOCK,'games':{}}
    special={'schema_version':1,'scope':'special_teams','time_unit':'seconds','sources':[{'name':'NHL'},{'name':'MoneyPuck'}],'matchup_data_version':1,'date':schedule['date'],'updated_at':CLOCK,'games':{}}
    for doc in [advanced,special]:
        doc['games'][GID]={'game_id':GID,'cutoff_exclusive':True,'cutoff_date':'2026-11-13','cutoff_start_time_utc':game['startTimeUTC']}
    for side in ['away','home']:
        abbreviation=game[side+'Team']['abbrev']; history=[];money={};reports={key:{} for key in REPORTS}
        for i in range(1,13):
            gid=f'202602{i:04d}'
            row=dict.fromkeys(FIELDS,0.)
            attack=1.0 if side=='away' else 2.0
            row.update(game_id=gid,date=f'2026-10-{i:02d}',iceTime=3000,xGoalsFor=attack+i/10,
              xGoalsAgainst=2.,flurryAdjustedxGoalsFor=attack+i/10-.1,flurryAdjustedxGoalsAgainst=1.9,
              goalsFor=1.,goalsAgainst=3.,shotsOnGoalFor=20.,shotsOnGoalAgainst=25.,shotAttemptsFor=40.,shotAttemptsAgainst=50.,
              unblockedShotAttemptsFor=30.,unblockedShotAttemptsAgainst=35.,highDangerShotsFor=2.,highDangerShotsAgainst=3.,
              lowDangerShotsFor=20.,lowDangerShotsAgainst=20.,mediumDangerShotsFor=8.,mediumDangerShotsAgainst=12.,
              highDangerxGoalsFor=.5,highDangerxGoalsAgainst=.8,reboundsFor=0.,reboundsAgainst=2.)
            history.append(row)
            reports['powerplay'][gid]={'pp_goals':1.,'pp_opportunities':3.}
            reports['penaltykill'][gid]={'pk_goals_against':1.,'times_shorthanded':4.}
            reports['penalties'][gid]={'penalties_taken':5.,'penalties_drawn':3.}
            for sit in ['5on4','4on5']:
                money[(abbreviation,gid,sit)]={'seconds':300.,'xg':.5,'high_danger':1.,'goals':1.,'sog':4.,'flurry_xg':.45,'rebounds':0.}
        advanced['games'][GID][side]={'team_id':game[side+'Team']['id'],'abbrev':abbreviation,'periods':{}}
        special['games'][GID][side]={'team_id':game[side+'Team']['id'],'abbrev':abbreviation,'periods':{}}
        for period,n in [('season',None),('last10',10),('last5',5)]:
            a=advanced_aggregate(history,n)
            a.update(coverage_verified=True,expected_games=a['sample_games'],expected_game_ids=a['game_ids'])
            advanced['games'][GID][side]['periods'][period]=a
            ids=[r['game_id'] for r in history[-n:]] if n else [r['game_id'] for r in history]
            special['games'][GID][side]['periods'][period]=special_aggregate(ids,n,reports,money,abbreviation)
    return {'schedule':schedule,'advanced':advanced,'special':special}

class Handler(SimpleHTTPRequestHandler):
    current=None
    missing_special=False
    def log_message(self,*args): pass
    def do_GET(self):
        path=urlsplit(self.path).path
        if path=='/__matchup_ui':
            body=(ROOT/'tests/fixtures/matchup-ui.html').read_bytes();mime='text/html; charset=utf-8'
        elif path in ['/__matchup_fixture','/data/nhl/advanced.json','/data/nhl/special_teams.json']:
            if path.endswith('special_teams.json') and self.missing_special:
                self.send_error(404);return
            value={'schedule':self.current['schedule'],'clock':self.current.get('clock',CLOCK),'real':self.current.get('real',False)} if path=='/__matchup_fixture' else self.current['advanced' if path.endswith('advanced.json') else 'special']
            body=json.dumps(value).encode();mime='application/json'
        else: return super().do_GET()
        self.send_response(200);self.send_header('Content-Type',mime);self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)

def main():
    if os.environ.get('GITHUB_ACTIONS')!='true':raise SystemExit('Ejecutar desde GitHub Actions.')
    OUT.mkdir(parents=True,exist_ok=True)
    base=fixtures();Handler.current=copy.deepcopy(base)
    server=ThreadingHTTPServer(('127.0.0.1',0),partial(Handler,directory=str(ROOT)))
    threading.Thread(target=server.serve_forever,daemon=True).start()
    with sync_playwright() as p:
        browser=p.chromium.launch()
        page=browser.new_page(viewport={'width':1100,'height':1000})
        errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
        page.route('https://assets.nhle.com/**',lambda route:route.abort())
        url=f'http://127.0.0.1:{server.server_port}/__matchup_ui'
        root=page.locator('#sap-matchup')
        def load():
            page.goto(url);page.wait_for_function('document.body.dataset.ready === "true"')
            assert root.get_attribute('aria-busy')=='false'
            assert root.locator('h2').inner_text()=='Matchup táctico'
        def value(key):return root.locator(f'[data-metric="{key}"] .mt-left').inner_text()
        try:
            load()
            assert root.get_attribute('data-period')=='last5'
            initial=value('xg')
            root.locator('button[data-period="season"]').click()
            assert value('xg')!=initial
            root.locator('button[data-period="last10"]').click()
            assert root.get_attribute('data-period')=='last10'
            root.locator('button[data-period="last5"]').click()
            root.locator('button[data-direction="away"]').click()
            assert value('xg')!=initial
            assert 'Lightning genera' in root.locator('.mt-primary').inner_text()
            assert value('pp-real')=='12,00'
            assert value('pp-xg')=='6,00'
            for details in root.locator('details').all():details.evaluate('(el)=>el.open=true')
            assert value('rebounds')=='0,00'
            assert value('delta-five').startswith('-') or value('delta-five').startswith('−')
            for width in [1100,736,390,320]:
                page.set_viewport_size({'width':width,'height':1000})
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'),f'Overflow a {width}px'
                assert root.locator('.mt-controls button').evaluate_all('(buttons)=>buttons.every(b=>b.scrollWidth<=b.clientWidth)'),f'Control cortado a {width}px'
                assert root.locator('.mt-left,.mt-right').evaluate_all('''(nodes)=>nodes.filter(el=>el.getClientRects().length).every(el=>{
                    const range=document.createRange();range.selectNodeContents(el);
                    const lines=new Set([...range.getClientRects()].filter(r=>r.width&&r.height).map(r=>Math.round(r.top)));
                    return lines.size<=1;
                })'''),f'Numero o porcentaje partido a {width}px'
                page.screenshot(path=str(OUT/f'sintetico-{width}.png'),full_page=True)
            Handler.current['special']['games'][GID]['home']['periods']['last5']['coverage_verified']=False
            load();assert value('pp-xg')=='—';assert value('xg')!='—'
            Handler.current=copy.deepcopy(base)
            ap=Handler.current['advanced']['games'][GID]['away']['periods']['last5']
            ap['coverage_verified']=False;ap['metrics']['xgf_per60']=99.
            load();root.locator('button[data-direction="away"]').click()
            assert value('xg')=='—'
            Handler.current=copy.deepcopy(base);Handler.missing_special=True
            load();assert value('xg')!='—';assert value('pp-real')=='—'
            Handler.missing_special=False
            # Capturas heredadas sin ampliación: conservar las métricas originales.
            Handler.current=copy.deepcopy(base)
            for side in ['away','home']:
                sample=Handler.current['advanced']['games'][GID][side]['periods']['last5']
                del sample['metrics']['flurry_xgf_per60']
            load();assert value('xg')!='—'
            root.locator('details').filter(has=page.locator('summary',has_text='Rebotes y secuencias')).evaluate('(el)=>el.open=true')
            assert value('flurry-adjusted')=='—'
            # Comprobar también la estructura real generada por el workflow de datos.
            files={key:ROOT/'data/nhl'/filename for key,filename in [
                ('schedule','schedule.json'),('advanced','advanced.json'),('special','special_teams.json')]}
            Handler.current={key:json.loads(path.read_text()) for key,path in files.items()}
            Handler.current.update(real=True,clock=datetime.now(timezone.utc).isoformat())
            real_games=Handler.current['schedule'].get('games',[])
            for i,game in enumerate(real_games[:2]):
                Handler.current['schedule']['games']=[game]
                load()
                root.locator('button[data-period="season"]').click()
                root.locator('button[data-direction="away"]').click()
                root.locator('button[data-period="last10"]').click()
                root.locator('button[data-period="last5"]').click()
                for details in root.locator('details').all():details.evaluate('(el)=>el.open=true')
                assert 'No se pudo preparar el matchup' not in root.inner_text()
                page.screenshot(path=str(OUT/f'real-{game["id"]}.png'),full_page=True)
            assert not errors,errors
            (OUT/'resultado.json').write_text(json.dumps({'status':'passed','widths':[1100,736,390,320],'scenarios':['periodos','ambas_direcciones','unidades_PP','ceros_reales','cobertura_incompleta','PP_ausente','captura_heredada'],'real_game_ids':[str(g['id']) for g in real_games[:2]],'page_errors':errors},indent=2))
        finally:
            if errors:(OUT/'errores.json').write_text(json.dumps(errors,indent=2))
            browser.close();server.shutdown();server.server_close()

if __name__=='__main__':main()
