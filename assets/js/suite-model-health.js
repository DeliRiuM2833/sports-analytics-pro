export const suitePending='Seguimiento ampliado · validación pendiente';
export const suiteChannels=['score','shots','goals','assists','points'];
const count=v=>Number.isInteger(v)&&v>=0;
const finite=v=>typeof v==='number'&&Number.isFinite(v);
const probability=v=>finite(v)&&v>=0&&v<=1;
const object=v=>v&&typeof v==='object'&&!Array.isArray(v);
const playerLines={shots:['1.5','2.5','3.5'],goals:['0.5'],assists:['0.5'],points:['0.5','1.5']};

export function experimentalPlayerPrediction(game,playerId,channel){
  const lines=playerLines[channel];
  const prediction=game?.experimental_player_forecasts?.[channel]?.[playerId];
  if(!lines||game?.scope_eligible!==true||game.review||!game.captured_components.includes('players')||
    !game.registered_channels.includes(channel)||game.forecasts[channel]?.publication_verified!==true||
    prediction?.conditional_on_participation!==true||!finite(prediction.mean)||prediction.mean<0||
    !object(prediction.probabilities)||Object.keys(prediction.probabilities).length!==lines.length||
    !lines.every(line=>probability(prediction.probabilities[line])))return null;
  return prediction;
}

