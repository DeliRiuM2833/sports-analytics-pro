"""Seguimiento independiente de marcador ampliado y conteos de jugadores."""
import argparse
import copy
from datetime import datetime,timedelta,timezone
import json
import math
import os
from pathlib import Path
import re
from zoneinfo import ZoneInfo

from audit_model_history import decode_document,git,instant
from build_goals_candidate import registry_label_publications
from build_model_candidate import assert_fixture,checked_label,identity
from model_goals import fingerprint
import model_score_suite as score_model
import model_winner_ablation as winner_ablation
import model_player_suite as player_model
from model_suite_inputs import extract,read_source
from model_suite_metrics import aggregate
from model_suite_results import VERSION as RESULTS_VERSION,collect
from model_suite_checks import current_checks,load as load_config,review_state
from update_lineups import atomic_json
from update_model_registry import same_fixture
from update_model_shadow import valid_result

ROOT=Path(__file__).resolve().parents[1]
VERSION='nhl-model-suite-v1'
PATH='data/nhl/model_suite.json'
LABEL_PATH='data/nhl/model_player_results.json'
OUT=ROOT/'diagnostics/model-suite'
CHANNELS=('score',*player_model.TARGETS)
SUITE_MAX_BYTES=500_000_000


def decode_suite(raw):
    # Límite explícito propio del seguimiento; no cambia el límite de otras fuentes.
    return decode_document(raw,max_bytes=SUITE_MAX_BYTES)


def day(stamp):return instant(stamp).astimezone(ZoneInfo('America/Caracas')).date().isoformat()


def empty():
    return dict(schema_version=1,suite_version=VERSION,score_version=score_model.VERSION,player_version=player_model.VERSION,games={},models={})


def stamp_component(body):return dict(body=copy.deepcopy(body),sha256=fingerprint(body),publication=None)


def same_numerical(a,b):
    # El cuerpo congelado conserva su SHA exacto; al reproducir cálculos se admite
    # únicamente el redondeo de coma flotante, no cambios de variables o resultados.
    if isinstance(a,dict) and isinstance(b,dict):return set(a)==set(b) and all(same_numerical(a[k],b[k]) for k in a)
    if isinstance(a,list) and isinstance(b,list):return len(a)==len(b) and all(same_numerical(x,y) for x,y in zip(a,b))
    if type(a) in (int,float) and type(b) in (int,float):return math.isfinite(a) and math.isfinite(b) and math.isclose(a,b,rel_tol=1e-10,abs_tol=1e-10)
    return type(a) is type(b) and a==b


def valid_publication(component,start=None):
    try:
        p=component['publication'];body=component['body']
        return (component['sha256']==fingerprint(body)==p['sha256'] and
                bool(re.fullmatch('[0-9a-f]{40}',p['commit'])) and
                instant(body['generated_at']).replace(microsecond=0)<=instant(p['committed_at']) and
                (start is None or instant(p['committed_at'])+timedelta(seconds=1)<instant(start)))
    except (KeyError,TypeError,ValueError):return False


def publication_map(previous,labels):
    """Primera versión exacta de cada cuerpo; la publicación tardía no se retrofecha."""
    pending={};found={}
    for gid,e in previous['games'].items():
        for group in ('components','forecasts','experiments'):
            for name,c in e.get(group,{}).items():
                if c.get('publication') is None:pending[('suite',gid,group,name)]=c['sha256']
    for gid,c in labels['games'].items():
        if c.get('publication') is None:pending[('labels',gid,'','')]=c['sha256']
    for kind,path in [('suite',PATH),('labels',LABEL_PATH)]:
        wanted={k:v for k,v in pending.items() if k[0]==kind}
        if not wanted:continue
        generated=[]
        for _,gid,group,name in wanted:
            c=previous['games'][gid][group][name] if kind=='suite' else labels['games'][gid]
            generated.append(instant(c['body']['generated_at']).replace(microsecond=0))
        earliest=min(generated)
        commits=git('log','--first-parent','--format=%H%x09%cI','-1001','HEAD','--',path).decode().splitlines()
        if len(commits)>1000 and min(instant(line.split('\t')[1]) for line in commits)>=earliest:
            raise ValueError('Ventana de publicación incompleta; requiere revisión, sin suponer evidencia')
        candidates=[line.split('\t') for line in commits if instant(line.split('\t')[1])>=earliest]
        for commit,stamp in reversed(candidates):
            doc=decode_suite(git('show',commit+':'+path))
            for key,sha in wanted.items():
                if key in found:continue
                _,gid,group,name=key
                c=doc.get('games',{}).get(gid,{})
                if kind=='suite':c=c.get(group,{}).get(name,{})
                if c.get('sha256')==sha and fingerprint(c.get('body'))==sha:found[key]=dict(commit=commit,committed_at=stamp,sha256=sha)
            if all(k in found for k in wanted):break
    return found


