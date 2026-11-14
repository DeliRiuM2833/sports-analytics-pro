export const goalsVersion='nhl-goals-final-context-5v5-v0.1';
export const goalsPending='Validación pendiente · seguimiento de goles';
export const goalsReview='Proyecciones de goles con publicación, horario o resultado pendientes de revisión';
const count=v=>Number.isInteger(v)&&v>=0;
const finite=v=>typeof v==='number'&&Number.isFinite(v)&&v>=0;

export function inspectGoalsStatus(data,schedule,now=Date.now()){
  if(!data)return 'Seguimiento de goles no disponible';
  if(data.schema_version!==1||data.phase!=='shadow_goals_evaluation'||data.model_version!==goalsVersion||
    data.scope!=='official_final_score_including_ot_so'||data.validation_status!=='Validación pendiente'||
    data.evaluation_kind!=='prospective_published_predictions_only')return 'Formato o versión del seguimiento de goles no verificados';
  if(data.date!==schedule.date)return 'Seguimiento de goles de otra jornada';
  const stamp=Date.parse(data.updated_at);
  if(!Number.isFinite(stamp)||stamp>now+5000)return 'Fecha del seguimiento de goles no válida';
  if(now-stamp>90*60000)return 'Seguimiento de goles sin renovar durante más de 90 minutos';
  const c=data.counts,e=data.evaluation;
  if(!c||!e||!['registered','frozen','evaluated','publication_errors','review_cases'].every(k=>count(c[k]))||
    c.evaluated>c.frozen||c.frozen>c.registered||c.publication_errors>c.registered||c.review_cases>c.registered||
    e.n_oos!==c.evaluated||!count(e.n_dates)||e.n_dates>e.n_oos||
    (e.n_oos===0&&e.n_dates!==0)||!((data.latest_training_games===null)||(count(data.latest_training_games)&&data.latest_training_games>=20)))return 'Contadores del seguimiento de goles inconsistentes';
  if(data.confidence!==null||data.prediction_interval!==null||data.over_under_probabilities!==null||
    e.brier!==null||e.calibration!==null||e.confidence!==null||e.prediction_interval!==null)return 'Probabilidades o incertidumbre de goles sin modelo verificable';
  for(const key of ['mae_model','mae_baseline_mean','mae_baseline_median']){
    if(e.n_oos<50||e.n_dates<10){if(e[key]!==null)return 'MAE de goles con muestra insuficiente';}
    else if(!e[key]||!['home','away','total','per_team'].every(k=>finite(e[key][k]))||
      Math.abs((e[key].home+e[key].away)/2-e[key].per_team)>1e-10)return 'MAE de goles no verificable';
  }
  return c.publication_errors||c.review_cases?goalsReview:goalsPending;
}

export function inspectGoalsView(status,ledger,schedule,now=Date.now()){
  const issue=inspectGoalsStatus(status,schedule,now);
  if(![goalsPending,goalsReview].includes(issue))return {trusted:false,warning:issue};
  if(!ledger||ledger.schema_version!==1||ledger.model_version!==goalsVersion||ledger.scope!==status.scope||
    !ledger.games||typeof ledger.games!=='object'||Array.isArray(ledger.games))return {trusted:false,warning:'Falta el registro de proyecciones de goles'};
  const entries=Object.values(ledger.games),stamp=Date.parse(ledger.updated_at);
  if(entries.some(e=>!e||typeof e!=='object'||Array.isArray(e))||entries.length!==status.counts.registered||entries.filter(e=>e.frozen===true).length!==status.counts.frozen||
    !Number.isFinite(stamp)||stamp>Date.parse(status.updated_at)||stamp>now+5000)return {trusted:false,warning:'El estado y el registro de goles no coinciden'};
  return {trusted:true,status,ledger,warning:issue===goalsReview?issue:null};
}

export function goalsStatusDetail(data,schedule,now=Date.now()){
  const issue=inspectGoalsStatus(data,schedule,now);
  if(![goalsPending,goalsReview].includes(issue))return 'Goles finales por equipo y total con OT/SO · registro y MAE pendientes de verificar.';
  const c=data.counts,m=data.evaluation.mae_model;
  const format=v=>finite(v)?v.toFixed(3):'—';
  return `Goles finales con OT/SO · versión ${data.model_version}; registrados: ${c.registered}; congelados: ${c.frozen}; evaluados: ${c.evaluated}. `+
    `MAE por equipo: ${format(m?.per_team)} goles; MAE del total: ${format(m?.total)} goles. `+
    'Sin probabilidades de totales, confianza ni intervalos estimados.';
}
