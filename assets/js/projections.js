import {inspectCoreScore,corePending,coreReviewed,experimentalMarketProbabilities,experimentalGoalMeans} from './core-score-health.js?v=core-score-v3';
import {inspectSuite,suitePending,suiteChannels,experimentalPlayerPrediction} from './suite-model-health.js?v=suite-v2';
import {inspectTotalsView} from './totals-model-health.js?v=totals-shadow-v1';
import {inspectModelRisk,riskPending} from './risk-model-health.js?v=model-risk-v1';
import {inspectGoalsView} from './goals-model-health.js?v=goals-shadow-v1';
import {inspectModelStatus} from './model-health.js?v=model-registry-v1';

const tabs=[['summary','Resumen'],['goals','Goles'],['markets','Mercados'],['players','Jugadores'],['scenarios','Escenarios'],['quality','Fiabilidad']];
const expected=new Set(['Validación pendiente · seguimiento experimental','Validación pendiente · acumulando historial']);
const warnings=new Set(['Entradas del registro no legibles; validación pendiente','Resultados pendientes de recuperar; validación pendiente',
  'Capturas con publicación u horario pendientes de revisión; validación pendiente',
  'Pronósticos con publicación, horario o resultado pendientes de revisión']);
const number=v=>typeof v==='number'&&Number.isFinite(v);
const count=v=>Number.isInteger(v)&&v>=0;
const value=v=>v===null||v===undefined?'—':String(v);
const percent=v=>number(v)&&v>=0&&v<=1?`${Math.round(v*100)}%`:'—';
const experimentalPercent=v=>(v*100).toFixed(2)+'%';
const experimentalNotice='Pronóstico prepartido experimental del marcador base · validación estadística pendiente.';

function node(tag,className,text){const e=document.createElement(tag);if(className)e.className=className;if(text!==undefined)e.textContent=text;return e;}
function label(v){return typeof v==='string'?v:v?.default||'';}
function date(v){const n=Date.parse(v);return Number.isFinite(n)?new Intl.DateTimeFormat('es-VE',{timeZone:'America/Caracas',dateStyle:'short',timeStyle:'short'}).format(new Date(n)):'—';}
function note(text){return node('p','md-note',text);}
function table(headers,rows){
  const wrap=node('div','md-table-wrap'),t=node('table','md-table'),head=node('thead'),tr=node('tr');
  for(const title of headers){const th=node('th','',title);th.scope='col';tr.append(th);}head.append(tr);t.append(head);
  const body=node('tbody');for(const row of rows){const r=node('tr');for(const cell of row)r.append(node('td','',value(cell)));body.append(r);}t.append(body);wrap.append(t);return wrap;
}
function stat(title,v,context){const card=node('div','md-stat');card.append(node('p','md-sub',title),node('strong','',value(v)));if(context)card.append(note(context));return card;}
function section(title){const panel=node('div','md-panel');panel.append(node('h3','',title));return panel;}

export function inspectModelView(status,ledger,schedule,now=Date.now()){
  if(!status)return {trusted:false,warning:'El seguimiento todavía no está disponible para esta jornada.'};
  const issue=inspectModelStatus(status,schedule,now);
  if(!expected.has(issue)&&!warnings.has(issue))return {trusted:false,warning:issue||'Estado del modelo pendiente de verificar.'};
  if(status.phase==='history_accumulation')return {trusted:true,status,ledger:null,warning:warnings.has(issue)?issue:null};
  if(!ledger||ledger.schema_version!==1||ledger.model_version!==status.model_version||!ledger.games||typeof ledger.games!=='object'||Array.isArray(ledger.games)){
    return {trusted:false,warning:'Falta el registro de pronósticos correspondiente a este modelo.'};
  }
  if(Object.keys(ledger.games).length!==status.counts.shadow_predictions)return {trusted:false,warning:'Los conteos y el registro de pronósticos no coinciden.'};
  const captured=Date.parse(ledger.updated_at),published=Date.parse(status.updated_at);
  if(!Number.isFinite(captured)||captured>published||captured>now+5000)return {trusted:false,warning:'Las actualizaciones del registro y su estado no coinciden.'};
  return {trusted:true,status,ledger,warning:warnings.has(issue)?issue:null};
}