def attach_publications(ledger,labels,publications):
    for gid,e in ledger['games'].items():
        for group in ('components','forecasts','experiments'):
            for name,c in e.get(group,{}).items():
                if fingerprint(c['body'])!=c['sha256']:raise ValueError('Cuerpo modificado: '+gid+'/'+group+'/'+name)
                if c.get('publication') is None:c['publication']=copy.deepcopy(publications.get(('suite',gid,group,name)))
    for gid,c in labels['games'].items():
        if c.get('publication') is None:c['publication']=copy.deepcopy(publications.get(('labels',gid,'','')))


def refresh_features(previous,registry,schedule,now,extractor=extract):
    ledger=copy.deepcopy(previous)
    if ledger.get('schema_version')!=1 or ledger.get('suite_version')!=VERSION or ledger.get('score_version')!=score_model.VERSION or ledger.get('player_version')!=player_model.VERSION:
        raise ValueError('Versión incompatible; no se migra ni reemplaza automáticamente')
    fresh=schedule.get('date')==day(now.isoformat()) and -timedelta(seconds=5)<=now-instant(schedule['updated_at'])<=timedelta(hours=3)
    current={str(g['id']):g for g in schedule['games']}
    for gid,e in ledger['games'].items():
        record=registry['games'].get(gid);g=current.get(gid);ref=e['identity']
        if (record and (not same_fixture(ref,record) or record.get('fixture_change_detected') or record.get('result_discrepancy'))) or (g and (not same_fixture(ref,identity(g)) or g.get('gameScheduleState')=='PPD')):
            e['review']='Horario, identidad o resultado cambiados; conservar y revisar'
        if g and g.get('gameState') not in {'FUT','PRE'} and now<instant(ref['start_time_utc']):e['review']='Inicio anterior al programado; revisar corte'
        if now>=instant(ref['start_time_utc']) or e.get('review'):e['frozen']=True;e.setdefault('frozen_at',now.isoformat())
    if fresh:
        for gid,g in current.items():
            record=registry['games'].get(gid)
            if (not record or record.get('fixture_change_detected') or record.get('result') is not None or g.get('gameType')!=2 or
                g.get('neutralSite') is True or g.get('gameState') not in {'FUT','PRE'} or g.get('gameScheduleState')=='PPD' or
                now+timedelta(seconds=90)>=instant(g['startTimeUTC'])):continue
            assert_fixture(record,identity(g))
            e=ledger['games'].setdefault(gid,dict(identity=identity(g),components={},forecasts={},frozen=False,issues={},player_issues=[]))
            if e.get('frozen') or e.get('review') or {'score','players','winner_inputs'}<=set(e['components']):continue
            captured=extractor(record,now)
            for name,rows in [('score',captured['score']),('players',captured['players']),('winner_inputs',captured.get('winner_inputs'))]:
                # Primera entrada elegible por componente; ningún registro se reconstruye tras el inicio.
                if name not in e['components'] and rows:
                    e['components'][name]=stamp_component(dict(generated_at=now.isoformat(),suite_version=VERSION,
                        identity=identity(g),kind=name,rows=rows))
            e['issues']=captured['issues'];e['player_issues']=captured['player_issues']
    ledger['updated_at']=now.isoformat();ledger['schedule_current']=fresh
    return ledger


