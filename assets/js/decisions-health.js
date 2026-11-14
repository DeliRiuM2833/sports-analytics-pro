export const decisionsPending='Centro de decisiones · validación pendiente';
export const decisionsReady='Centro de decisiones · comparación manual';
export const decisionVersions={core_score:'nhl-final-score-context-5v5-v0.1',score:'nhl-final-score-enriched-v0.2',
  shots:'nhl-player-counts-usage-v0.1',goals:'nhl-player-counts-usage-v0.1',assists:'nhl-player-counts-usage-v0.1',points:'nhl-player-counts-usage-v0.1'};
const object=v=>v&&typeof v==='object'&&!Array.isArray(v);
const finite=v=>typeof v==='number'&&Number.isFinite(v);
const count=v=>Number.isInteger(v)&&v>=0;
const sameIdentity=(a,g)=>a?.game_id===String(g.id)&&a.start_time_utc===g.startTimeUTC&&a.season===g.season&&a.game_type===g.gameType&&a.home_team_id===g.homeTeam.id&&a.away_team_id===g.awayTeam.id;
export function caracasDate(now=Date.now()) {
  const parts=new Intl.DateTimeFormat('en-CA',{timeZone:'America/Caracas',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date(now));
  const get=k=>parts.find(p=>p.type===k).value;return `${get('year')}-${get('month')}-${get('day')}`;
}
export function inspectDecisions(view,schedule,now=Date.now()) {
  const d=view?.data;
  if(!d)return 'Centro de decisiones no disponible';
  const stamp=Date.parse(d.updated_at),scheduleStamp=Date.parse(schedule?.updated_at);
  if(!schedule||!Array.isArray(schedule.games)||schedule.date!==caracasDate(now)||!Number.isFinite(scheduleStamp)||scheduleStamp>now+5000||now-scheduleStamp>3*3600000||
    d.date!==schedule.date||!Number.isFinite(stamp)||stamp>now+5000||now-stamp>90*60000||d.calendar_issue)return 'Centro de decisiones sin vigencia verificable';
  if(d.schema_version!==1||d.version!=='nhl-decisions-v1'||d.confidence!==null||d.external_odds!==false||d.joint_probabilities!==null||
    !object(d.price_policy)||d.price_policy.version!=='nhl-binary-price-v1'||d.price_policy.target_return!=='0.08'||d.price_policy.uncertainty_adjustment!==null||
    !object(d.channels)||Object.keys(d.channels).length!==6||!object(d.games)||!Array.isArray(d.candidates)||!Array.isArray(d.limitations)||!object(d.counts)||
    !['candidates','candidate_games','enabled_channels'].every(k=>count(d.counts[k])))return 'Contrato del Centro de decisiones no verificado';
  if(!view.sources_match)return 'Fuentes del Centro de decisiones cambiadas o sin verificar';
  const ids=new Set(),gids=new Set();
  for(const [channel,version] of Object.entries(decisionVersions)){
    const c=d.channels[channel];
    if(!c||c.model_version!==version||typeof c.enabled!=='boolean'||(!c.enabled&&typeof c.reason!=='string'))return 'Canal del Centro de decisiones incompatible';
    if(c.enabled){
      const s=channel==='core_score'?view.core:view.suite,review=view.reviews?.channels?.[channel];
      if(s?.public_predictions_enabled!==true||(channel!=='core_score'&&!s.enabled_channels?.includes(channel))||
        !review||!view.checks||review.model_version!==version||review.source_fingerprint!==view.checks.source_fingerprint||
        view.checks.status!=='passed'||d.b6_source_fingerprint!==view.checks.source_fingerprint||
        c.review?.evaluation_sha256!==review.evaluation_sha256||!review.review_note?.trim())return 'Revisión del modelo suspendida o pendiente';
    }
  }
  for(const c of d.candidates){
    if(!object(c))return 'Candidata sin formato verificado';
    const g=schedule.games.find(g=>String(g.id)===c.game_id),e=c.evidence,channel=d.channels[c.channel];
    if(!g||!sameIdentity(d.games[c.game_id]?.identity,g)||ids.has(c.id)||!channel?.enabled||c.model_version!==decisionVersions[c.channel]||
      !finite(c.probability)||c.probability<=0||c.probability>=1||c.confidence!==null||c.priority!==null||
      c.decision!=='Comparar manualmente'||!/^\d+\.\d{2}$/.test(c.fair_odds)||!/^\d+\.\d{2}$/.test(c.minimum_odds)||
      Math.abs(Number(c.fair_odds)-1/c.probability)>.0050001||Number(c.minimum_odds)+1e-10<1.08/c.probability||Number(c.minimum_odds)-1.08/c.probability>.0100001||
      !e||!['input_sha256','forecast_sha256'].every(k=>/^[a-f0-9]{64}$/.test(e[k]))||
      !['input_publication','forecast_publication'].every(k=>/^[a-f0-9]{40}$/.test(e[k]?.commit)&&Number.isFinite(Date.parse(e[k]?.committed_at))&&Date.parse(e[k].committed_at)+1000<Date.parse(g.startTimeUTC))||
      e.input_publication.sha256!==e.input_sha256||e.forecast_publication.sha256!==e.forecast_sha256||
      !(Date.parse(e.training_cutoff)<=Date.parse(e.generated_at)&&Date.parse(e.generated_at)+90000<Date.parse(g.startTimeUTC)))return 'Precio, identidad o publicación sin verificar';
    const player=c.player_id!==null;
    if(c.scope!==(player?'official_player_counts_ot_without_so_conditional_on_participation':'official_final_score_including_ot_so')||
      player&&(!/^\d+$/.test(c.player_id)||typeof c.player_name!=='string'))return 'Definición del resultado incompatible';
    ids.add(c.id);gids.add(c.game_id);
  }
  if(d.counts.candidates!==ids.size||d.counts.candidate_games!==gids.size||d.counts.enabled_channels!==Object.values(d.channels).filter(c=>c.enabled).length)return 'Conteos del Centro de decisiones inconsistentes';
  if(d.candidates.length&&(!view.decision_checks||view.decision_checks.status!=='passed'||view.decision_checks.source_fingerprint!==d.source_fingerprint))return 'Programación del Centro de decisiones pendiente de comprobar';
  return d.candidates.length?decisionsReady:decisionsPending;
}
export function actionable(c,schedule,now=Date.now()) {
  const g=schedule?.games?.find(g=>String(g.id)===c.game_id);
  return !!g&&['FUT','PRE'].includes(g.gameState)&&g.gameScheduleState!=='PPD'&&g.gameType===2&&g.neutralSite!==true&&now+90000<Date.parse(g.startTimeUTC);
}
export async function readDecisionView(fetcher=fetch) {
  const names=['model_decisions','model_core_score_status','model_suite_status','model_suite_checks','model_suite_reviews','model_decisions_checks','schedule'];
  const values=await Promise.all(names.map(async name=>{
    try{const r=await fetcher(`data/nhl/${name}.json`,{cache:'no-store'});if(!r.ok)return null;const raw=await r.text();return {raw,data:JSON.parse(raw)};}catch{return null;}
  }));
  const [d,core,suite,checks,reviews,own,schedule]=values;
  let matches=!!d;
  for(const [i,name] of [[1,'model_core_score_status'],[2,'model_suite_status'],[3,'model_suite_checks'],[4,'model_suite_reviews'],[6,'schedule']]){
    const expected=d?.data?.source_files?.[name],v=values[i];
    if(!v){if(expected!==null)matches=false;continue;}
    try{const digest=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(v.raw));
      const hex=Array.from(new Uint8Array(digest),b=>b.toString(16).padStart(2,'0')).join('');
      if(hex!==expected?.sha256)matches=false;
    }catch{matches=false;}
  }
  return {data:d?.data||null,core:core?.data||null,suite:suite?.data||null,checks:checks?.data||null,
    reviews:reviews?.data||null,decision_checks:own?.data||null,schedule:schedule?.data||null,sources_match:matches};
}
export function decisionsDetail(view,schedule,now=Date.now()) {
  const issue=inspectDecisions(view,schedule,now),d=view?.data;
  if(![decisionsPending,decisionsReady].includes(issue))return 'Precios y recomendaciones bloqueados. Revisar versión, fuentes, calendario y pruebas en Actions. Registro manual independiente.';
  return `${d.counts.candidates} alternativas en ${d.counts.candidate_games} partidos distintos. Cuotas justas y mínimas: solo salidas B6 revisadas y publicadas. Sin edge de mercado ni confianza numérica. Combinadas: validación pendiente. Banca e historial: manuales y locales. xA, con/sin compañeros y cambios históricos de línea sin cobertura contrastada; discrepancias NHL/MoneyPuck conservadas.`;
}
