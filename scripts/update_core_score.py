"""Seguimiento independiente de marcador base, con fuentes archivadas reales."""
import argparse
import copy
from datetime import datetime,timedelta,timezone
import json
import os
from pathlib import Path

from audit_model_history import decode_document,git,instant
from build_goals_candidate import goal_dataset,registry_label_publications
from build_model_candidate import assert_fixture,checked_label,identity,read_git
from model_base import training_before
from model_goals import fingerprint
import model_core_score as model
from model_suite_checks import current_checks,load as load_config,eligibility,comparative_guard
from model_suite_metrics import aggregate
from update_lineups import atomic_json
from update_model_registry import same_fixture
from update_model_shadow import valid_result
from update_model_suite import day,same_numerical,stamp_component,valid_publication

ROOT=Path(__file__).resolve().parents[1]
PATH='data/nhl/model_core_score.json'
OUT=ROOT/'diagnostics/core-score'


def decode(raw):return decode_document(raw,max_bytes=200_000_000)


def empty():return dict(schema_version=1,model_version=model.VERSION,scope=model.SCOPE,games={},models={})


def publications(previous):
    found={}
    for gid,e in previous['games'].items():
        for kind in ('features','forecast'):
            c=e.get(kind)
            if not c or c.get('publication'):continue
            sha=c['sha256']
            versions=git('log','--first-parent','--format=%H','-S',sha,'HEAD','--',PATH).decode().splitlines()
            for commit in reversed(versions):
                doc=decode(git('show',commit+':'+PATH));saved=doc.get('games',{}).get(gid,{}).get(kind)
                if saved and saved.get('sha256')==sha and fingerprint(saved.get('body'))==sha:
                    found[(gid,kind)]=dict(commit=commit,committed_at=git('show','-s','--format=%cI',commit).decode().strip(),sha256=sha);break
    return found


def restore(entry,models):
    c=entry['forecast'];body=c['body'];source=entry['features'];ref=entry['identity']
    if fingerprint(c['body'])!=c['sha256'] or fingerprint(source['body'])!=source['sha256']:raise ValueError('Cuerpo original modificado')
    assert_fixture(ref,body)
    if body['model_version']!=model.VERSION or body['scope']!=model.SCOPE or body['input_sha256']!=source['sha256']:
        raise ValueError('Versión o entrada distinta de la registrada')
    if not (instant(source['body']['row']['input_available_at'])<instant(body['generated_at'])<instant(ref['start_time_utc'])-timedelta(seconds=90)):
        raise ValueError('Corte de entrada o predicción no válido')
    if instant(source['body']['generated_at'])>instant(body['generated_at']) or instant(body['training_cutoff'])>instant(body['generated_at']):raise ValueError('Corte de entrenamiento o captura incompatible')
    used={}
    for role,sha in body['model_ids'].items():
        m=models[sha]
        if fingerprint(m)!=sha or m['version']!=model.VERSION or m['scope']!=model.SCOPE or ref['game_id'] in m['training_game_ids'] or m['training_cutoff']!=body['training_cutoff']:
            raise ValueError('Modelo o entrenamiento incompatible')
        used[role]=m
    if set(used)!={'model','constant','xg_only'}:raise ValueError('Faltan referencias del marcador base')
    output=model.forecast(used,source['body']['row'])
    if not same_numerical(output,body['output']):raise ValueError('La predicción no se reproduce')
    return output