def data_rows(ledger,registry,labels,label_publications,now):
    scores=[];players=[];winner_inputs=[];rejections=[]
    for gid,e in ledger['games'].items():
        record=registry['games'].get(gid)
        if e.get('review') or not record:continue
        for name,c in e['components'].items():
            if not valid_publication(c,e['identity']['start_time_utc']):continue
            available=max(instant(c['body']['generated_at']),instant(c['publication']['committed_at'])+timedelta(seconds=1))
            try:
                assert_fixture(e['identity'],record)
                if record.get('fixture_change_detected') or record.get('result_discrepancy'):raise ValueError('Referencia en revisión')
                if name in {'score','winner_inputs'}:
                    y,label_at=checked_label(record,read_source)
                    if y is None:continue
                    result=record['result']
                    if result.get('finish') in {'OT','SO'} and abs(result['home_final_score']-result['away_final_score'])!=1:raise ValueError('Margen final OT/SO incompatible')
                    if not result.get('commit'):
                        proof=label_publications.get(gid)
                        if not proof or proof.get('label_sha256')!=fingerprint(result):raise ValueError('Resultado final sin publicación verificada')
                        label_at=max(instant(label_at),instant(proof['available_at'])).isoformat()
                    if instant(label_at)>now:continue
                    row=c['body']['rows']
                    (scores if name=='score' else winner_inputs).append({**row,'goals':dict(home=result['home_final_score'],away=result['away_final_score']),
                        'label_available_at':label_at,'input_available_at':max(available,instant(row['input_available_at'])).isoformat(),
                        'input_sha256':c['sha256'],'result_sha256':fingerprint(result)})
                else:
                    saved=labels['games'].get(gid)
                    if not saved or saved.get('review') or not valid_publication(saved):continue
                    body=saved['body'];assert_fixture(e['identity'],body['identity'])
                    if body['registry_result_sha256']!=fingerprint(record['result']):raise ValueError('Marcador e individuales incompatibles')
                    label_at=max(instant(body['observed_at']),instant(saved['publication']['committed_at'])+timedelta(seconds=1))
                    if label_at>now:continue
                    for row in c['body']['rows']:
                        actual=body['players'].get(row['player_id'])
                        if not actual or actual['team_id']!=row['team_id'] or actual['participated'] is not True:
                            rejections.append(dict(game_id=gid,player_id=row['player_id'],kind='participation_exclusion',reason='DNP, no observado o equipo distinto; no se imputa cero'));continue
                        players.append({**row,'actual':actual['counts'],'label_available_at':label_at.isoformat(),
                            'input_available_at':max(available,instant(row['input_available_at'])).isoformat(),
                            'input_sha256':c['sha256'],'result_sha256':saved['sha256']})
            except (KeyError,TypeError,ValueError) as error:rejections.append(dict(game_id=gid,kind=name,reason=str(error)))
    return dict(scores=scores,players=players,winner_inputs=winner_inputs,rejections=rejections)


def before(rows,cutoff,season,target_day):
    return [r for r in rows if r['season']==season and r['game_type']==2 and day(r['start_time_utc'])<target_day and
        instant(r['start_time_utc'])<cutoff and instant(r['input_available_at'])<cutoff and instant(r['label_available_at'])<cutoff]


def reduced(row):
    return {**row,'score_x':{s:row['score_x'][s][:2]+[0.,0.,0.] for s in ('home','away')}}


def fit_models(scores,players,cutoff,season,target_day):
    models={};issues={};train=before(scores,cutoff,season,target_day);p_train=before(players,cutoff,season,target_day)
    try:
        models['score']=score_model.fit(train);models['score_constant']=score_model.fit(train,constant=True)
        models['score_reduced']=score_model.fit([reduced(r) for r in train])
    except ValueError as error:
        models={};issues['score']=str(error)
    for target in player_model.TARGETS:
        try:models[target]=player_model.fit(p_train,target)
        except ValueError as error:issues[target]=str(error)
    for key,m in models.items():m.update(training_cutoff=cutoff.isoformat(),season=season,role=key)
    return models,issues,dict(score_games=len(train),player_games=len({r['game_id'] for r in p_train}),player_appearances=len(p_train))


