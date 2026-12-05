"""Entradas compactas verificadas, extraídas solo antes del partido desde Git."""
from datetime import timedelta
from functools import lru_cache
import hashlib
import math
import re

from audit_model_history import decode_source_document, git, instant
from build_model_candidate import checked_source, feature_values
from model_base import finite

SOURCES=('context','advanced','special_teams','goalies','goalie_starters','lineups','players')


@lru_cache(maxsize=2)
def read_source(commit,name):
    # players puede superar 50 MB; se conserva el límite específico de 200 MB.
    # Dos documentos, no 64 copias grandes, en memoria simultáneamente.
    if not re.fullmatch('[0-9a-f]{40}',commit):raise ValueError('Commit no válido')
    raw=git('show',commit+':data/nhl/'+name+'.json',optional=True)
    doc=decode_source_document(name,raw)
    if doc is None:raise ValueError('Documento ausente: '+name)
    return doc,hashlib.sha256(raw).hexdigest(),git('show','-s','--format=%cI',commit).decode().strip()


def verified_window(period,gid,min_games=1):
    actual=period.get('game_ids');expected=period.get('expected_game_ids');n=period.get('sample_games')
    if (period.get('coverage_verified') is not True or type(n) is not int or n<min_games or
        not isinstance(actual,list) or not isinstance(expected,list) or len(actual)!=n or len(set(map(str,actual)))!=n or
        set(map(str,actual))!=set(map(str,expected)) or len(expected)!=n or str(gid) in map(str,actual)):
        raise ValueError('Ventana colectiva sin cobertura verificada')
    return n


def official_player(player,gid):
    periods=player['periods'];season=periods['season']['situations']['general'];recent=periods['last5']['situations']['general']
    out={}
    for window,doc,minimum in [('season',season,3),('last5',recent,3)]:
        n=doc.get('sample_appearances');actual=doc.get('game_ids');expected=doc.get('expected_game_ids')
        if (type(n) is not int or n<minimum or not isinstance(actual,list) or not isinstance(expected,list) or
            len(actual)!=n or len(expected)!=n or len(set(map(str,actual)))!=n or set(map(str,actual))!=set(map(str,expected)) or str(gid) in map(str,actual)):
            raise ValueError('Apariciones oficiales insuficientes o incoherentes')
        totals=doc['totals'];available=doc['available_games_by_field']
        if available.get('seconds')!=n or not finite(totals.get('seconds')) or totals['seconds']<=0:
            raise ValueError('TOI oficial sin cobertura')
        out[window]=dict(appearances=n,seconds=totals['seconds'],game_ids=actual)
    rates={};seconds=season['totals']['seconds']
    for target in ('shots','goals','assists','points'):
        value=season['totals'].get(target)
        if season['available_games_by_field'].get(target)==out['season']['appearances'] and finite(value) and value>=0 and int(value)==value:
            rates[target]=value*3600/seconds
    if not rates:raise ValueError('Sin contadores oficiales con cobertura')
    if all(k in rates for k in ('goals','assists','points')) and not math.isclose(rates['points'],rates['goals']+rates['assists'],abs_tol=1e-9):
        raise ValueError('Puntos incompatibles con goles y asistencias')
    return dict(player_id=str(player['player_id']),name=player['name'],position=player.get('position'),rates=rates,
                expected_minutes=recent['totals']['seconds']/recent['sample_appearances']/60,sample=out)


def selected_lineup(side):
    if side.get('lineup_status') not in {'projected','confirmed'}:raise ValueError('Alineación sin estado verificable')
    selected=[];groups={}
    for group in side['groups']:
        name=group['group']
        if not (name.startswith('f') or name.startswith('d')):continue
        if group.get('status') not in {'projected','confirmed'}:raise ValueError('Unidad base sin verificar')
        for p in group['players']:
            if p.get('identity_status')!='matched' or not p.get('player_id'):raise ValueError('Jugador de alineación sin identidad contrastada')
            pid=str(p['player_id']);selected.append(pid);groups[pid]=dict(group=name,status=group['status'])
    if len(selected)!=len(set(selected)) or not selected:raise ValueError('Alineación vacía o jugadores repetidos')
    # No aparecer en lesiones NO equivale a disponibilidad: estos jugadores siguen siendo proyectados.
    listed={str(p['player_id']):p for p in side.get('injuries',[]) if p.get('player_id') and p.get('status') not in {'available','healthy'}}
    return selected,groups,listed