def advance(previous,registry,schedule,rows,proofs,now,source_head):
    ledger=copy.deepcopy(previous)
    if ledger.get('schema_version')!=1 or ledger.get('model_version')!=model.VERSION or ledger.get('scope')!=model.SCOPE:
        raise ValueError('Versión de marcador base incompatible; conservar el registro')
    current={str(g['id']):g for g in schedule['games']};lookup={r['game_id']:r for r in rows}
    fresh=schedule.get('date')==day(now.isoformat()) and -timedelta(seconds=5)<=now-instant(schedule['updated_at'])<=timedelta(hours=3)
    for gid,e in ledger['games'].items():
        record=registry['games'].get(gid);g=current.get(gid);ref=e['identity']
        for kind in ('features','forecast'):
            c=e.get(kind)
            if c:
                if c['sha256']!=fingerprint(c['body']):raise ValueError('Registro modificado: '+gid+'/'+kind)
                if not c.get('publication'):c['publication']=copy.deepcopy(proofs.get((gid,kind)))
        if e.get('forecast'):restore(e,ledger['models'])
        if record and record.get('result') is not None and now<instant(ref['start_time_utc']):
            e['review']='Resultado presente antes del inicio programado; corte pendiente de revisar'
        if (record and (not same_fixture(record,ref) or record.get('fixture_change_detected') or record.get('result_discrepancy'))) or (g and (not same_fixture(identity(g),ref) or g.get('gameScheduleState')=='PPD')):
            e['review']='Identidad, horario o resultado cambiados; conservar y revisar'
        early=g and g.get('gameState') not in {'FUT','PRE'} and now<instant(ref['start_time_utc'])
        if early:e['review']='Inicio anterior al programado; corte pendiente de verificar'
        if now>=instant(ref['start_time_utc']) or e.get('review'):e['frozen']=True;e.setdefault('frozen_at',now.isoformat())
    if fresh:
        for gid,g in current.items():
            record=registry['games'].get(gid);row=lookup.get(gid)
            if not record or g.get('gameType')!=2 or g.get('neutralSite') is True or g.get('gameState') not in {'FUT','PRE'} or g.get('gameScheduleState')=='PPD' or now+timedelta(seconds=90)>=instant(g['startTimeUTC']):continue
            assert_fixture(record,identity(g))
            e=ledger['games'].setdefault(gid,dict(identity=identity(g),features=None,forecast=None,result=None,frozen=False))
            if e.get('frozen') or e.get('review') or e['features'] or record.get('result') is not None:continue
            if row is None or instant(row['input_available_at'])>=now:
                e['capture_issue']='Contexto y 5v5 con cobertura o publicación pendientes';continue
            assert_fixture(row,identity(g))
            e['features']=stamp_component(dict(row=copy.deepcopy(row),generated_at=now.isoformat(),model_version=model.VERSION))
            e.pop('capture_issue',None)
    ledger.update(updated_at=now.isoformat(),schedule_current=fresh,source_head=source_head)
    return ledger


def attach_results(ledger,registry,label_proofs,now):
    for gid,e in ledger['games'].items():
        record=registry['games'].get(gid);label=(record or {}).get('result')
        if not label or not e.get('frozen') or e.get('review'):continue
        try:
            if not valid_result(e['identity'],label):raise ValueError('Resultado e identidad incompatibles')
            _,available=checked_label(record,read_git)
            if label.get('finish') in {'OT','SO'} and abs(label['home_final_score']-label['away_final_score'])!=1:raise ValueError('Margen OT/SO incompatible')
            if not label.get('commit'):
                proof=label_proofs.get(gid)
                if not proof or proof['label_sha256']!=fingerprint(label):continue
                if label.get('source') not in {'NHL schedule','https://api-web.nhle.com/v1/gamecenter/'+gid+'/boxscore'}:raise ValueError('Fuente final no verificada')
                available=max(instant(available),instant(proof['available_at'])).isoformat()
            if instant(available)>now:continue
            saved=dict(label=copy.deepcopy(label),label_sha256=fingerprint(label),available_at=available,
                goals=dict(home=label['home_final_score'],away=label['away_final_score']))
            if e.get('result') and e['result']['label_sha256']!=saved['label_sha256']:
                e['result_review']='Cambió la etiqueta final; se conserva la original';continue
            if not e.get('result'):e['result']=saved
        except (KeyError,ValueError,TypeError) as error:e['result_review']=str(error)


def dataset(archived,ledger):
    rows={r['game_id']:copy.deepcopy(r) for r in archived}
    for gid,e in ledger['games'].items():
        c=e.get('features');result=e.get('result')
        if not c or not result or e.get('review') or e.get('result_review') or not valid_publication(c,e['identity']['start_time_utc']):continue
        row=copy.deepcopy(c['body']['row']);g=result['goals']
        row.update(goals=g,y=int(g['home']>g['away']),label_available_at=result['available_at'],
            input_available_at=max(instant(row['input_available_at']),instant(c['body']['generated_at']),instant(c['publication']['committed_at'])+timedelta(seconds=1)).isoformat(),
            capture_kind='core_first_published_snapshot',input_sha256=c['sha256'])
        rows[gid]=row
    return sorted(rows.values(),key=lambda r:(r['start_time_utc'],r['game_id']))