def score_forecast(model_set,row,with_scenarios=True):
    predicted=score_model.predict(model_set['score'],row['score_x'])
    refs=dict(constant=score_model.predict(model_set['score_constant'],row['score_x']),
              context_5v5_rest=score_model.predict(model_set['score_reduced'],reduced(row)['score_x']))
    scenarios=[]
    if with_scenarios:
        for side,other in [('home','away'),('away','home')]:
            for g in row.get('scenarios',{}).get(side,{}).get('goalies',[]):
                x=copy.deepcopy(row['score_x']);x[other][2]=g['gsax60']
                try:
                    alternate=score_model.predict(model_set['score'],x)
                    scenarios.append(dict(kind='alternate_goalie',side=side,player_id=g['player_id'],probability_delta_home_win=alternate['probabilities']['home_win']-predicted['probabilities']['home_win'],
                        total_mean_delta=alternate['means']['total']-predicted['means']['total'],extrapolation=alternate['extrapolation']))
                except ValueError as error:scenarios.append(dict(kind='alternate_goalie',side=side,player_id=g['player_id'],pending=str(error)))
            for change in row.get('scenarios',{}).get(side,{}).get('replacements',[]):
                x=copy.deepcopy(row['score_x']);x[side][4]+=change['delta']
                try:
                    alternate=score_model.predict(model_set['score'],x)
                    scenarios.append(dict(kind='lineup_composition_replacement',side=side,removed=change['removed'],replacement=change['replacement'],
                        probability_delta_home_win=alternate['probabilities']['home_win']-predicted['probabilities']['home_win'],total_mean_delta=alternate['means']['total']-predicted['means']['total'],extrapolation=alternate['extrapolation']))
                except ValueError as error:scenarios.append(dict(kind='lineup_composition_replacement',side=side,removed=change['removed'],pending=str(error)))
    return dict(prediction=predicted,refs=refs,scenarios=scenarios,
        scenario_definition='respuesta del modelo al cambiar una entrada; no efecto causal ni probabilidad del escenario')


def player_forecast(model,rows,with_scenarios=True):
    output=[];issues=[];target=model['target']
    for row in rows:
        if target not in row['rates']:continue
        try:
            predicted=player_model.predict(model,row);scenarios=[]
            if with_scenarios:
                for delta in (-2,2):
                    minutes=row['expected_minutes']+delta
                    if minutes<=0 or minutes>65:continue
                    alt=player_model.predict(model,row,minutes)
                    scenarios.append(dict(minutes=minutes,delta_minutes=delta,mean_delta=alt['mean']-predicted['mean'],
                        probability_delta={k:alt['probabilities'][k]-predicted['probabilities'][k] for k in alt['probabilities']},extrapolation=alt['extrapolation']))
            output.append(dict(player_id=row['player_id'],team_id=row['team_id'],name=row['name'],prediction=predicted,scenarios=scenarios))
        except ValueError as error:issues.append(dict(player_id=row['player_id'],reason=str(error)))
    return dict(players=output,rejections=issues,scenario_definition='TOI hipotético +/-2 minutos; no predice ascenso, PP1 ni disponibilidad')


def restore_forecast(ledger,entry,channel,body):
    if body.get('suite_version')!=VERSION or body.get('channel')!=channel:raise ValueError('Versión o salida cambiada')
    assert_fixture(entry['identity'],body['identity'])
    source=entry['components']['score' if channel=='score' else 'players']
    if source['sha256']!=body['input_sha256'] or instant(source['body']['generated_at'])>instant(body['generated_at']):raise ValueError('Entrada original incompatible')
    if instant(body['training_cutoff'])>instant(body['generated_at']) or instant(body['generated_at'])>=instant(entry['identity']['start_time_utc'])-timedelta(seconds=90):raise ValueError('Corte de predicción no válido')
    models={}
    for name,sha in body['model_ids'].items():
        model=ledger['models'][sha]
        if fingerprint(model)!=sha or entry['identity']['game_id'] in model['training_game_ids'] or model.get('training_cutoff')!=body['training_cutoff']:
            raise ValueError('Modelo o entrenamiento cambiado')
        models[name]=model
    if channel=='score':
        if set(models)!={'score','score_constant','score_reduced'} or any(m['version']!=score_model.VERSION for m in models.values()):raise ValueError('Modelos de marcador incompatibles')
        restored=score_forecast(models,source['body']['rows'])
    else:
        if set(models)!={channel} or models[channel]['version']!=player_model.VERSION or models[channel]['target']!=channel:raise ValueError('Modelo individual incompatible')
        restored=player_forecast(models[channel],source['body']['rows'])
    if not same_numerical(restored,body['output']):raise ValueError('No se reproduce la predicción original')
    return restored