def goalie_values(side,gid,*,winner=False):
    values={}
    for pid,g in side['goalies'].items():
        try:
            season=g['periods']['season'];verified_window(season,gid,3)
            if season.get('counter_agreement') is not True:
                differences=season.get('counter_mismatches')
                # GSAx 5v5 does not use the shot counter. Keep discrepancies in metadata;
                # an unclear discrepancy or a discrepancy in date, goals or minutes still blocks.
                if not (winner and isinstance(differences,dict) and differences and
                        all(fields==['ongoal'] for fields in differences.values())):
                    raise ValueError('Contadores de portero discrepantes')
            s=season['situations']['5on5'];minutes=s['sample_minutes'];t=s['totals'];rate=s['metrics']['gsax_per60']
            if (s.get('coverage_verified') is not True or not finite(minutes) or minutes<150 or not finite(rate) or
                not all(finite(t.get(k)) and t[k]>=0 for k in ('xGoals','goals','icetime')) or
                not math.isclose(t['icetime']/60,minutes,rel_tol=1e-5,abs_tol=1e-5) or
                not math.isclose(rate,(t['xGoals']-t['goals'])*60/minutes,rel_tol=1e-5,abs_tol=1e-5)):
                raise ValueError('Resumen 5v5 de portero no verificado')
            values[str(pid)]=dict(player_id=str(pid),name=g['name'],gsax60=rate,games=season['sample_games'],minutes=minutes,
                danger_coverage_verified=s.get('quality',{}).get('danger',{}).get('coverage_verified') is True,
                **({'shot_count_discrepancy':season.get('counter_mismatches',{})} if winner else {}))
        except (KeyError,TypeError,ValueError):continue
    return values


def winner_lineup(side, roster):
    """Use supported units only; unavailable slots contribute no inferred difference."""
    if side.get('lineup_status') not in {'confirmed','projected','partial','disputed'}:
        raise ValueError('Sin alineación prepartido contrastada')
    groups={}; skipped=[]; seen=set(); processed=set()
    listed={str(p['player_id']):str(p.get('status')) for p in side.get('injuries',[])
            if p.get('player_id') and p.get('status') not in {'available','healthy'}}
    slots={'f1':3,'f2':3,'f3':3,'f4':3,'d1':2,'d2':2,'d3':2}
    for group in side['groups']:
        name=group['group']
        if name not in slots:continue
        if name in processed:raise ValueError('Unidades repetidas')
        processed.add(name)
        if group.get('status') not in {'projected','confirmed'} or len(group['players'])!=slots[name]:
            skipped.append(name);continue
        for p in group['players']:
            if p.get('identity_status')!='matched' or not p.get('player_id'):continue
            pid=str(p['player_id'])
            if pid in seen:raise ValueError('Jugadores repetidos')
            seen.add(pid)
            if pid in listed or pid not in roster or 'points' not in roster[pid]['rates']:continue
            if (roster[pid].get('position')=='D')!=(name.startswith('d')):continue
            groups[pid]=name
    forwards=sum(name.startswith('f') for name in groups.values())
    defense=len(groups)-forwards
    if len(groups)<15 or forwards<9 or defense<4:
        raise ValueError(f'Cobertura insuficiente de alineación: {len(groups)}/18 ({forwards} F, {defense} D)')
    candidates=[p for p in roster.values() if 'points' in p['rates'] and p.get('position') not in {'G',None}]
    ranked=sorted(candidates,key=lambda p:(-p['expected_minutes'],p['player_id']))
    if len(groups)==18:
        usual=ranked[:18] # same reference as the original complete-lineup experiment
    else:
        usual=[p for p in ranked if p['position']!='D'][:forwards]+[p for p in ranked if p['position']=='D'][:defense]
    if len(usual)!=len(groups):raise ValueError('Plantilla de referencia incompleta')
    def contribution(p):return p['rates']['points']*p['expected_minutes']/60
    delta=sum(contribution(roster[pid]) for pid in groups)-sum(map(contribution,usual))
    return dict(lineup_status=side['lineup_status'],lineup_points_change=delta,verified_slots=len(groups),
                total_slots=18,excluded_units=skipped,selected_player_ids=list(groups),
                listed_availability=listed,baseline_player_ids=[p['player_id'] for p in usual])


