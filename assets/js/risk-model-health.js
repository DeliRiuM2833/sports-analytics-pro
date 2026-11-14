const versions={winner:'nhl-winner-context-5v5-v0.1',goals:'nhl-goals-final-context-5v5-v0.1',totals:'nhl-totals-final-context-5v5-v0.1'};
export const riskPending='Contexto de riesgo · efectos pendientes de cuantificar';
const count=v=>Number.isInteger(v)&&v>=0;
const finite=v=>typeof v==='number'&&Number.isFinite(v)&&v>0;
function validModel(m){
  return m&&typeof m.available==='boolean'&&[true,false,null].includes(m.registered)&&
    (m.training_games===null||count(m.training_games))&&(m.frozen===null||typeof m.frozen==='boolean')&&
    (m.extrapolation===null||count(m.extrapolation))&&(m.samples===null||['away','home'].every(s=>m.samples?.[s]&&
      (m.samples[s].games===null||(count(m.samples[s].games)&&m.samples[s].games>0))&&
      (m.samples[s].minutes===null||finite(m.samples[s].minutes))));
}
export function inspectModelRisk(data,schedule,now=Date.now()){
  if(!data)return 'Contexto de riesgo no disponible';
  if(data.schema_version!==1||data.risk_version!=='nhl-model-risk-context-v0.1'||data.kind!=='context_only'||
    data.confidence!==null||data.prediction_interval!==null||data.validation_status!=='Validación pendiente'||
    !Object.keys(versions).every(k=>data.model_versions?.[k]===versions[k])||!Array.isArray(data.limits)||
    !data.games||typeof data.games!=='object'||Array.isArray(data.games))return 'Formato del contexto de riesgo no verificado';
  const stamp=Date.parse(data.updated_at);
  if(data.date!==schedule.date||!Number.isFinite(stamp)||stamp>now+5000||now-stamp>90*60000)return 'Contexto de riesgo sin vigencia verificable';
  for(const game of schedule.games){const r=data.games[String(game.id)];
    if(!r||r.game_id!==String(game.id)||r.start_time_utc!==game.startTimeUTC||r.home_team_id!==game.homeTeam.id||r.away_team_id!==game.awayTeam.id||
      [r.quantified_goalie_effect,r.quantified_absence_effect,r.quantified_role_effect].some(v=>v!==null)||
      !(r.input_refs===null||(Array.isArray(r.input_refs)&&new Set(r.input_refs).size===r.input_refs.length))||
      !Object.keys(versions).every(k=>r.models?.[k]?.version===versions[k]&&validModel(r.models[k])))return 'Identidad o efectos del contexto de riesgo no verificados';
  }
  return riskPending;
}
export function riskStatusDetail(data,schedule,now=Date.now()){
  if(inspectModelRisk(data,schedule,now)!==riskPending)return 'Fuentes, muestras y seguimiento pendientes de verificar; efectos y confianza sin cuantificar.';
  return `${Object.keys(data.games).length} encuentros · referencias, muestras y publicación por modelo. Porteros, PP/PK, bajas y roles aún no incluidos; sin nota de confianza ni intervalos estimados.`;
}
