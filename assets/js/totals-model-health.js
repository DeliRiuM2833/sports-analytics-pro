export const totalsVersion='nhl-totals-final-context-5v5-v0.1';
export const totalsPending='Validación pendiente · seguimiento de totales';
export const totalsReview='Totales con publicación, horario o resultado pendientes de revisión';
const keys=['4.5','5.5','6.5'],classes=['1_to_4','5','6','7_or_more'];
const count=v=>Number.isInteger(v)&&v>=0;
const metric=v=>typeof v==='number'&&Number.isFinite(v)&&v>=0&&v<=1;

export function inspectTotalsStatus(data,schedule,now=Date.now()){
  if(!data)return 'Seguimiento de totales no disponible';
  if(data.schema_version!==1||data.phase!=='shadow_totals_evaluation'||data.model_version!==totalsVersion||
    data.scope!=='official_final_total_including_ot_so'||JSON.stringify(data.lines)!=='[4.5,5.5,6.5]'||
    data.validation_status!=='Validación pendiente'||data.evaluation_kind!=='prospective_published_predictions_only')return 'Versión o alcance de totales no verificados';
  if(data.date!==schedule.date)return 'Totales de otra jornada';
  const stamp=Date.parse(data.updated_at);
  if(!Number.isFinite(stamp)||stamp>now+5000||now-stamp>90*60000)return 'Totales sin vigencia verificable';
  const c=data.counts,e=data.evaluation;
  if(!c||!e||!['registered','frozen','evaluated','publication_errors','review_cases'].every(k=>count(c[k]))||
    c.evaluated>c.frozen||c.frozen>c.registered||c.publication_errors>c.registered||c.review_cases>c.registered||
    e.n_oos!==c.evaluated||!count(e.n_dates)||e.n_dates>e.n_oos||
    !(data.latest_training_games===null||(count(data.latest_training_games)&&data.latest_training_games>=40)))return 'Contadores de totales inconsistentes';
  if(!Array.isArray(data.training_coverage)||data.training_coverage.some(r=>!count(r.training_games)||!r.class_counts||
    !classes.every(k=>count(r.class_counts[k]))||classes.reduce((n,k)=>n+r.class_counts[k],0)!==r.training_games))return 'Cobertura de entrenamiento de totales no verificable';
  if(data.confidence!==null||data.probability_interval!==null||e.confidence!==null||e.probability_interval!==null||e.mae!==null)return 'Incertidumbre o MAE de totales no verificados';
  for(const k of keys){if(!e.outcome_counts?.[k]||!count(e.outcome_counts[k].over)||!count(e.outcome_counts[k].under)||e.outcome_counts[k].over+e.outcome_counts[k].under!==e.n_oos)return 'Resultados de totales inconsistentes';}
  if(e.n_oos<50||e.n_dates<10){
    if(['brier_model','brier_uniform','brier_constant','calibration'].some(k=>e[k]!==null))return 'Métricas de totales con muestra insuficiente';
  }else{
    if(!['brier_model','brier_uniform','brier_constant'].every(k=>e[k]&&keys.every(line=>metric(e[k][line])))||
      !e.calibration||!keys.every(k=>Array.isArray(e.calibration[k])&&e.calibration[k].length===5&&e.calibration[k].every(b=>
        count(b.sample)&&(b.sample<10?b.mean_predicted===null&&b.observed_over_rate===null:metric(b.mean_predicted)&&metric(b.observed_over_rate)))))return 'Brier o calibración de totales no verificables';
  }
  return c.publication_errors||c.review_cases?totalsReview:totalsPending;
}

export function inspectTotalsView(status,ledger,schedule,now=Date.now()){
  const issue=inspectTotalsStatus(status,schedule,now);
  if(![totalsPending,totalsReview].includes(issue))return {trusted:false,warning:issue};
  if(!ledger||ledger.schema_version!==1||ledger.model_version!==totalsVersion||ledger.scope!==status.scope||!ledger.games||typeof ledger.games!=='object'||Array.isArray(ledger.games))return {trusted:false,warning:'Falta el registro de totales'};
  const rows=Object.values(ledger.games),stamp=Date.parse(ledger.updated_at);
  if(rows.some(r=>!r||typeof r!=='object')||rows.length!==status.counts.registered||rows.filter(r=>r.frozen===true).length!==status.counts.frozen||
    !Number.isFinite(stamp)||stamp>Date.parse(status.updated_at)||stamp>now+5000)return {trusted:false,warning:'Estado y registro de totales no coinciden'};
  return {trusted:true,status,ledger,warning:issue===totalsReview?issue:null};
}

export function totalsStatusDetail(data,schedule,now=Date.now()){
  if(![totalsPending,totalsReview].includes(inspectTotalsStatus(data,schedule,now)))return 'Totales 4.5/5.5/6.5 con OT/SO · registro y métricas pendientes de verificar.';
  const c=data.counts,b=data.evaluation.brier_model;
  return `Totales 4.5/5.5/6.5 · ${data.model_version}; registrados: ${c.registered}; congelados: ${c.frozen}; evaluados: ${c.evaluated}. `+
    'Brier por línea: '+keys.map(k=>k+': '+(b?b[k].toFixed(3):'—')).join(' · ')+'. Calibración '+(data.evaluation.calibration?'diagnóstica disponible':'pendiente')+'.';
}