def winner_features(entry, docs, pairs, available, refs):
    base={k:entry[k] for k in ('game_id','season','game_type','start_time_utc','home_team_id','away_team_id')}
    gid=entry['game_id']; x,samples=feature_values(entry,docs['context'],docs['advanced'])
    context={}; score_x={}
    for side in ('home','away'):
        roster={}
        for pid,p in pairs['players'][side]['players'].items():
            try:
                roster[str(pid)]=official_player(p,gid)
            except (KeyError,TypeError,ValueError):continue
        try: data=winner_lineup(pairs['lineups'][side],roster)
        except (KeyError,TypeError,ValueError) as error:raise ValueError(f'{side}: {error}') from error
        pool=goalie_values(pairs['goalies'][side],gid,winner=True)
        starter=pairs['goalie_starters'][side];pid=str(starter.get('player_id'))
        if starter.get('identity_status')!='matched' or starter.get('status') not in {'confirmed','projected'} or pid not in pool:
            raise ValueError(f'{side}: Titular y resumen de portero sin cobertura verificable')
        context[side]={**data,'goalie_status':starter['status'],'goalie':pool[pid]}
    for side,opponent in [('home','away'),('away','home')]:
        crossed=.5*(pairs['advanced'][side]['periods']['season']['metrics']['xgf_per60']+
                    pairs['advanced'][opponent]['periods']['season']['metrics']['xga_per60'])
        score_x[side]=[crossed,x[1] if side=='home' else -x[1],context[opponent]['goalie']['gsax60'],
                       0.,context[side]['lineup_points_change']]
    sources=tuple(n for n in SOURCES if n!='special_teams')
    return {**base,'score_x':score_x,'samples':samples,'context':context,
        'sources':{n:{k:refs[n][k] for k in ('commit','file_sha256')} for n in sources},
        'input_available_at':max(available[n] for n in sources).isoformat(),
        'definition':'official_final_score_including_ot_so','lineup_policy':'supported_slots_matched_reference_v1'}



def pp_input(pair,side,gid,context_ids):
    opponent='away' if side=='home' else 'home'
    own=pair[side]['periods']['season'];other=pair[opponent]['periods']['season']
    for s,p in [(side,own),(opponent,other)]:
        verified_window(p,gid)
        if set(map(str,p['game_ids']))!=set(map(str,context_ids[s])):raise ValueError('PP/PK y contexto con historiales distintos')
    a,b=own['totals'],other['totals']
    for totals,key in [(a,'5on4_seconds'),(a,'5on4_xg'),(b,'4on5_seconds'),(b,'4on5_xg')]:
        if not finite(totals.get(key)) or totals[key]<0:raise ValueError('PP/PK sin totales verificados')
    if a['5on4_seconds']<=0 or b['4on5_seconds']<=0:raise ValueError('PP/PK sin minutos')
    ownrate=a['5on4_xg']*3600/a['5on4_seconds'];opprate=b['4on5_xg']*3600/b['4on5_seconds']
    for measured,reported in [(ownrate,own['metrics'].get('xgf_5on4_per60')),(opprate,other['metrics'].get('xga_4on5_per60'))]:
        if not finite(reported) or not math.isclose(measured,reported,rel_tol=1e-5,abs_tol=1e-5):raise ValueError('Tasa PP/PK incompatible')
    seconds=.5*(a['5on4_seconds']/own['sample_games']+b['4on5_seconds']/other['sample_games'])
    return .5*(ownrate+opprate)*seconds/3600