def add_forecasts(ledger,rows,schedule,now):
    current={str(g['id']):g for g in schedule['games']};fitted={};issues={};training={}
    for gid,e in ledger['games'].items():
        g=current.get(gid)
        if not ledger.get('schedule_current') or e.get('frozen') or e.get('review') or e.get('forecast') or not e.get('features') or not g or g.get('gameState') not in {'FUT','PRE'} or now+timedelta(seconds=90)>=instant(e['identity']['start_time_utc']):continue
        season=e['identity']['season']
        if season not in fitted:
            train=training_before(rows,now,day(now.isoformat()),season);training[str(season)]=len(train)
            try:
                fitted[season]=model.fit(train)
                for m in fitted[season].values():m.update(season=season,training_cutoff=now.isoformat())
            except ValueError as error:fitted[season]=None;issues[str(season)]=str(error)
        used=fitted[season]
        if used is None:continue
        try:
            row=e['features']['body']['row'];output=model.forecast(used,row);ids={}
            for role,m in used.items():
                sha=fingerprint(m);ledger['models'][sha]=copy.deepcopy(m);ids[role]=sha
            body=dict(**e['identity'],model_version=model.VERSION,scope=model.SCOPE,generated_at=now.isoformat(),
                training_cutoff=now.isoformat(),model_ids=ids,output=output,input_sha256=e['features']['sha256'],source_head=ledger['source_head'],
                status='experimental_unvalidated_shadow',confidence=None)
            e['forecast']=stamp_component(body);restore(e,ledger['models'])
        except ValueError as error:e['forecast_issue']=str(error)
    ledger.update(latest_training=training,latest_fit_issues=issues,updated_at=now.isoformat())


def observation(row,output):
    return dict(game_id=row['game_id'],target_day=day(row['start_time_utc']),prediction=output['prediction'],refs=output['refs'],
        truth=model.observed(row['goals']),values={**row['goals'],'total':sum(row['goals'].values())})


def evaluate(ledger):
    observations=[]
    for gid,e in ledger['games'].items():
        if (not e.get('frozen') or not e.get('forecast') or not e.get('result') or e.get('review') or e.get('result_review') or
            not valid_publication(e['forecast'],e['identity']['start_time_utc']) or not valid_publication(e['features'],e['identity']['start_time_utc'])):continue
        output=restore(e,ledger['models']);row={**e['identity'],'goals':e['result']['goals']};observations.append(observation(row,output))
    return dict(kind='prospective_published_frozen_predictions_only',observations=observations,evaluation=aggregate(observations))


def temporal(rows):
    folds=[];observations=[]
    dates=sorted({(r['season'],day(r['start_time_utc'])) for r in rows if r['goals'] is not None})
    for season,target_day in dates:
        targets=[r for r in rows if r['season']==season and r['goals'] is not None and day(r['start_time_utc'])==target_day]
        cutoff=min(instant(r['start_time_utc']) for r in targets)-timedelta(seconds=90);train=training_before(rows,cutoff,target_day,season)
        fold=dict(season=season,target_day=target_day,cutoff=cutoff.isoformat(),training_games=len(train),issues=[])
        try:
            used=model.fit(train)
            for row in targets:
                try:observations.append(observation(row,model.forecast(used,row,scenarios=False)))
                except ValueError as error:fold['issues'].append(row['game_id']+': '+str(error))
        except ValueError as error:fold['issues'].append(str(error))
        folds.append(fold)
    return dict(kind='retrospective_temporal_simulation_only',folds=folds,observations=observations,evaluation=aggregate(observations))


def active(state,reviews,checks):
    review=reviews.get('channels',{}).get('core_score')
    return bool(review and checks and review.get('model_version')==model.VERSION and review.get('source_fingerprint')==checks['source_fingerprint'] and
        not state['counts']['review_cases'] and eligibility(state['evaluation'],'score') and comparative_guard(state['evaluation']))