def add_forecasts(ledger,rows,schedule,now,source_head):
    current={str(g['id']):g for g in schedule['games']};models_by_season={};training={};issues={}
    for gid,e in ledger['games'].items():
        for channel,c in e['forecasts'].items():
            if fingerprint(c['body'])!=c['sha256']:raise ValueError('Predicción original modificada')
            restore_forecast(ledger,e,channel,c['body'])
        g=current.get(gid)
        if (not ledger.get('schedule_current') or e.get('frozen') or e.get('review') or not g or g.get('gameState') not in {'FUT','PRE'} or
            now+timedelta(seconds=90)>=instant(e['identity']['start_time_utc'])):continue
        season=e['identity']['season']
        if season not in models_by_season:
            m,i,n=fit_models(rows['scores'],rows['players'],now,season,day(now.isoformat()))
            models_by_season[season]=m;issues[str(season)]=i;training[str(season)]=n
        model_set=models_by_season[season]
        for channel in CHANNELS:
            if channel in {'goals','assists','points'} and not {'goals','assists','points'}<=set(model_set):continue
            component=e['components'].get('score' if channel=='score' else 'players')
            if channel in e['forecasts'] or not component or channel not in model_set:continue
            try:
                used={k:v for k,v in model_set.items() if k.startswith('score')} if channel=='score' else {channel:model_set[channel]}
                output=score_forecast(used,component['body']['rows']) if channel=='score' else player_forecast(used[channel],component['body']['rows'])
                if channel!='score' and not output['players']:continue
                ids={}
                for k,m in used.items():
                    sha=fingerprint(m);ledger['models'][sha]=copy.deepcopy(m);ids[k]=sha
                body=dict(identity=e['identity'],suite_version=VERSION,channel=channel,model_ids=ids,output=output,
                    generated_at=now.isoformat(),training_cutoff=now.isoformat(),source_head=source_head,
                    input_sha256=component['sha256'],status='experimental_unvalidated_shadow',confidence=None)
                e['forecasts'][channel]=stamp_component(body)
                restore_forecast(ledger,e,channel,body)
            except ValueError as error:e.setdefault('forecast_issues',{})[channel]=str(error)
    ledger.update(latest_training=training,latest_fit_issues=issues,updated_at=now.isoformat())
    return ledger


def player_observation(row,prediction,when):
    target=when['channel'];actual=row['actual'][target]
    normalize=lambda p:dict(probabilities=p['probabilities'],means={target:p['mean']},intervals={target:p['interval']})
    return dict(game_id=row['game_id'],player_id=row['player_id'],target_day=day(row['start_time_utc']),
        prediction=normalize(prediction),truth={str(line):int(actual>line) for line in player_model.TARGETS[target]},values={target:actual},
        refs=dict(constant=normalize(prediction['baseline_constant']),prior_rate=normalize(prediction['baseline_prior_rate'])))


def score_observation(row,output):
    values={**row['goals'],'total':sum(row['goals'].values())}
    return dict(game_id=row['game_id'],target_day=day(row['start_time_utc']),prediction=output['prediction'],refs=output['refs'],
                truth=score_model.observed(row['goals']),values=values)


def evaluate(ledger,rows):
    observations={c:[] for c in CHANNELS};rejections=[]
    lookup={r['game_id']:r for r in rows['scores']};players={(r['game_id'],r['player_id']):r for r in rows['players']}
    for gid,e in ledger['games'].items():
        if not e.get('frozen') or e.get('review'):continue
        for channel,c in e['forecasts'].items():
            if not valid_publication(c,e['identity']['start_time_utc']):continue
            try:
                output=restore_forecast(ledger,e,channel,c['body'])
                if channel=='score':
                    if gid in lookup:observations[channel].append(score_observation(lookup[gid],output))
                else:
                    for p in output['players']:
                        row=players.get((gid,p['player_id']))
                        if row and row.get('actual',{}).get(channel) is not None:observations[channel].append(player_observation(row,p['prediction'],dict(channel=channel)))
            except (KeyError,TypeError,ValueError) as error:rejections.append(dict(game_id=gid,channel=channel,reason=str(error)))
    return dict(kind='prospective_published_frozen_predictions_only',channels={k:aggregate(v,k!='score') for k,v in observations.items()},
                observations=observations,rejections=rejections)