def extract(entry,now,reader=read_source):
    """Captura nueva únicamente antes del partido. Nunca reconstruye alineaciones pasadas."""
    if now+timedelta(seconds=90)>=instant(entry['start_time_utc']) or entry.get('result') is not None:
        raise ValueError('Fuera del margen de captura prepartido')
    refs=(entry.get('capture') or {}).get('inputs',{})
    docs={};pairs={};available={};issues={}
    for name in SOURCES:
        try:
            doc,pair,stamp=checked_source(entry,name,refs[name],reader)
            if stamp>=now:raise ValueError('Publicación todavía no disponible')
            if name in {'players','goalies','special_teams'} and doc.get('time_unit')!='seconds':raise ValueError('Unidad de tiempo no verificada')
            if name=='players' and (doc.get('calculation_version')!=2 or doc.get('official_coverage_policy')!='per_player_team_reference_v1'):
                raise ValueError('Versión o contraste oficial por jugador/equipo sin verificar')
            if name=='goalies' and doc.get('calculation_version')!=2:raise ValueError('Versión de resumen de porteros sin verificar')
            if name=='special_teams' and doc.get('matchup_data_version')!=1:raise ValueError('Versión PP/PK sin verificar')
            if name in {'lineups','goalie_starters'} and now-instant(doc['updated_at'])>timedelta(minutes=90):raise ValueError('Consulta anterior a 90 minutos')
            docs[name]=doc;pairs[name]=pair;available[name]=stamp
        except (KeyError,ValueError,TypeError,AttributeError) as error:issues[name]=str(error)
    base={k:entry[k] for k in ('game_id','season','game_type','start_time_utc','home_team_id','away_team_id')}
    gid=entry['game_id'];players=[];rosters={};lineups={};score=None;winner_inputs=None;scenario={};player_issues=[]
    needed={'context','advanced','players','lineups'}
    if needed<=set(docs):
        try:
            x,samples=feature_values(entry,docs['context'],docs['advanced'])
            for side in ('home','away'):
                roster={};selected,groups,listed=selected_lineup(pairs['lineups'][side]);lineups[side]=(selected,groups,listed)
                for pid,player in pairs['players'][side]['players'].items():
                    try:roster[str(pid)]=official_player(player,gid)
                    except (KeyError,TypeError,ValueError) as error:player_issues.append(dict(side=side,player_id=str(pid),reason=str(error)))
                rosters[side]=roster;opponent='away' if side=='home' else 'home'
                p=pairs['advanced'][opponent]['periods']['season'];t=p['totals'];minutes=p['sample_minutes'];rate=p['metrics'].get('sog_against_per60')
                if not finite(rate) or rate<0 or not math.isclose(rate,t['shotsOnGoalAgainst']*60/minutes,rel_tol=1e-5,abs_tol=1e-5):raise ValueError('SOG rival sin cobertura verificable')
                for pid in selected:
                    if pid in listed:
                        player_issues.append(dict(side=side,player_id=pid,reason='Figura con ausencia o disponibilidad incierta: '+str(listed[pid].get('status'))));continue
                    if pid not in roster:continue
                    names=('context','advanced','players','lineups');source={n:{k:refs[n][k] for k in ('commit','file_sha256')} for n in names}
                    players.append({**base,**roster[pid],side+'_team_id':entry[side+'_team_id'], 'team_id':entry[side+'_team_id'],'side':side,
                        'lineup':groups[pid],'opponent_sog_against60_5v5':rate,'sources':source,
                        'input_available_at':max(available[n] for n in names).isoformat(),
                        'definition':'participation_conditional_official_counts_ot_no_so'})
        except (KeyError,TypeError,ValueError) as error:issues['players_features']=str(error)
    else:issues['players_features']='Referencias necesarias ausentes: '+', '.join(sorted(needed-set(docs)))
    winner_sources=tuple(n for n in SOURCES if n!='special_teams')
    missing=set(winner_sources)-set(docs)
    if missing:issues['winner_features']='Referencias necesarias ausentes: '+', '.join(sorted(missing))
    else:
        try:winner_inputs=winner_features(entry,docs,pairs,available,refs)
        except (KeyError,TypeError,ValueError) as error:issues['winner_features']=str(error)
    if set(winner_sources)<=set(docs) and len(rosters)==2 and len(lineups)==2:
        try:
            context_ids={s:pairs['context'][s]['form']['game_ids'] for s in ('home','away')}
            score_x={};meta={};scenarios={};goalie={}
            for side in ('home','away'):
                selected,groups,listed=lineups[side];roster=rosters[side]
                if len(selected)!=18 or any(pid not in roster or 'points' not in roster[pid]['rates'] or pid in listed for pid in selected):
                    raise ValueError('Se necesitan 18 jugadores identificados, sin ausencia contradictoria y con puntos/TOI verificados: '+side)
                candidates=[p for p in roster.values() if 'points' in p['rates'] and p.get('position')!='G']
                # Composición alternativa de referencia por uso, no efecto causal de una baja.
                usual=sorted(candidates,key=lambda p:(-p['expected_minutes'],p['player_id']))[:18]
                if len(usual)!=18:raise ValueError('Plantilla de referencia incompleta')
                contribution=lambda p:p['rates']['points']*p['expected_minutes']/60
                delta=sum(contribution(roster[pid]) for pid in selected)-sum(contribution(p) for p in usual)
                pool=goalie_values(pairs['goalies'][side],gid);starter=pairs['goalie_starters'][side]
                pid=str(starter.get('player_id'))
                if starter.get('identity_status')!='matched' or starter.get('status') not in {'confirmed','projected'} or pid not in pool:
                    raise ValueError('Titular y resumen de portero sin cobertura verificable: '+side)
                goalie[side]=pool[pid];meta[side]=dict(lineup_status=pairs['lineups'][side]['lineup_status'],lineup_points_change=delta,
                    selected_player_ids=selected,listed_availability={p:str(v.get('status')) for p,v in listed.items()},baseline_player_ids=[p['player_id'] for p in usual],goalie_status=starter['status'],goalie=pool[pid])
                scenarios[side]=dict(goalies=[g for p,g in pool.items() if p!=pid],replacements=[])
                replacements=[p for p in candidates if p['player_id'] not in selected and p['player_id'] not in listed]
                for removed in selected:
                    alternatives=[p for p in replacements if (p.get('position')=='D')==(roster[removed].get('position')=='D')]
                    if alternatives:
                        replacement=max(alternatives,key=lambda p:p['expected_minutes'])
                        scenarios[side]['replacements'].append(dict(removed=removed,replacement=replacement['player_id'],
                            delta=contribution(replacement)-contribution(roster[removed])))
            for side,opponent in [('home','away'),('away','home')]:
                crossed=.5*(pairs['advanced'][side]['periods']['season']['metrics']['xgf_per60']+pairs['advanced'][opponent]['periods']['season']['metrics']['xga_per60'])
                score_x[side]=[crossed,x[1] if side=='home' else -x[1],goalie[opponent]['gsax60'],
                              0.,meta[side]['lineup_points_change']]
            for side in ('home','away'):
                score_x[side][3]=pp_input(pairs['special_teams'],side,gid,context_ids)
            score={**base,'score_x':score_x,'samples':samples,'context':meta,'scenarios':scenarios,
                'sources':{n:{k:refs[n][k] for k in ('commit','file_sha256')} for n in SOURCES},
                'input_available_at':max(available.values()).isoformat(),'definition':'official_final_score_including_ot_so'}
        except (KeyError,TypeError,ValueError) as error:issues['score_features']=str(error)
    else:issues['score_features']='Faltan fuentes o plantillas verificadas para el modelo ampliado'
    return dict(identity=base,score=score,winner_inputs=winner_inputs,players=players,issues=issues,player_issues=player_issues)