def status(ledger,rows,schedule,now,review,checks):
    evaluated=evaluate(ledger);entries=list(ledger['games'].values());forecasts=[e for e in entries if e.get('forecast')]
    state=dict(schema_version=1,model_version=model.VERSION,scope=model.SCOPE,phase='shadow_core_score',date=schedule['date'],updated_at=now.isoformat(),
        validation_status='Validación pendiente',confidence=None,public_predictions_enabled=False,evaluation_kind=evaluated['kind'],evaluation=evaluated['evaluation'],
        counts=dict(captured=sum(bool(e.get('features')) for e in entries),registered=len(forecasts),frozen=sum(e.get('frozen') is True for e in forecasts),
            evaluated=evaluated['evaluation']['n_games'],review_cases=sum(bool(e.get('review') or e.get('result_review')) for e in entries),
            publication_errors=sum(e.get('frozen') is True and not valid_publication(e['forecast'],e['identity']['start_time_utc']) for e in forecasts)),
        latest_training=ledger.get('latest_training',{}),fit_issues=ledger.get('latest_fit_issues',{}),minimum_training_games=model.MIN_TRAIN,
        usable_historical_results=sum(r['goals'] is not None for r in rows),programming_checks=checks,
        training_available_by_season={str(season):len(training_before(rows,now,day(now.isoformat()),season)) for season in sorted({r['season'] for r in rows})},
        training_policy='Solo contexto/5v5 archivados y resultados conocidos antes del corte; jornadas anteriores; no se cuentan como pronósticos históricos.',games={})
    state['public_predictions_enabled']=active(state,review,checks)
    if state['public_predictions_enabled']:state['validation_status']='Salidas revisadas; seguimiento continuo'
    for g in schedule['games']:
        match=identity(g);gid=match['game_id'];e=ledger['games'].get(gid);c=(e or {}).get('forecast')
        eligible=g.get('gameType')==2 and g.get('neutralSite') is not True and g.get('gameScheduleState')!='PPD'
        verified=bool(c and valid_publication(c,match['start_time_utc']))
        output=None
        if (eligible and verified and same_fixture(e['identity'],match) and not e.get('review') and
            not e.get('result_review') and valid_publication(e['features'],match['start_time_utc'])):
            output=c['body']['output']
        published=copy.deepcopy(output) if state['public_predictions_enabled'] else None
        experimental=output['prediction'] if output and published is None else {}
        state['games'][gid]=dict(identity=match,scope_eligible=eligible,
            captured=bool((e or {}).get('features')),registered=bool(c),frozen=(e or {}).get('frozen'),review=(e or {}).get('review') or (e or {}).get('result_review'),
            capture_issue=(e or {}).get('capture_issue'),published_forecast=published,
            experimental_market_probabilities=copy.deepcopy(experimental.get('probabilities')),
            experimental_goal_means=copy.deepcopy(experimental.get('means')),publication_verified=verified,
            extrapolations=len(c['body']['output']['prediction']['extrapolation']) if c else None,
            samples=(e or {}).get('features',{}).get('body',{}).get('row',{}).get('samples') if (e or {}).get('features') else None)
    return state,evaluated


def main():
    if os.environ.get('GITHUB_ACTIONS')!='true':raise SystemExit('Actualizaciones, modelos y pruebas solo en GitHub Actions')
    parser=argparse.ArgumentParser();parser.add_argument('--temporal',action='store_true');args=parser.parse_args()
    registry=decode_document((ROOT/'data/nhl/model_registry.json').read_bytes());schedule=decode_document(git('show','HEAD:data/nhl/schedule.json'))
    labels=registry_label_publications(registry);built=goal_dataset(registry,labels);archived=[model.row_from_goals(r) for r in built['rows']]
    previous=decode(git('show','HEAD:'+PATH,optional=True)) or empty();now=datetime.now(timezone.utc)
    ledger=advance(previous,registry,schedule,archived,publications(previous),now,git('rev-parse','HEAD').decode().strip())
    attach_results(ledger,registry,labels,datetime.now(timezone.utc));rows=dataset(archived,ledger)
    add_forecasts(ledger,rows,schedule,datetime.now(timezone.utc))
    state,evaluated=status(ledger,rows,schedule,datetime.now(timezone.utc),load_config('model_suite_reviews.json',{}),current_checks())
    atomic_json(ROOT/PATH,ledger);atomic_json(ROOT/'data/nhl/model_core_score_status.json',state)
    atomic_json(OUT/'report.json',state);atomic_json(OUT/'dataset.json',dict(rows=rows,rejections=built['rejected']))
    atomic_json(OUT/'prospective-evaluation.json',evaluated)
    if args.temporal:atomic_json(OUT/'temporal-validation.json',temporal(rows))
    text='# Marcador base independiente\n\nContexto y 5v5; ganador, puck line y totales finales con OT/SO. No requiere plantillas completas.\n\n'
    text+='\n'.join('- '+k+': '+str(v) for k,v in state['counts'].items())+'\n\nHistorial con resultado verificable: '+str(state['usable_historical_results'])+'; mínimo de ajuste: 40.\n\nValidación pendiente; las capturas de entrada no son predicciones.\n'
    (OUT/'summary.md').write_text(text,encoding='utf-8')
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'],'a',encoding='utf-8') as stream:stream.write(text)
    print(json.dumps(state['counts'],ensure_ascii=False))


if __name__=='__main__':main()