def temporal_evaluation(rows):
    """Evaluación por fecha completa; etiquetas deben estar publicadas antes del corte."""
    dates=sorted({(r['season'],day(r['start_time_utc'])) for r in rows['scores']+rows['players']})
    predictions={c:[] for c in CHANNELS};folds=[]
    for season,target_day in dates:
        targets=[r for r in rows['scores']+rows['players'] if r['season']==season and day(r['start_time_utc'])==target_day]
        cutoff=min(instant(r['start_time_utc']) for r in targets)-timedelta(seconds=90)
        models,issues,training=fit_models(rows['scores'],rows['players'],cutoff,season,target_day)
        folds.append(dict(season=season,target_day=target_day,training_cutoff=cutoff.isoformat(),training=training,issues=issues))
        for row in rows['scores']:
            if row['season']==season and day(row['start_time_utc'])==target_day and 'score' in models:
                try:predictions['score'].append(score_observation(row,score_forecast(models,row,False)))
                except ValueError as error:folds[-1].setdefault('target_issues',[]).append(dict(game_id=row['game_id'],reason=str(error)))
        for target in player_model.TARGETS:
            if target not in models:continue
            for row in rows['players']:
                if row['season']!=season or day(row['start_time_utc'])!=target_day or target not in row['rates']:continue
                try:predictions[target].append(player_observation(row,player_model.predict(models[target],row),dict(channel=target)))
                except ValueError as error:folds[-1].setdefault('target_issues',[]).append(dict(game_id=row['game_id'],player_id=row['player_id'],reason=str(error)))
    return dict(kind='retrospective_temporal_simulation_from_frozen_verified_inputs',folds=folds,
                channels={k:aggregate(v,k!='score') for k,v in predictions.items()},observations=predictions)