export async function enhanceModel(schedule,game,container){
  if(container.querySelector('#sap-model'))return;
  const root=node('section','model-panel');root.id='sap-model';root.setAttribute('aria-busy','true');
  const header=node('div','md-header'),identity=node('div');
  identity.append(node('p','md-eyebrow','SPORTS ANALYTICS PRO · NHL'),node('h2','','Modelo predictivo'),
    node('p','md-sub','Victoria final · incluye prórroga y shootout'));
  const badge=node('span','md-badge','Validación pendiente');header.append(identity,badge);root.append(header);
  const notice=node('p','md-warning');notice.hidden=true;notice.setAttribute('role','status');root.append(notice);
  const nav=node('div','md-tabs');nav.setAttribute('role','tablist');nav.setAttribute('aria-label','Modelo predictivo');root.append(nav);
  const view=node('div','md-view');view.id='model-panel-view';view.setAttribute('role','tabpanel');view.setAttribute('aria-live','polite');root.append(view);
  const updated=node('p','md-time','Actualizado: pendiente.');root.append(updated);container.append(root);
  let selected='summary',data={trusted:false},goalData={trusted:false},totalsData={trusted:false},riskData=null,riskWarning='Contexto de riesgo pendiente',suiteData=null,suiteWarning='Seguimiento ampliado no disponible',coreData=null,coreIssue='Marcador base no disponible',chosenPlayer=null,loading=true;
  const currentCount=key=>data.trusted&&count(data.status?.counts?.[key])?data.status.counts[key]:null;
  const statusForGame=()=>{
    const entry=data.trusted?data.ledger?.games?.[String(game.id)]:null;
    if(!entry)return {entry:null,text:'Sin pronóstico registrado para este encuentro'};
    const p=entry.prediction;
    if(!p||p.game_id!==String(game.id)||p.start_time_utc!==game.startTimeUTC||
      p.home_team_id!==game.homeTeam.id||p.away_team_id!==game.awayTeam.id)return {entry:null,text:'La captura del encuentro requiere revisión'};
    if(entry.timing_review||entry.result_review||entry.publication_status==='late_or_unverified_publication')return {entry,text:'Captura conservada para revisión'};
    return {entry,text:entry.frozen?'Pronóstico experimental congelado':entry.publication?'Pronóstico experimental registrado':'Publicación del pronóstico pendiente de verificar'};
  };
  function probabilityCards(win,format){
    const teams=node('div','md-teams');
    for(const [side,condition] of [['away','Visitante'],['home','Local']]){
      const team=game[side+'Team'],card=node('div','md-team');
      try{const url=new URL(team.logo);if(url.protocol==='https:'&&url.hostname==='assets.nhle.com'){
        const image=node('img');image.src=url.href;image.alt='';image.width=46;image.height=46;image.addEventListener('error',()=>image.remove(),{once:true});card.append(image);
      }}catch{}
      card.append(node('p','md-sub',condition),node('h3','',label(team.commonName)||team.abbrev),node('strong','md-prob',number(win)?format(side==='home'?win:1-win):'—'),node('p','md-sub','Probabilidad final'));
      teams.append(card);
    }
    return teams;
  }
  function renderSummary(){
    const reviewed=publicScore()?.probabilities;
    const experimental=reviewed?null:experimentalMarketProbabilities(coreGame());
    view.append(probabilityCards((reviewed||experimental)?.home_win,experimental?experimentalPercent:percent));
    if(experimental)view.append(node('p','md-warning',experimentalNotice));
    else if(reviewed)view.append(node('p','md-warning','Versión revisada: '+publicScoreName()+'; consultar validación y límites.'));
    else view.append(node('p','md-warning','Probabilidades visibles pendientes de validación.'));
    const capture=section('Seguimiento del clasificador de ganador'),current=statusForGame();capture.append(node('p','md-capture-state',current.text));
    if(current.entry)capture.append(note('Generado: '+date(current.entry.prediction.generated_at)+' · Caracas'));
    view.append(capture);
    const grid=node('div','md-stats');grid.append(stat('Registrados',currentCount('shadow_predictions'),'Pronósticos del seguimiento'),
      stat('Congelados',currentCount('shadow_frozen'),'Conservados tras el inicio'),stat('Fuera de muestra',currentCount('shadow_scored'),'Con resultado y publicación verificable'));view.append(grid);
    const method=section('Alcance de las versiones');method.append(note('El marcador base usa cruces xG 5v5 y descanso para ganador, puck line y totales. Tiene seguimiento independiente de la ampliación con porteros, PP/PK y alineaciones. Los conteos de jugadores conservan sus modelos propios.'));view.append(method,corePanel());
  }
  function renderGoals(){
    view.append(node('h3','','Proyección de goles'));
    const ps=publicScore(),fmt=v=>number(v)?v.toFixed(1):null;
    const experimental=ps?null:experimentalGoalMeans(coreGame());
    const means=ps?.means||experimental;
    const grid=node('div','md-stats');grid.append(stat(game.awayTeam.abbrev,fmt(means?.away),'Goles esperados'),stat(game.homeTeam.abbrev,fmt(means?.home),'Goles esperados'),stat('Total',fmt(means?.total),'Goles esperados'));view.append(grid);
    if(ps)view.append(table(['Intervalo del modelo','Límite inferior','Límite superior'],['away','home','total'].map(k=>[k,ps.intervals[k].lower,ps.intervals[k].upper])),note('Intervalos centrales de masa nominal 0.9. Consultar su cobertura observada en Fiabilidad; no son una nota de confianza.'));
    if(experimental)view.append(node('p','md-warning',experimentalNotice));
    else view.append(note(ps?'Se muestra el primer pronóstico con publicación comprobada de '+publicScoreName()+'; consultar Fiabilidad.':'Sin proyección prepartido verificada para este encuentro.'));
    view.append(corePanel(),goalTracking());
    view.append(note('Goles por equipo y total según el marcador final oficial, con OT y el gol asignado al ganador del SO.'));
  }
  function goalTracking(showMetrics=false){
    const panel=section(showMetrics?'Goles · MAE prospectivo':'Seguimiento de goles');panel.classList.add('md-goals-tracking');
    const s=goalData.trusted?goalData.status:null,c=s?.counts,e=s?.evaluation;
    if(goalData.warning)panel.append(note(goalData.warning));
    const n=k=>count(c?.[k])?c[k]:null;
    const grid=node('div','md-stats');grid.append(stat('Registrados',n('registered'),'Goles · primer pronóstico elegible'),stat('Congelados',n('frozen'),'Goles · conservados al inicio'),stat('Evaluados',n('evaluated'),'Goles · publicación prepartido comprobada'));panel.append(grid);
    const entry=goalData.trusted?goalData.ledger.games?.[String(game.id)]:null,p=entry?.prediction;
    const matching=p&&p.start_time_utc===game.startTimeUTC&&p.home_team_id===game.homeTeam.id&&p.away_team_id===game.awayTeam.id;
    let capture='Sin proyección de goles registrada para este encuentro';
    if(entry&&!matching)capture='La identidad de la proyección de goles requiere revisión';
    else if(matching)capture=entry.timing_review||entry.result_review||entry.publication_status==='late_or_unverified_publication'?'Proyección de goles conservada para revisión':entry.frozen?'Proyección experimental de goles congelada':entry.publication?'Proyección experimental de goles registrada':'Publicación de la proyección de goles pendiente de verificar';
    panel.append(note(capture));
    if(showMetrics){
      const fmt=v=>number(v)?v.toFixed(3):null;
      panel.append(table(['Estimación','MAE por equipo','MAE total'],[['Modelo de goles',fmt(e?.mae_model?.per_team),fmt(e?.mae_model?.total)],['Media anterior',fmt(e?.mae_baseline_mean?.per_team),fmt(e?.mae_baseline_mean?.total)],['Mediana anterior',fmt(e?.mae_baseline_median?.per_team),fmt(e?.mae_baseline_median?.total)]]));
      panel.append(note('MAE en goles sobre los mismos partidos fuera de muestra. Los agregados permanecen ausentes hasta 50 partidos y diez jornadas; alcanzar ese mínimo no certifica fiabilidad.'));
    }
    panel.append(note('Versión de goles: '+(s?.model_version||'—')+' · Último entrenamiento: '+(count(s?.latest_training_games)?s.latest_training_games+' partidos':'—')+' · Actualizado: '+(s?date(s.updated_at)+' · Caracas':'pendiente')));
    panel.append(note('Matchup xG 5v5 de temporada y descanso. Sin porteros, PP/PK, bajas ni alineaciones; confianza e intervalos pendientes.'));
    return panel;
  }
  function totalsTracking(metrics=false){
    const panel=section(metrics?'Totales · Brier y calibración':'Seguimiento de totales');panel.classList.add('md-totals-tracking');
    const s=totalsData.trusted?totalsData.status:null,c=s?.counts,e=s?.evaluation;
    if(totalsData.warning)panel.append(note(totalsData.warning));
    const n=k=>count(c?.[k])?c[k]:null,grid=node('div','md-stats');
    grid.append(stat('Registrados',n('registered'),'Partidos; tres líneas por partido'),stat('Congelados',n('frozen'),'Cuerpo original conservado'),stat('Evaluados',n('evaluated'),'Publicación prepartido comprobada'));panel.append(grid);
    const training=s?.training_coverage?.filter(r=>r.season===game.season)||[];
    panel.append(note('Pasado disponible para entrenar: '+(training.length?training[0].training_games:'—')+' partidos · Último ajuste: '+(count(s?.latest_training_games)?s.latest_training_games+' partidos':'—')));
    if(training.length)panel.append(table(['Categoría','Partidos'],[['1–4',training[0].class_counts['1_to_4']],['5',training[0].class_counts['5']],['6',training[0].class_counts['6']],['7 o más',training[0].class_counts['7_or_more']]]));
    panel.append(note('Se intenta el ajuste con 40 partidos y cinco casos por categoría. Es un mínimo operativo; no certifica fiabilidad.'));
    if(metrics){
      const fmt=v=>number(v)?v.toFixed(3):null;
      panel.append(table(['Línea','Modelo','Uniforme','Constante'],['4.5','5.5','6.5'].map(k=>[k,fmt(e?.brier_model?.[k]),fmt(e?.brier_uniform?.[k]),fmt(e?.brier_constant?.[k])])));
      for(const k of ['4.5','5.5','6.5']){
        if(e?.calibration?.[k])panel.append(node('h3','','Calibración over '+k),table(['Intervalo','Muestra','Predicho','Observado'],e.calibration[k].map(b=>[percent(b.lower)+'–'+percent(b.upper),b.sample,percent(b.mean_predicted),percent(b.observed_over_rate)])));
      }
      if(!e?.calibration)panel.append(note('Calibración pendiente de muestra suficiente. Brier por línea, sin duplicar el under ni triplicar el número de partidos.'));
    }
    panel.append(note('Actualizado: '+(s?date(s.updated_at)+' · Caracas':'pendiente')+' · Probabilidades individuales todavía ocultas.'));
    return panel;
  }
  function riskPanel(){
    const panel=section('Riesgo y cobertura');panel.classList.add('md-risk-panel');
    if(riskWarning){panel.append(note(riskWarning));return panel;}
    const r=riskData?.games?.[String(game.id)];if(!r){panel.append(note('Contexto del encuentro pendiente'));return panel;}
    const names={winner:'Ganador final',goals:'Medias de goles',totals:'Probabilidades de totales'};
    const publication=v=>({published_before_start:'Verificada antes del inicio',awaiting_commit_verification:'Pendiente de verificar',late_or_unverified_publication:'Publicación tardía o sin verificar',unknown:'—'}[v]||'—');
    panel.append(note('Referencias temporales: '+(Array.isArray(r.input_refs)?r.input_refs.length+'/7':'—')+' · Captura: '+date(r.capture_at)+' · Actualizado: '+date(riskData.updated_at)+' · Caracas'));
    if(r.input_rejections&&Object.keys(r.input_rejections).length)panel.append(node('p','md-warning','Referencias pendientes: '+Object.entries(r.input_rejections).map(([k,v])=>k+': '+v).join('; ')));
    if(r.neutral_site||r.phase!==2)panel.append(note('Fuera del alcance de estos modelos: sede neutral o fase distinta de temporada regular.'));
    panel.append(table(['Modelo','Muestra de ajuste','Publicación'],Object.keys(names).map(k=>{const m=r.models[k];return [names[k],m.training_games, m.registered===false?'Sin pronóstico':m.registered===null?'—':publication(m.publication)];})));
    for(const k of Object.keys(names)){
      const m=r.models[k];if(!m.registered)continue;
      panel.append(node('h3','',names[k]),table(['Situación / ventana','Partidos','Minutos'],['away','home'].map(side=>['5v5 · temporada · '+game[side+'Team'].abbrev,m.samples?.[side]?.games,m.samples?.[side]?.minutes===null||m.samples?.[side]?.minutes===undefined?null:m.samples[side].minutes.toFixed(1)])));
      panel.append(note('Fuera del rango de entrenamiento: '+(m.extrapolation===null?'sin comprobar':m.extrapolation+' variables')+' · '+(m.review?'Captura conservada para revisión':m.frozen?'Congelada':'Todavía sin congelar')));
    }
    const status=v=>({confirmed:'Confirmado según la fuente publicada',projected:'Proyectado',unknown:'Sin verificar'}[v]||'Sin verificar');
    panel.append(table(['Contexto actual','Visitante','Local'],[['Portero',status(r.goalie_context?.away),status(r.goalie_context?.home)],['Alineación',status(r.lineup_context?.away),status(r.lineup_context?.home)]]));
    for(const [title,source] of [['Porteros',r.goalie_context],['Alineaciones',r.lineup_context]])if(source?.reason)panel.append(note(title+': '+source.reason));
    panel.append(note('Consulta de porteros: '+date(r.goalie_context?.updated_at)+' · Consulta de alineaciones: '+date(r.lineup_context?.updated_at)+' · Caracas'));
    for(const text of riskData.limits)panel.append(note(text));
    panel.append(note('Efectos de porteros, bajas y roles: sin cuantificar. Confianza e intervalos: —. Las advertencias de discrepancias entre fuentes conservan su validez.'));
    return panel;
  }
  function trustedCore(){return coreData&&[corePending,coreReviewed,'Marcador base con casos para revisar'].includes(coreIssue);}
  function coreGame(){return trustedCore()?coreData.games[String(game.id)]:null;}
  function corePanel(metrics=false){
    const panel=section('Marcador base · contexto y 5v5');panel.classList.add('md-core-tracking');
    if(!trustedCore()){panel.append(note(coreIssue));return panel;}
    const c=coreData.counts,e=coreData.evaluation,g=coreGame(),grid=node('div','md-stats');
    grid.append(stat('Capturas',c.captured,'Entradas prepartido; todavía pueden no tener pronóstico'),stat('Pronósticos',c.registered,'Modelo de marcador final'),stat('Evaluados',c.evaluated,'Fuera de muestra; partidos únicos'));panel.append(grid);
    if(![corePending,coreReviewed].includes(coreIssue))panel.append(node('p','md-warning',coreIssue));
    panel.append(note('Historial con resultado verificable: '+coreData.usable_historical_results+' partidos · Entrenamiento disponible de esta temporada: '+(coreData.training_available_by_season[game.season]??0)+' · Mínimo de ajuste: 40. La captura y el entrenamiento no cuentan como validación.'));
    panel.append(note(g?.registered?(g.frozen?'Pronóstico base congelado.':'Pronóstico base guardado; publicación '+(g.publication_verified?'verificada.':'pendiente de comprobar.')):g?.captured?'Entrada del encuentro capturada; ajuste pendiente.':g?.scope_eligible?'Contexto o cobertura 5v5 pendientes para este encuentro.':'Sede neutral o fase fuera del alcance de esta versión.'));
    if(g?.samples)panel.append(table(['Ventana / situación','Partidos','Minutos'],['away','home'].map(side=>[game[side+'Team'].abbrev+' · temporada / 5v5',g.samples[side].games,g.samples[side].minutes.toFixed(1)])));
    if(g?.review)panel.append(node('p','md-warning',g.review));
    if(g?.extrapolations)panel.append(node('p','md-warning','Entradas fuera del rango de entrenamiento: '+g.extrapolations+'. Interpretación limitada; consultar muestra e intervalos.'));
    if(metrics){const fmt=v=>number(v)?v.toFixed(3):null;
      if(e.brier){
        panel.append(table(['Resultado','Brier modelo','Constante','Solo xG'],Object.keys(e.brier.model).map(k=>[k,fmt(e.brier.model[k]),fmt(e.brier.constant[k]),fmt(e.brier.xg_only[k])])));
        panel.append(table(['Magnitud','MAE modelo','Constante','Solo xG'],['home','away','total'].map(k=>[k,fmt(e.mae.model[k]),fmt(e.mae.constant[k]),fmt(e.mae.xg_only[k])])));
        const detail=node('details','md-method');detail.append(node('summary','','Calibración e intervalos del marcador base'));
        for(const [k,bins] of Object.entries(e.calibration))detail.append(node('h4','',k),table(['Intervalo','Casos','Predicho','Observado'],bins.map(b=>[percent(b.lower)+'–'+percent(b.upper),b.n,percent(b.mean_predicted),percent(b.observed)])));
        detail.append(table(['Intervalo marginal','Cobertura observada','Anchura media'],Object.entries(e.interval_coverage).map(([k,v])=>[k,percent(v.observed),v.mean_width.toFixed(2)])),note('Masa nominal del intervalo: 0.9. Se evalúa la cobertura real fuera de muestra; no es confianza en una selección.'));panel.append(detail);
      }else panel.append(note('Brier: — · MAE: — · Calibración y cobertura de intervalos: Validación pendiente. Se necesitan 50 partidos evaluados y diez jornadas; esos mínimos no certifican fiabilidad.'));
    }
    panel.append(note('No requiere datos individuales de los 18 jugadores. Las ausencias de alineaciones o porteros siguen visibles y limitan la interpretación; esta versión no estima sus efectos.'));
    panel.append(note('Versión: '+coreData.model_version+' · Actualizado: '+date(coreData.updated_at)+' · Caracas'));
    return panel;
  }
  const suiteNames={score:'Marcador ampliado',shots:'Tiros a puerta',goals:'Goles de jugadores',assists:'Asistencias',points:'Puntos'};
  function trustedSuite(){return suiteData&&[suitePending,'Seguimiento ampliado con casos para revisar'].includes(suiteWarning);}
  function suiteGame(){return trustedSuite()?suiteData.games[String(game.id)]:null;}
  function publicScore(){return coreGame()?.published_forecast?.prediction||suiteGame()?.published_forecasts?.score?.prediction||null;}
  function publicScoreName(){return coreGame()?.published_forecast?'Marcador base · contexto y 5v5':'Ampliación con porteros y alineaciones';}
  function publicPlayer(pid,target){return suiteGame()?.published_forecasts?.[target]?.players?.find(p=>p.player_id===pid)?.prediction||null;}
  function suitePanel(metrics=false,channel='score'){
    const panel=section(channel==='score'?'Ampliación con alineaciones · cobertura propia':suiteNames[channel]+' · seguimiento');panel.classList.add('md-suite-tracking');panel.dataset.channel=channel;
    if(!trustedSuite()){panel.append(note(suiteWarning||'Seguimiento ampliado pendiente'));return panel;}
    const c=suiteData.counts[channel],e=suiteData.evaluation[channel],g=suiteGame();
    if(suiteWarning!==suitePending)panel.append(node('p','md-warning',suiteWarning));
    const grid=node('div','md-stats');grid.append(stat('Capturas',c.captured,'Entradas guardadas antes del partido'),stat('Pronósticos',c.registered,'Nueva versión; no sustituye v0.1'),stat('Partidos evaluados',c.evaluated_games,'Fuera de muestra y publicación comprobada'));panel.append(grid);
    if(channel!=='score')panel.append(note('Apariciones evaluadas: '+c.evaluated+'. Varias apariciones del mismo partido no son partidos independientes.'));
    const t=suiteData.usable_training;
    panel.append(note(channel==='score'?'Entrenamiento utilizable: '+t.score_games+' partidos · Mínimo operativo: 60.':'Entrenamiento utilizable: '+t.player_appearances+' apariciones en '+t.player_games+' partidos · Mínimos operativos: 80 apariciones y 20 partidos, por variable.'));
    if(g&&!g.scope_eligible)panel.append(note('Encuentro fuera del alcance de esta versión: sede neutral o fase distinta de temporada regular.'));
    else if(g){
      const component=channel==='score'?'score':'players';
      panel.append(note(g.registered_channels.includes(channel)?'Pronóstico guardado; '+(g.frozen?'congelado.':'todavía previo al inicio.'):(g.captured_components.includes(component)?'Entrada capturada; ajuste o muestra pendientes.':'Cobertura de entradas pendiente para este encuentro.')));
      if(g.review)panel.append(node('p','md-warning',g.review));
      const reason=g.issues?.[channel==='score'?'score_features':'players_features'];if(reason)panel.append(note('Cobertura: '+reason));
    }
    if(metrics){
      const fmt=v=>number(v)?v.toFixed(3):null;
      if(e.brier){
        panel.append(table(['Resultado','Brier modelo','Referencia constante','Referencia con menos variables'],Object.keys(e.brier.model).map(k=>[k,fmt(e.brier.model[k]),fmt(e.brier.constant?.[k]),fmt((e.brier.context_5v5_rest||e.brier.prior_rate)?.[k])])));
        panel.append(table(['Magnitud','MAE modelo','Referencia constante','Referencia con menos variables'],Object.keys(e.mae.model).map(k=>[k,fmt(e.mae.model[k]),fmt(e.mae.constant?.[k]),fmt((e.mae.context_5v5_rest||e.mae.prior_rate)?.[k])])));
        const details=node('details','md-method');details.append(node('summary','','Calibración y cobertura de intervalos'));
        for(const [k,bins] of Object.entries(e.calibration))details.append(node('h4','',k),table(['Intervalo','Casos','Partidos','Predicho','Observado'],bins.map(b=>[percent(b.lower)+'–'+percent(b.upper),b.n,b.n_games,percent(b.mean_predicted),percent(b.observed)])));
        details.append(table(['Intervalo marginal','Muestra','Cobertura observada','Anchura media'],Object.entries(e.interval_coverage).map(([k,v])=>[k,v.n,percent(v.observed),fmt(v.mean_width)])));
        details.append(note('Intervalo central con masa nominal 0.9; la cobertura mostrada procede de resultados fuera de muestra. No expresa confianza en una selección.'));panel.append(details);
      }else panel.append(note('Brier: — · MAE: — · Calibración y cobertura de intervalos: Validación pendiente. Se necesitan 50 partidos y diez jornadas; jugadores requieren además 200 apariciones evaluadas por variable.'));
    }
    panel.append(note('Versión: '+(channel==='score'?suiteData.score_version:suiteData.player_version)+' · Actualizado: '+date(suiteData.updated_at)+' · Caracas'));
    return panel;
  }
  function renderMarkets(){
    const reviewed=publicScore()?.probabilities;
    const experimental=reviewed?null:experimentalMarketProbabilities(coreGame());
    const probabilities=reviewed||experimental;
    const revisedStatus=coreGame()?.published_forecast?'Modelo base revisado':'Versión ampliada revisada';
    const home=game.homeTeam.abbrev,away=game.awayTeam.abbrev;
    function row(label,key,complement=false){
      const p=probabilities?.[key];
      if(!number(p)||p<0||p>1){
        return [label+' · final','—',key==='home_win'?'Validación pendiente':'Candidato experimental'];
      }
      const probability=complement?1-p:p;
      if(experimental)return [label+' · final',experimentalPercent(probability),'Experimental'];
      return [label+' · final',percent(probability),revisedStatus];
    }
    function totals(side,team,lines){
      return lines.flatMap(line=>{
        const key=side+'_over_'+String(line).replace('.','_');
        const label=team?line+' '+team:String(line);
        return [row('Over '+label,key),row('Under '+label,key,true)];
      });
    }
    view.append(node('h3','','Probabilidades por mercado'));
    if(experimental)view.append(node('p','md-warning',experimentalNotice));
    view.append(table(['Resultado','Prob.','Estado'],[
      row(home+' gana','home_win'),row(away+' gana','home_win',true),
      row(home+' -1.5','home_minus_1_5'),row(home+' +1.5','home_plus_1_5'),
      row(away+' -1.5','away_minus_1_5'),row(away+' +1.5','away_plus_1_5'),
      ...totals('total','',[4.5,5.5,6.5]),
      ...totals('away',away,[1.5,2.5,3.5]),...totals('home',home,[1.5,2.5,3.5])
    ]));
    view.append(corePanel(),totalsTracking(),suitePanel());
    view.append(note('Ganador, puck line y totales con OT y SO según el marcador final oficial. Las métricas del candidato multinomial de totales corresponden a un modelo aparte.'));
  }
  function renderPlayers(){
    view.append(node('h3','','Proyecciones de jugadores'));
    const g=suiteGame(),players=g?.players||[];
    if(players.length){
      if(!players.some(p=>p.player_id===chosenPlayer))chosenPlayer=players[0].player_id;
      const picker=node('select','md-player-select');picker.id='model-player-selector';
      const pickerLabel=node('label','md-sub','Jugador · '+players.length+' con entrada verificada');pickerLabel.htmlFor=picker.id;
      for(const p of players){const option=node('option','',p.name+' · '+game[p.side+'Team'].abbrev);option.value=p.player_id;option.selected=p.player_id===chosenPlayer;picker.append(option);}
      picker.addEventListener('change',()=>{chosenPlayer=picker.value;render();});view.append(pickerLabel,picker);
      const p=players.find(p=>p.player_id===chosenPlayer),card=node('article','md-player-card');
      card.append(node('h4','',p.name+' · '+game[p.side+'Team'].abbrev),note(p.lineup.status==='confirmed'?'Confirmado según la fuente':'Proyectado'));
      card.append(note('Muestra: '+p.sample.season.appearances+' apariciones de temporada y '+p.sample.last5.appearances+' recientes. TOI de referencia: '+p.expected_minutes.toFixed(1)+' minutos.'));
      for(const k of ['shots','goals','assists','points']){
        const reviewed=publicPlayer(p.player_id,k);
        const experimental=reviewed?null:experimentalPlayerPrediction(g,p.player_id,k);
        const prediction=reviewed||experimental,row=node('div','md-player-prop');
        row.append(node('strong','',suiteNames[k]));
        if(prediction){
          const format=experimental?experimentalPercent:percent;
          row.append(note((experimental?'Experimental · ':'')+'Media: '+prediction.mean.toFixed(experimental?2:1)));
          for(const [line,over] of Object.entries(prediction.probabilities))row.append(note('Over '+line+': '+format(over)+' / Under '+line+': '+format(1-over)));
        }else row.append(note('Probabilidad: — · Sin pronóstico verificado'));
        card.append(row);
      }
      view.append(card);
    }else view.append(note('Sin entradas individuales verificadas para este encuentro.'));
    view.append(note('Modelos marginales de conteos oficiales; incluyen OT y excluyen SO. Condicionales a participar: una ausencia o DNP no es un cero. Minutos de referencia: media de últimas cinco apariciones disponibles, con mínimo tres. No equivale a un rol confirmado.'));
    view.append(note('Las frecuencias del análisis individual siguen siendo descriptivas. No se convierten en probabilidades de este modelo.'));
    if(g?.player_rejections?.length){const detail=node('details','md-method');detail.append(node('summary','','Cobertura individual pendiente'),table(['Equipo','Jugador / ID','Motivo'],g.player_rejections.map(p=>[p.side?game[p.side+'Team'].abbrev:'—',p.player_id,p.reason])));view.append(detail);}
    if(trustedSuite())view.append(table(['Modelo','Pron.','Partidos','Casos'],suiteChannels.filter(k=>k!=='score').map(k=>[suiteNames[k],suiteData.counts[k].registered,suiteData.counts[k].evaluated_games,suiteData.counts[k].evaluated])));
    else view.append(note(suiteWarning));
  }
  function renderScenarios(){
    const g=suiteGame();view.append(node('h3','','Escenarios y sensibilidad'));
    const state=channel=>g?.forecasts?.[channel]?.scenario_count?'Calculados en el registro experimental; validación pendiente':g?.captured_components?.includes(channel==='score'?'score':'players')?'Entradas disponibles; ajuste pendiente':'Cobertura pendiente';
    view.append(table(['Cambio hipotético','Método','Estado'],[['Otro portero con resumen verificado','Cambiar GSAx/60 del rival',state('score')],['Sustitución de un jugador identificado','Cambio de composición respecto al uso habitual',state('score')],['Dos minutos más o menos de TOI','TOI hipotético del modelo individual',state('shots')]]));
    view.append(note('Son respuestas del modelo al cambiar entradas, no efectos causales ni probabilidades de que ocurra el escenario. No se atribuye un cambio específico de PP1 a una muestra sin historial contrastado.'));
    if(g?.forecasts&&Object.keys(g.forecasts).length)view.append(table(['Modelo','Escenarios guardados','Entradas fuera del rango de entrenamiento'],Object.entries(g.forecasts).map(([k,v])=>[suiteNames[k],v.scenario_count,v.extrapolations])));
    const saved=suiteGame()?.published_forecasts?.score;
    if(saved?.scenarios?.length){const detail=node('details','md-method');detail.append(node('summary','','Cambios hipotéticos del marcador'),table(['Escenario','Jugador / sustitución','Cambio prob. local','Cambio goles total','Extrapolaciones'],saved.scenarios.map(x=>[x.kind,x.player_id||x.removed+' → '+x.replacement,x.pending?'—':(x.probability_delta_home_win*100).toFixed(1)+' puntos porcentuales',x.pending?'—':x.total_mean_delta.toFixed(2),x.extrapolation?.length??null])));view.append(detail);}
    for(const channel of suiteChannels.filter(k=>k!=='score')){const p=suiteGame()?.published_forecasts?.[channel];if(p?.players?.length){const detail=node('details','md-method');detail.append(node('summary','',suiteNames[channel]+' · TOI hipotético'),table(['Jugador','Minutos','Cambio media','Fuera del rango de ajuste'],p.players.flatMap(x=>x.scenarios.map(a=>[x.name,a.minutes.toFixed(1),a.mean_delta.toFixed(2),a.extrapolation.length]))));view.append(detail);}}
    const baseScenario=coreGame()?.published_forecast;
    if(baseScenario?.scenarios?.length){const detail=node('details','md-method');detail.append(node('summary','','Marcador base · sensibilidad del cruce xG'),table(['Equipo','Cambio xG/60','Cambio prob. local','Cambio goles total','Extrapolaciones'],baseScenario.scenarios.map(x=>[game[x.side+'Team'].abbrev,x.input_delta,x.pending?'—':(x.probability_delta_home_win*100).toFixed(1)+' puntos porcentuales',x.pending?'—':x.total_mean_delta.toFixed(2),x.extrapolation?.length??null])));view.append(detail);}
    view.append(corePanel(),suitePanel(),riskPanel());
    view.append(note('El contexto de riesgo anterior corresponde a las versiones v0.1; la versión ampliada se supervisa por separado. Efectos numéricos e intervalos por encuentro permanecen ocultos hasta revisar la validación.'));
  }
  function renderQuality(){
    const s=data.trusted?data.status:null,e=s?.evaluation,ledger=data.trusted?data.ledger:null;
    const grid=node('div','md-stats');grid.append(stat('Brier',number(s?.brier_score)?s.brier_score.toFixed(3):null,'Fuera de muestra'),
      stat('MAE','No aplica','Clasificador de ganador; goles se evalúan por separado'),stat('Evaluados',currentCount('predictions_evaluated'),'Pronósticos con resultado'));view.append(grid);
    view.append(node('p','md-warning','Validación pendiente: las métricas no certifican por sí solas la fiabilidad.'));
    view.append(table(['Registro','Partidos'],[['Encuentros registrados',currentCount('registered_games')],['Con resultado final',currentCount('with_final_result')],
      ['Pronósticos registrados',currentCount('shadow_predictions')],['Pronósticos congelados',currentCount('shadow_frozen')],['Evaluados fuera de muestra',currentCount('shadow_scored')]]));
    const brier=v=>number(v)?v.toFixed(3):null;
    view.append(node('h3','md-heading','Comparación con referencias'),table(['Estimación','Brier fuera de muestra'],[
      ['Modelo base',brier(e?.brier_model)],['Referencia 50/50',brier(e?.brier_equal)],['Referencia de solo localía',brier(e?.brier_home_only)]]));
    const calibration=section('Calibración');
    if(s?.calibration?.length){
      const valid=s.calibration.filter(r=>number(r.lower)&&number(r.upper)&&count(r.sample));
      const buckets=table(['Intervalo','Muestra','Predicho','Observado'],valid.map(r=>[
        percent(r.lower)+'–'+percent(r.upper),r.sample,percent(r.mean_predicted),percent(r.observed_home_win_rate)]));
      buckets.classList.add('md-calibration');calibration.append(buckets);
      calibration.append(note('Las celdas con muestra insuficiente permanecen ausentes. Diagnóstico pendiente de revisión.'));
    }else calibration.append(note('Pendiente de muestra fuera de muestra suficiente.'));
    view.append(calibration);
    view.append(goalTracking(true));
    view.append(totalsTracking(true));
    view.append(corePanel(true));
    for(const channel of suiteChannels)view.append(suitePanel(true,channel));
    if(trustedSuite()){const closure=section('Condiciones para cerrar');closure.append(table(['Área','Estado'],Object.entries(suiteData.closure).map(([k,v])=>[({implementation:'Programación',data:'Datos',validation:'Validación',activation:'Activación'}[k]||k),v])));for(const text of suiteData.limits)closure.append(note(text));view.append(closure);}
    const details=node('details','md-method');details.append(node('summary','','Método, muestra y límites'));
    const body=node('div','md-method-body');body.append(table(['Elemento','Detalle'],[
      ['Versión',s?.model_version||null],['Último entrenamiento',count(ledger?.latest_training_games)?ledger.latest_training_games+' partidos':null],
      ['Variables','Matchup xG 5v5 de temporada y diferencia de descanso'],['Método','Regresión logística regularizada'],['Resultado','Victoria final con prórroga y shootout'],
      ['Confianza e intervalos','Todavía no estimados']]));
    body.append(note('Los pronósticos se guardan antes del inicio y los resultados se añaden después. Las simulaciones retrospectivas y el ajuste de entrenamiento no se cuentan como evaluación prospectiva.'));
    body.append(note('Los umbrales operativos son 50 partidos evaluados y diez jornadas para mostrar agregados. Alcanzarlos no activa automáticamente un modelo validado.'));
    details.append(body);view.append(details);
  }
  function render(){
    view.replaceChildren();view.setAttribute('aria-labelledby','model-tab-'+selected);
    root.querySelectorAll('[role="tab"]').forEach(button=>{const on=button.dataset.modelTab===selected;button.setAttribute('aria-selected',String(on));button.tabIndex=on?0:-1;});
    badge.textContent=publicScore()?(coreGame()?.published_forecast?'Modelo base revisado':'Modelo ampliado revisado'):data.trusted?(data.status.phase==='shadow_evaluation'?'Seguimiento experimental':'Preparando seguimiento'):'Datos pendientes';
    notice.hidden=!data.warning;notice.textContent=data.warning||'';
    ({summary:renderSummary,goals:renderGoals,markets:renderMarkets,players:renderPlayers,scenarios:renderScenarios,quality:renderQuality})[selected]();
    if((!data.trusted||!goalData.trusted||!totalsData.trusted||riskWarning||!trustedSuite()||!trustedCore())&&!loading){const retry=node('button','md-retry','Volver a leer datos');retry.type='button';retry.addEventListener('click',load);view.append(retry);}
    const stamp=selected==='goals'?(goalData.trusted?goalData.status.updated_at:null):selected==='markets'?(trustedCore()?coreData.updated_at:totalsData.trusted?totalsData.status.updated_at:null):['players','scenarios'].includes(selected)?(trustedSuite()?suiteData.updated_at:!riskWarning?riskData.updated_at:null):(data.trusted?data.status.updated_at:null);
    updated.textContent='Actualizado: '+(stamp?date(stamp)+' · Caracas':'pendiente.');
  }
  for(const [id,title] of tabs){
    const button=node('button','md-tab',title);button.type='button';button.dataset.modelTab=id;button.id='model-tab-'+id;
    button.setAttribute('role','tab');button.setAttribute('aria-controls',view.id);button.addEventListener('click',()=>{selected=id;render();});nav.append(button);
    button.addEventListener('keydown',event=>{let next=tabs.findIndex(t=>t[0]===selected);if(event.key==='ArrowRight')next=(next+1)%tabs.length;else if(event.key==='ArrowLeft')next=(next+tabs.length-1)%tabs.length;else if(event.key==='Home')next=0;else if(event.key==='End')next=tabs.length-1;else return;event.preventDefault();selected=tabs[next][0];render();root.querySelector('#model-tab-'+selected).focus();});
  }
  async function load(){
    loading=true;root.setAttribute('aria-busy','true');
    const read=async name=>{
      const controller=new AbortController();
      const timer=setTimeout(()=>controller.abort(),12000);
      try{
        const response=await fetch('data/nhl/'+name+'.json',{cache:'no-store',signal:controller.signal});
        if(!response.ok)throw new Error('HTTP '+response.status);
        return await response.json();
      }catch(error){
        console.warn('Archivo del modelo no disponible: '+name,error);
        return null;
      }finally{clearTimeout(timer);}
    };
    // Re-render each independent result without waiting for unrelated ledgers.
    // Pair an artifact with its corresponding status before invoking its inspector.
    const group=async (names,apply)=>{
      const values=await Promise.all(names.map(read));
      apply(...values);
      render();
    };
    try{
      await Promise.allSettled([
        group(['model_core_score_status'],value=>{coreData=value;coreIssue=inspectCoreScore(value,schedule);}),
        group(['model_status','model_shadow'],(status,ledger)=>{data=inspectModelView(status,ledger,schedule);}),
        group(['model_suite_status'],value=>{suiteData=value;suiteWarning=inspectSuite(value,schedule);}),
        group(['model_goals_status','model_goals_shadow'],(status,ledger)=>{goalData=inspectGoalsView(status,ledger,schedule);}),
        group(['model_totals_status','model_totals_shadow'],(status,ledger)=>{totalsData=inspectTotalsView(status,ledger,schedule);}),
        group(['model_risk'],value=>{
          riskData=value;
          const issue=inspectModelRisk(value,schedule);riskWarning=issue===riskPending?null:issue;
        })
      ]);
    }finally{
      loading=false;root.setAttribute('aria-busy','false');render();
    }
  }
  render();await load();
}
