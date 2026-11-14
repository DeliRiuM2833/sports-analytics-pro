"""Contadores oficiales individuales; una consulta por encuentro, sin rellenar DNP."""
import copy
from datetime import timedelta
import re

from audit_model_history import instant
from build_model_candidate import assert_fixture,identity
from model_goals import fingerprint
from player_sources import request_json

VERSION='nhl-player-official-results-v1'


def parse_boxscore(document,entry,checked_at):
    assert_fixture(entry,identity(document))
    result=entry['result']
    if document.get('gameState') not in {'FINAL','OFF'} or entry.get('result_discrepancy') or entry.get('fixture_change_detected'):
        raise ValueError('Resultado final pendiente o discrepante')
    if instant(checked_at)<=instant(entry['start_time_utc']):raise ValueError('Consulta de resultado anterior al inicio')
    finish=document.get('periodDescriptor',{}).get('periodType')
    if finish not in {'REG','OT','SO'} or result.get('finish') not in {None,finish}:raise ValueError('Tipo de final incompatible')
    players={};team_sums={}
    for side in ('home','away'):
        team=document[side+'Team'];score=team.get('score');sog=team.get('sog')
        if type(score) is not int or type(sog) is not int or min(score,sog)<0 or score!=result[side+'_final_score']:
            raise ValueError('Marcador o SOG colectivo no coincide con el resultado oficial')
        skaters=[]
        for group in ('forwards','defense'):
            rows=document.get('playerByGameStats',{}).get(side+'Team',{}).get(group)
            if not isinstance(rows,list):raise ValueError('Faltan patinadores oficiales')
            skaters+=rows
        totals=dict(goals=0,shots=0)
        for p in skaters:
            pid=str(p.get('playerId'));toi=p.get('toi')
            if not pid.isdigit() or pid in players or not isinstance(toi,str) or not re.fullmatch(r'\d{1,3}:[0-5]\d',toi):
                raise ValueError('Identidad, duplicados o TOI sin verificar')
            minutes,seconds=map(int,toi.split(':'));seconds+=60*minutes
            values={k:p.get(field) for k,field in [('shots','sog'),('goals','goals'),('assists','assists')]}
            if any(type(v) is not int or v<0 for v in values.values()):raise ValueError('Conteo individual ausente o no entero')
            values['points']=values['goals']+values['assists']
            if p.get('points') is not None and p['points']!=values['points']:raise ValueError('Puntos oficiales discrepantes')
            if values['goals']>values['shots']:raise ValueError('Goles mayores que SOG')
            if seconds==0 and any(values.values()):raise ValueError('Producción con TOI cero; requiere revisión')
            players[pid]=dict(player_id=pid,team_id=team['id'],seconds=seconds,participated=seconds>0,
                              counts=values if seconds>0 else None,status='appearance' if seconds>0 else 'DNP')
            totals['goals']+=values['goals'];totals['shots']+=values['shots']
        awarded=int(finish=='SO' and score>result[('away' if side=='home' else 'home')+'_final_score'])
        if totals['goals']!=score-awarded or totals['shots']!=sog:
            raise ValueError('Suma individual incompatible con goles sin SO o SOG del equipo')
        team_sums[side]=totals
    return dict(identity={k:entry[k] for k in ('game_id','season','game_type','start_time_utc','home_team_id','away_team_id')},
                observed_at=checked_at,generated_at=checked_at,source='https://api-web.nhle.com/v1/gamecenter/'+entry['game_id']+'/boxscore',
                raw_document_sha256=fingerprint(document),registry_result_sha256=fingerprint(result),finish=finish,
                definition='NHL official skater counts; OT included; shootout excluded; points=goals+assists',
                team_sums=team_sums,players=players)


def collect(previous,registry,needed,now,fetch=request_json,limit=4):
    out=copy.deepcopy(previous)
    if out.get('schema_version')!=1 or out.get('version')!=VERSION:raise ValueError('Versión de resultados individuales incompatible')
    pending=[registry['games'][gid] for gid in needed if gid in registry['games'] and registry['games'][gid].get('result') and
        gid not in out['games'] and not registry['games'][gid].get('fixture_change_detected') and
        now>=instant(registry['games'][gid]['start_time_utc'])+timedelta(hours=2) and
        (not out['checks'].get(gid) or now-instant(out['checks'][gid]['checked_at'])>=timedelta(hours=2))]
    pending.sort(key=lambda e:e['start_time_utc'])
    for entry in pending[:limit]:
        gid=entry['game_id'];out['checks'][gid]=dict(checked_at=now.isoformat(),error=None)
        try:
            doc,meta=fetch('https://api-web.nhle.com/v1/gamecenter/'+gid+'/boxscore')
            if instant(meta['checked_at'])>now+timedelta(minutes=5):raise ValueError('Consulta futura')
            body=parse_boxscore(doc,entry,meta['checked_at'])
            out['games'][gid]=dict(body=body,sha256=fingerprint(body),publication=None)
        except Exception as error:out['checks'][gid]['error']=type(error).__name__+': '+str(error)
    # No se sustituyen resultados anteriores; una corrección oficial genera revisión.
    for gid,saved in out['games'].items():
        if fingerprint(saved['body'])!=saved['sha256']:raise ValueError('Resultado individual modificado: '+gid)
        result=registry['games'].get(gid,{}).get('result')
        if result and fingerprint(result)!=saved['body']['registry_result_sha256']:
            saved['review']='Cambió la referencia oficial del marcador; conservar y revisar la etiqueta individual.'
    out['updated_at']=now.isoformat()
    return out