def status(ledger,labels,rows,evaluation,schedule,now):
    counts={}
    for channel in CHANNELS:
        component='score' if channel=='score' else 'players';entries=list(ledger['games'].values())
        forecasts=[(e,e['forecasts'][channel]) for e in entries if channel in e['forecasts']]
        counts[channel]=dict(captured=sum(component in e['components'] for e in entries),registered=len(forecasts),
            frozen=sum(e.get('frozen') is True for e,_ in forecasts),evaluated=evaluation['channels'][channel]['n_observations'],
            evaluated_games=evaluation['channels'][channel]['n_games'],
            publication_errors=sum(e.get('frozen') is True and not valid_publication(c,e['identity']['start_time_utc']) for e,c in forecasts))
    games={}
    for g in schedule['games']:
        match=identity(g);gid=match['game_id'];e=ledger['games'].get(gid)
        components=(e or {}).get('components',{})
        player_source=components.get('players')
        player_rows=(player_source or {}).get('body',{}).get('rows',[])
        score_row=components.get('score',{}).get('body',{}).get('rows')
        eligible=g.get('gameType')==2 and g.get('neutralSite') is not True and g.get('gameScheduleState')!='PPD'
        player_source_verified=(eligible and e and not e.get('review') and same_fixture(e['identity'],match)
            and valid_publication(player_source,match['start_time_utc']))
        forecasts={};experimental_players={}
        for channel,c in (e or {}).get('forecasts',{}).items():
            output=c['body']['output'];models=[ledger['models'][sha] for sha in c['body']['model_ids'].values()]
            verified=valid_publication(c,match['start_time_utc'])
            forecasts[channel]=dict(generated_at=c['body']['generated_at'],publication_verified=verified,
                training_games=min(m['training_games'] for m in models),
                scenario_count=len(output['scenarios']) if channel=='score' else sum(len(p['scenarios']) for p in output['players']),
                extrapolations=len(output['prediction']['extrapolation']) if channel=='score' else sum(len(p['prediction']['extrapolation']) for p in output['players']))
            if channel in player_model.TARGETS and verified and player_source_verified and c['body']['input_sha256']==player_source['sha256']:
                experimental_players[channel]={
                    p['player_id']:{k:copy.deepcopy(p['prediction'][k]) for k in ('mean','probabilities','conditional_on_participation')}
                    for p in output['players']}
        games[gid]=dict(identity=match,scope_eligible=eligible,
            captured_components=sorted(e['components']) if e else [],registered_channels=sorted(e['forecasts']) if e else [],
            issues=e.get('issues',{}) if e else {},player_rejections=e.get('player_issues',[]) if e else [],
            review=e.get('review') if e else None,frozen=e.get('frozen') if e else None,forecasts=forecasts,
            experimental_player_forecasts=experimental_players,
            players=[{k:p[k] for k in ('player_id','name','side','expected_minutes','sample','lineup')} for p in player_rows],
            score_context=score_row['context'] if score_row else None,
            scenario_inputs={s:dict(goalies=len(score_row['scenarios'][s]['goalies']),replacements=len(score_row['scenarios'][s]['replacements'])) for s in ('home','away')} if score_row else None)
    return dict(schema_version=1,suite_version=VERSION,score_version=score_model.VERSION,player_version=player_model.VERSION,
        date=schedule['date'],updated_at=now.isoformat(),validation_status='Validación pendiente',phase='experimental_shadow',
        confidence=None,public_predictions_enabled=False,counts=counts,games=games,evaluation_kind=evaluation['kind'],
        usable_training=dict(score_games=len(rows['scores']),player_games=len({r['game_id'] for r in rows['players']}),player_appearances=len(rows['players'])),
        latest_training=ledger.get('latest_training',{}),latest_fit_issues=ledger.get('latest_fit_issues',{}),
        dataset_rejections=len(rows['rejections']),excluded_appearances=sum(r.get('kind')=='participation_exclusion' for r in rows['rejections']),
        evaluation=evaluation['channels'],label_errors=sum(bool(c.get('error')) for c in labels['checks'].values()),
        review_cases=sum(bool(e.get('review')) for e in ledger['games'].values())+sum(bool(c.get('review')) for c in labels['games'].values())+len(evaluation['rejections']),
        minimum_training=dict(score_games=60,player_games=20,player_appearances=80),
        source_policy='First eligible pregame component, exact Git sources and publication; missing is not zero; new versions preserve v0.1',
        closure=dict(implementation='Pendiente de comprobar en Actions',data='Acumulando capturas verificadas y resultados',validation='Pendiente de muestra y revisión fuera de muestra',activation='Revisión explícita posterior; no automática'),
        limits=['Temporada regular y sedes no neutrales; cada versión empieza con sus propias entradas verificadas.',
            'Marcador final oficial con OT/SO; no se distribuyen intentos de SO entre jugadores.',
            'Jugadores: conteos oficiales con OT, sin SO; probabilidades condicionales a participar. DNP y ausentes no son cero.',
            'La muestra de jugadores son apariciones; el número de partidos y jornadas se informa por separado.',
            'Minutos: media oficial de últimas cinco apariciones disponibles (mínimo tres), no minutos confirmados.',
            'No se modela un cambio específico a PP1 ni un efecto causal de una baja. Escenarios de composición y TOI son hipotéticos.',
            'Distribuciones paramétricas e intervalos marginales requieren validar dispersión y cobertura; no son una nota de confianza.',
            'No se combinan probabilidades marginales de jugadores para crear probabilidades conjuntas.',
            'xA, con/sin un compañero y cambios históricos de línea siguen sin cobertura contrastada. H2H continúa pendiente.',
            'Las advertencias de MoneyPuck, las discrepancias NHL y la disponibilidad incierta siguen vigentes.'])


