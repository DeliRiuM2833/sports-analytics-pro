export const corePending='Marcador base · validación pendiente';
export const coreReviewed='Marcador base revisado · seguimiento continuo';
const object=v=>v&&typeof v==='object'&&!Array.isArray(v);
const count=v=>Number.isInteger(v)&&v>=0;
const finite=v=>typeof v==='number'&&Number.isFinite(v);
const probability=v=>finite(v)&&v>=0&&v<=1;
const marketKeys=['home_win','home_minus_1_5','home_plus_1_5','away_minus_1_5','away_plus_1_5',
  'total_over_4_5','total_over_5_5','total_over_6_5','home_over_1_5','home_over_2_5','home_over_3_5',
  'away_over_1_5','away_over_2_5','away_over_3_5'];

export function experimentalMarketProbabilities(game){
  const probabilities=game?.experimental_market_probabilities;
  if(!verifiedCoreGame(game)||!object(probabilities)||
    Object.keys(probabilities).length!==marketKeys.length||!marketKeys.every(k=>probability(probabilities[k])))return null;
  return probabilities;
}

function verifiedCoreGame(game){
  return game?.scope_eligible===true&&game.captured===true&&game.registered===true&&
    game.publication_verified===true&&!game.review;
}

export function experimentalGoalMeans(game){
  const means=game?.experimental_goal_means;
  if(!verifiedCoreGame(game)||!['home','away','total'].every(k=>finite(means?.[k])&&means[k]>0))return null;
  if(Math.abs(means.home+means.away-means.total)>1e-9)return null;
  return means;
}

export function inspectCoreScore(data,schedule,now=Date.now()){
  if(!data)return 'Marcador base no disponible';
  if(data.schema_version!==1||data.model_version!=='nhl-final-score-context-5v5-v0.1'||data.scope!=='official_final_score_including_ot_so'||
    data.phase!=='shadow_core_score'||data.confidence!==null||data.evaluation_kind!=='prospective_published_frozen_predictions_only'||
    !object(data.counts)||!object(data.games)||typeof data.public_predictions_enabled!=='boolean'||!count(data.usable_historical_results)||!object(data.latest_training)||
    !object(data.training_available_by_season)||!Object.values(data.training_available_by_season).every(count))return 'Formato del marcador base no verificado';
  const stamp=Date.parse(data.updated_at);
  if(data.date!==schedule.date||!Number.isFinite(stamp)||stamp>now+5000||now-stamp>90*60000)return 'Marcador base sin vigencia verificable';
  const c=data.counts,e=data.evaluation;
  if(!['captured','registered','frozen','evaluated','review_cases','publication_errors'].every(k=>count(c[k]))||
    c.registered>c.captured||c.frozen>c.registered||c.evaluated>c.frozen||c.publication_errors>c.frozen||
    !e||e.n_observations!==c.evaluated||e.n_games!==c.evaluated||!count(e.n_dates)||e.n_dates>e.n_games||e.confidence!==null)return 'Conteos del marcador base inconsistentes';
  const enough=c.evaluated>=50&&e.n_dates>=10;
  if(!enough&&[e.brier,e.mae,e.calibration,e.interval_coverage].some(v=>v!==null))return 'Métricas del marcador base con muestra insuficiente';
  if(data.public_predictions_enabled&&(!enough||data.programming_checks?.status!=='passed'))return 'Marcador base activado sin comprobaciones suficientes';
  if(enough){
    if(![e.brier,e.mae,e.calibration,e.interval_coverage].every(object))return 'Diagnóstico del marcador base incompleto';
    if(!['model','constant','xg_only'].every(k=>object(e.brier[k])&&object(e.mae[k])&&['home','away','total'].every(s=>finite(e.mae[k][s])&&e.mae[k][s]>=0)))return 'Referencias del marcador base incompletas';
    for(const byMarket of Object.values(e.brier))if(!object(byMarket)||!Object.values(byMarket).every(probability))return 'Brier del marcador base no verificado';
    for(const byMagnitude of Object.values(e.mae))if(!object(byMagnitude)||!Object.values(byMagnitude).every(v=>finite(v)&&v>=0))return 'MAE del marcador base no verificado';
    for(const bins of Object.values(e.calibration)){
      if(!Array.isArray(bins)||bins.length!==5||bins.reduce((n,b)=>n+b.n,0)!==c.evaluated)return 'Calibración del marcador base incoherente';
      for(const b of bins)if(!count(b.n)||!count(b.n_games)||b.n_games>b.n||!probability(b.lower)||!probability(b.upper)||b.lower>=b.upper||
        (b.n<10||b.n_games<10?[b.mean_predicted,b.observed].some(v=>v!==null):![b.mean_predicted,b.observed].every(probability)))return 'Celdas de calibración del marcador base no verificadas';
    }
    for(const i of Object.values(e.interval_coverage))if(i.n!==c.evaluated||i.nominal_mass!==.9||!probability(i.observed)||!finite(i.mean_width)||i.mean_width<0)return 'Cobertura de intervalos del marcador base no verificada';
  }
  for(const game of schedule.games){const g=data.games[String(game.id)],i=g?.identity;
    if(!i||i.game_id!==String(game.id)||i.start_time_utc!==game.startTimeUTC||i.home_team_id!==game.homeTeam.id||i.away_team_id!==game.awayTeam.id||i.season!==game.season||i.game_type!==game.gameType||
      typeof g.scope_eligible!=='boolean'||typeof g.captured!=='boolean'||typeof g.registered!=='boolean'||typeof g.publication_verified!=='boolean'||
      !(g.extrapolations===null||count(g.extrapolations)))return 'Identidad del marcador base no verificada';
    const out=g.published_forecast;
    if(g.samples!==null&&!['home','away'].every(s=>g.samples?.[s]&&count(g.samples[s].games)&&g.samples[s].games>0&&finite(g.samples[s].minutes)&&g.samples[s].minutes>0))return 'Muestra del marcador base sin verificar';
    if(out!==null){const p=out?.prediction;
      if(!data.public_predictions_enabled||!g.publication_verified||g.review||!object(p?.probabilities)||Object.keys(p.probabilities).length!==14||!Object.values(p.probabilities).every(probability)||
        !['home','away','total'].every(k=>finite(p.means?.[k])&&p.means[k]>0&&count(p.intervals?.[k]?.lower)&&count(p.intervals?.[k]?.upper)&&p.intervals[k].lower<=p.intervals[k].upper))return 'Salida del marcador base sin revisión verificable';
    }
  }
  return c.review_cases||c.publication_errors?'Marcador base con casos para revisar':data.public_predictions_enabled?coreReviewed:corePending;
}
export function coreScoreDetail(data,schedule,now=Date.now()){
  const issue=inspectCoreScore(data,schedule,now);
  if(![corePending,coreReviewed,'Marcador base con casos para revisar'].includes(issue))return 'Contexto, 5v5, capturas y validación pendientes de verificar.';
  const c=data.counts;
  return `Contexto y xG 5v5 · final con OT/SO · capturas: ${c.captured}; pronósticos: ${c.registered}; evaluados: ${c.evaluated}. Historial verificable: ${data.usable_historical_results}. Ganador, puck line y totales. Brier, MAE, calibración y cobertura: ${data.evaluation.brier===null?'pendientes':'diagnóstico disponible'}. Alineaciones y porteros se supervisan en su ampliación; confianza: —.`;
}
