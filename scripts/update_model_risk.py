"""Contexto verificable del riesgo; no estima confianza ni efectos causales."""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path

from audit_model_history import INPUTS, decode_document, instant
from model_base import VERSION as WINNER_VERSION, finite
from model_goals import VERSION as GOALS_VERSION
from model_totals import VERSION as TOTALS_VERSION
from update_lineups import atomic_json
from update_model_shadow import digest

ROOT=Path(__file__).resolve().parents[1]
VERSION='nhl-model-risk-context-v0.1'
VERSIONS=dict(winner=WINNER_VERSION,goals=GOALS_VERSION,totals=TOTALS_VERSION)


def source_context(document,game,name,now):
    unknown=dict(available=False,updated_at=None,away='unknown',home='unknown',reason='Contexto no verificable')
    try:
        if not document:return {**unknown,'reason':'Fuente ausente'}
        if document.get('schema_version')!=1 or document.get('date')!=game['gameDate']:
            return {**unknown,'reason':'Documento de otra jornada o sin esquema verificado'}
        if name=='lineups' and document.get('mode')!='production':return {**unknown,'reason':'Sin publicación de producción'}
        stamp=instant(document['updated_at'])
        pair=document['games'][str(game['id'])]
        start=pair.get('start_time_utc') or pair.get('reference_start_time_utc')
        if not -timedelta(seconds=5)<=now-stamp<=timedelta(minutes=90):
            return {**unknown,'updated_at':document['updated_at'],'reason':'Consulta fuera de vigencia'}
        if instant(start)!=instant(game['startTimeUTC']):return {**unknown,'reason':'Inicio no coincidente'}
        if pair.get('status') in {'no_pregame_snapshot','no_pregame_candidate'}:return {**unknown,'reason':'Sin captura prepartido'}
        result=dict(available=True,updated_at=document['updated_at'],reason=None)
        key='status' if name=='goalie_starters' else 'lineup_status'
        for side in ('away','home'):
            if pair[side]['team_id']!=game[side+'Team']['id']:return {**unknown,'reason':'Equipo no coincidente'}
            value=pair[side].get(key)
            result[side]=value if value in {'confirmed','projected'} else 'unknown'
        return result
    except (KeyError,TypeError,ValueError,AttributeError):
        return unknown


def model_context(ledger,gid,kind):
    unknown=dict(available=False,version=VERSIONS[kind],registered=None,training_games=None,
                 publication='unknown',frozen=None,samples=None,extrapolation=None)
    if not ledger or ledger.get('schema_version')!=1 or ledger.get('model_version')!=VERSIONS[kind]:return unknown
    result={**unknown,'available':True,'registered':False}
    entry=ledger.get('games',{}).get(gid)
    if not entry:return result
    body=entry.get('prediction')
    if (not isinstance(body,dict) or entry.get('prediction_sha256')!=digest(body) or
        body.get('model_version',body.get('version'))!=VERSIONS[kind]):
        return {**unknown,'issue':'Cuerpo del pronóstico pendiente de verificar'}
    result.update(registered=True,generated_at=body.get('generated_at'),input_available_at=body.get('input_available_at'),
        training_cutoff=body.get('training_cutoff'),publication=entry.get('publication_status','unknown'),frozen=entry.get('frozen'),
        review=bool(entry.get('timing_review') or entry.get('result_review')))
    model=ledger.get('models',{}).get(body.get('model_id'))
    if isinstance(model,dict) and digest(model)==body.get('model_id'):
        n=model.get('training_games')
        result['training_games']=n if type(n) is int and n>=0 else None
    samples={}
    for side in ('away','home'):
        sample=(body.get('samples') or {}).get(side,{})
        n,minutes=sample.get('games'),sample.get('minutes')
        samples[side]=dict(games=n if type(n) is int and n>0 else None,
            minutes=minutes if finite(minutes) and minutes>0 else None)
    result['samples']=samples
    extrapolation=body.get('extrapolation')
    result['extrapolation']=len(extrapolation) if isinstance(extrapolation,list) else None
    return result


def build(registry,schedule,ledgers,sources,now):
    games={}
    for game in schedule['games']:
        gid=str(game['id']);record=registry.get('games',{}).get(gid)
        capture=(record or {}).get('capture')
        same=bool(record and all(record.get(k)==v for k,v in dict(game_id=gid,season=game['season'],game_type=game['gameType'],
            start_time_utc=game['startTimeUTC'],away_team_id=game['awayTeam']['id'],home_team_id=game['homeTeam']['id']).items()))
        refs=capture.get('inputs') if same and isinstance(capture,dict) else None
        rejected=capture.get('rejections') if same and isinstance(capture,dict) else None
        games[gid]=dict(game_id=gid,start_time_utc=game['startTimeUTC'],away_team_id=game['awayTeam']['id'],home_team_id=game['homeTeam']['id'],
            neutral_site=game.get('neutralSite') is True,phase=game['gameType'],
            input_refs=sorted(refs) if isinstance(refs,dict) else None,
            input_rejections=rejected if isinstance(rejected,dict) else None,
            capture_at=capture.get('captured_at') if same and isinstance(capture,dict) else None,
            models={kind:model_context(ledgers.get(kind),gid,kind) if same else model_context(None,gid,kind) for kind in VERSIONS},
            goalie_context=source_context(sources.get('goalie_starters'),game,'goalie_starters',now),
            lineup_context=source_context(sources.get('lineups'),game,'lineups',now),
            quantified_goalie_effect=None,quantified_absence_effect=None,quantified_role_effect=None)
    return dict(schema_version=1,risk_version=VERSION,kind='context_only',date=schedule['date'],updated_at=now.isoformat(),games=games,
        model_versions=VERSIONS,expected_inputs=list(INPUTS),confidence=None,prediction_interval=None,
        validation_status='Validación pendiente',
        limits=['Los modelos actuales usan xG 5v5 y descanso; porteros, PP/PK, bajas y roles aún no entran en el cálculo.',
            'Siete referencias temporales no certifican cobertura completa de todas las métricas.',
            'Una lista sin lesionados no demuestra disponibilidad; dos alineaciones proyectadas no confirman una alineación.',
            'Las frecuencias de props son descriptivas. La extrapolación no es un intervalo de incertidumbre.'])


def main():
    if os.environ.get('GITHUB_ACTIONS')!='true':raise SystemExit('Ejecutar desde GitHub Actions.')
    def read(name):
        p=ROOT/'data/nhl'/f'{name}.json'
        return decode_document(p.read_bytes()) if p.exists() else None
    schedule,registry=read('schedule'),read('model_registry')
    if not schedule or not registry:raise ValueError('Calendario o registro no disponibles')
    ledgers={k:read(n) for k,n in [('winner','model_shadow'),('goals','model_goals_shadow'),('totals','model_totals_shadow')]}
    result=build(registry,schedule,ledgers,{n:read(n) for n in ['goalie_starters','lineups']},datetime.now(timezone.utc))
    atomic_json(ROOT/'data/nhl/model_risk.json',result)
    atomic_json(ROOT/'diagnostics/model-risk/report.json',dict(status='context_only',risk_version=VERSION,games=len(result['games']),
        missing_capture_games=sum(v['input_refs'] is None for v in result['games'].values()),confidence=None))


if __name__=='__main__':main()