export function inspectSuite(data,schedule,now=Date.now()){
  if(!data)return 'Seguimiento ampliado no disponible';
  if(data.schema_version!==1||data.suite_version!=='nhl-model-suite-v1'||data.score_version!=='nhl-final-score-enriched-v0.2'||
    data.player_version!=='nhl-player-counts-usage-v0.1'||data.phase!=='experimental_shadow'||!['Validación pendiente','Salidas revisadas; seguimiento continuo'].includes(data.validation_status)||
    data.confidence!==null||typeof data.public_predictions_enabled!=='boolean'||!Array.isArray(data.enabled_channels)||data.enabled_channels.some(k=>!suiteChannels.includes(k))||data.public_predictions_enabled!==(data.enabled_channels.length>0)||data.evaluation_kind!=='prospective_published_frozen_predictions_only'||
    !object(data.counts)||!object(data.games)||!Array.isArray(data.limits)||!count(data.label_errors)||!count(data.review_cases)||!count(data.dataset_rejections)||!count(data.excluded_appearances))return 'Formato del seguimiento ampliado no verificado';
  const stamp=Date.parse(data.updated_at);
  if(data.date!==schedule.date||!Number.isFinite(stamp)||stamp>now+5000||now-stamp>90*60000)return 'Seguimiento ampliado sin vigencia verificable';
  if(!object(data.usable_training)||!['score_games','player_games','player_appearances'].every(k=>count(data.usable_training[k])))return 'Cobertura de entrenamiento ampliado sin verificar';
  for(const channel of suiteChannels){
    const c=data.counts[channel],e=data.evaluation?.[channel];
    if(!c||!['captured','registered','frozen','evaluated','evaluated_games','publication_errors'].every(k=>count(c[k]))||
      c.registered>c.captured||c.frozen>c.registered||c.evaluated_games>c.frozen||c.evaluated_games>c.evaluated||c.publication_errors>c.frozen||
      !e||e.n_observations!==c.evaluated||e.n_games!==c.evaluated_games||!count(e.n_dates)||e.n_dates>e.n_games||e.confidence!==null)return 'Conteos del seguimiento ampliado inconsistentes';
    if(channel==='score'&&c.evaluated!==c.evaluated_games)return 'El marcador debe contar una vez cada partido';
    const enough=e.n_observations>=(channel==='score'?50:200)&&e.n_games>=50&&e.n_dates>=10;
    if(data.enabled_channels.includes(channel)&&!enough)return 'Activación sin muestra suficiente';
    if(!enough&&[e.brier,e.mae,e.calibration,e.interval_coverage].some(v=>v!==null))return 'Métricas ampliadas con muestra insuficiente';
    if(enough){
      if(![e.brier,e.mae,e.calibration,e.interval_coverage].every(object))return 'Falta el diagnóstico ampliado';
      for(const byMarket of Object.values(e.brier))if(!object(byMarket)||!Object.values(byMarket).every(probability))return 'Brier ampliado no válido';
      for(const byMagnitude of Object.values(e.mae))if(!object(byMagnitude)||!Object.values(byMagnitude).every(v=>finite(v)&&v>=0))return 'MAE ampliado no válido';
      for(const bins of Object.values(e.calibration)){
        if(!Array.isArray(bins)||bins.length!==5||bins.reduce((s,b)=>s+b.n,0)!==e.n_observations)return 'Calibración ampliada incoherente';
        for(const b of bins)if(!count(b.n)||!count(b.n_games)||b.n_games>b.n||!probability(b.lower)||!probability(b.upper)||b.lower>=b.upper||
          (b.n<10||b.n_games<10?[b.mean_predicted,b.observed].some(v=>v!==null):![b.mean_predicted,b.observed].every(probability)))return 'Celdas de calibración ampliada no verificadas';
      }
      for(const i of Object.values(e.interval_coverage))if(i.n!==e.n_observations||i.nominal_mass!==.9||!probability(i.observed)||!finite(i.mean_width)||i.mean_width<0)return 'Cobertura de intervalos no verificada';
    }
  }
  for(const game of schedule.games){const g=data.games[String(game.id)],i=g?.identity;
    if(!i||i.game_id!==String(game.id)||i.start_time_utc!==game.startTimeUTC||i.home_team_id!==game.homeTeam.id||i.away_team_id!==game.awayTeam.id||
      i.season!==game.season||i.game_type!==game.gameType||!Array.isArray(g.players)||!Array.isArray(g.captured_components)||!Array.isArray(g.registered_channels)||!object(g.forecasts)||!object(g.issues)||!Array.isArray(g.player_rejections))return 'Identidad o cobertura ampliada sin verificar';
    if(!object(g.published_forecasts)||Object.keys(g.published_forecasts).some(k=>!data.enabled_channels.includes(k)))return 'Salidas ampliadas sin revisión registrada';
    for(const [channel,output] of Object.entries(g.published_forecasts)){
      if(channel==='score'){
        const p=output?.prediction;
        if(!object(p?.probabilities)||Object.keys(p.probabilities).length!==14||!Object.values(p.probabilities).every(probability)||
          !['home','away','total'].every(k=>finite(p.means?.[k])&&p.means[k]>0&&count(p.intervals?.[k]?.lower)&&count(p.intervals?.[k]?.upper)&&p.intervals[k].lower<=p.intervals[k].upper))return 'Marcador publicado sin formato verificado';
      }else{
        if(!Array.isArray(output?.players))return 'Conteos publicados sin formato verificado';
        for(const row of output.players){const p=row.prediction;
          if(typeof row.player_id!=='string'||typeof row.name!=='string'||!finite(p?.mean)||p.mean<0||p.conditional_on_participation!==true||
            !object(p.probabilities)||!Object.values(p.probabilities).every(probability))return 'Probabilidad individual publicada sin verificar';
        }
      }
    }
    for(const f of Object.values(g.forecasts))if(!count(f.training_games)||!count(f.scenario_count)||!count(f.extrapolations)||typeof f.publication_verified!=='boolean')return 'Muestra o escenarios sin verificar';
    for(const p of g.players)if(typeof p.name!=='string'||!['home','away'].includes(p.side)||!finite(p.expected_minutes)||p.expected_minutes<=0||
      !count(p.sample?.season?.appearances)||!count(p.sample?.last5?.appearances)||!p.lineup)return 'Muestra individual ampliada sin verificar';
  }
  if(data.label_errors||data.review_cases||suiteChannels.some(k=>data.counts[k].publication_errors))return 'Seguimiento ampliado con casos para revisar';
  return suitePending;
}
export function suiteStatusDetail(data,schedule,now=Date.now(),kind='score'){
  const issue=inspectSuite(data,schedule,now);
  if(![suitePending,'Seguimiento ampliado con casos para revisar'].includes(issue))return 'Capturas, resultados oficiales y validación pendientes de verificar.';
  const c=data.counts[kind];
  return `${kind==='score'?'Marcador final con OT/SO; ganador, puck line y totales':'Conteos oficiales con OT, sin SO; condicional a participar'}. Capturas: ${c.captured}; pronósticos: ${c.registered}; partidos evaluados: ${c.evaluated_games}. Brier, MAE, calibración y cobertura de intervalos: ${data.evaluation[kind].brier===null?'pendientes':'diagnóstico disponible'}. Casos excluidos de los datos evaluables: ${data.dataset_rejections}, incluidos DNP/no observados: ${data.excluded_appearances}. Confianza: —. ${data.closure?.implementation||''} ${kind==='score'?'Escenarios de portero y composición; sensibilidad y cobertura se supervisan por separado.':'SOG, goles, asistencias y puntos se evalúan por separado; los DNP permanecen ausentes.'}`;
}