def main():
    if os.environ.get('GITHUB_ACTIONS')!='true':raise SystemExit('Actualizaciones, ajustes y pruebas solo en GitHub Actions')
    parser=argparse.ArgumentParser();parser.add_argument('--temporal',action='store_true');args=parser.parse_args()
    now=datetime.now(timezone.utc)
    registry=decode_document((ROOT/'data/nhl/model_registry.json').read_bytes());schedule=decode_document(git('show','HEAD:data/nhl/schedule.json'))
    ledger=decode_suite(git('show','HEAD:'+PATH,optional=True)) or empty()
    labels=decode_suite(git('show','HEAD:'+LABEL_PATH,optional=True)) or dict(schema_version=1,version=RESULTS_VERSION,games={},checks={})
    attach_publications(ledger,labels,publication_map(ledger,labels))
    ledger=refresh_features(ledger,registry,schedule,now)
    labels=collect(labels,registry,[gid for gid,e in ledger['games'].items() if 'players' in e['components']],datetime.now(timezone.utc))
    rows=data_rows(ledger,registry,labels,registry_label_publications(registry),datetime.now(timezone.utc))
    ledger=add_forecasts(ledger,rows,schedule,datetime.now(timezone.utc),git('rev-parse','HEAD').decode().strip())
    winner=winner_ablation.compare(ledger,rows,schedule,datetime.now(timezone.utc),
        git('rev-parse','HEAD').decode().strip(),instant=instant,day=day,before=before,
        stamp=stamp_component,valid_publication=valid_publication,engine=score_model,capture_at=now)
    atomic_json(ROOT/'data/nhl/model_winner_ablation.json',winner)
    atomic_json(OUT/'winner-ablation.json',winner)
    evaluation=evaluate(ledger,rows)
    state=status(ledger,labels,rows,evaluation,schedule,datetime.now(timezone.utc))
    checks=current_checks();state['programming_checks']=checks
    if checks:state['closure']['implementation']='Programación comprobada en Actions para esta versión'
    reviews=load_config('model_suite_reviews.json',dict(schema_version=1,channels={}))
    review_state(state,reviews,checks)
    for gid,g in state['games'].items():
        e=ledger['games'].get(gid);published={}
        for channel in state['enabled_channels']:
            c=(e or {}).get('forecasts',{}).get(channel)
            component=(e or {}).get('components',{}).get('score' if channel=='score' else 'players')
            if (c and component and not e.get('review') and valid_publication(c,e['identity']['start_time_utc']) and
                valid_publication(component,e['identity']['start_time_utc'])):published[channel]=copy.deepcopy(c['body']['output'])
        g['published_forecasts']=published
    atomic_json(ROOT/PATH,ledger);atomic_json(ROOT/LABEL_PATH,labels);atomic_json(ROOT/'data/nhl/model_suite_status.json',state)
    atomic_json(ROOT/'data/nhl/model_suite_reviews.json',reviews)
    atomic_json(OUT/'report.json',state);atomic_json(OUT/'dataset.json',rows);atomic_json(OUT/'prospective-evaluation.json',evaluation)
    if args.temporal:atomic_json(OUT/'temporal-validation.json',temporal_evaluation(rows))
    text='# Modelos ampliados NHL\n\nSeguimiento experimental. La revisión estadística y la activación de recomendaciones se comprueban por separado.\n\n'
    text+='| Salida | Entradas capturadas | Pronósticos | Evaluados |\n| --- | ---: | ---: | ---: |\n'
    for k,c in state['counts'].items():text+=f"| {k} | {c['captured']} | {c['registered']} | {c['evaluated']} |\n"
    text+='\n## Ganador final experimental: prueba emparejada\n\n'
    text+=f"Evaluados: {winner['overall']['games']} | Jornadas: {winner['dates']}\n\n"
    text+='| Variante | Brier |\n| --- | ---: |\n'
    for key,label in winner_ablation.LABELS.items():
        value=winner['overall']['brier'].get(key)
        text+=f"| {label} | {'—' if value is None else format(value,'.4f')} |\n"
    text+=f"\nCobertura: {winner['coverage']}\n"
    text+='\nLas versiones anteriores se conservan. Las pruebas de programación no sustituyen la validación estadística.\n'
    (OUT/'summary.md').write_text(text,encoding='utf-8')
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'],'a',encoding='utf-8') as stream:stream.write(text)
    print(json.dumps(dict(counts=state['counts'],usable_training=state['usable_training']),ensure_ascii=False))


if __name__=='__main__':main()

