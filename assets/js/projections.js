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
  let selected='summary',data={trusted:false},goalData={trusted:false},totalsData={trusted:false},riskData=null,riskWarning='Contexto de riesgo pendiente',loading=true;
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
  function probabilityCards(){
    const teams=node('div','md-teams');
    for(const [side,condition] of [['away','Visitante'],['home','Local']]){
      const team=game[side+'Team'],card=node('div','md-team');
      try{const url=new URL(team.logo);if(url.protocol==='https:'&&url.hostname==='assets.nhle.com'){
        const image=node('img');image.src=url.href;image.alt='';image.width=46;image.height=46;image.addEventListener('error',()=>image.remove(),{once:true});card.append(image);
      }}catch{}
      card.append(node('p','md-sub',condition),node('h3','',label(team.commonName)||team.abbrev),node('strong','md-prob','—'),node('p','md-sub','Probabilidad final'));
      teams.append(card);
    }
    return teams;
  }
  function renderSummary(){
    view.append(probabilityCards(),node('p','md-warning','Probabilidades visibles pendientes de validación.'));
    view.append(note('Las estimaciones experimentales se registran para comprobar su rendimiento antes de activarlas en la ficha.'));
    const capture=section('Estado del encuentro'),current=statusForGame();capture.append(node('p','md-capture-state',current.text));
    if(current.entry)capture.append(note('Generado: '+date(current.entry.prediction.generated_at)+' · Caracas'));
    view.append(capture);
    const grid=node('div','md-stats');grid.append(stat('Registrados',currentCount('shadow_predictions'),'Pronósticos del seguimiento'),
      stat('Congelados',currentCount('shadow_frozen'),'Conservados tras el inicio'),stat('Fuera de muestra',currentCount('shadow_scored'),'Con resultado y publicación verificable'));view.append(grid);
    const method=section('Alcance actual');method.append(note('El modelo base usa matchup xG 5v5 de temporada y diferencia de descanso. Porteros, PP/PK, bajas, alineaciones y props están pendientes de incorporación.'));view.append(method);
  }
  function renderGoals(){
    view.append(node('h3','','Proyección de goles'));
    const grid=node('div','md-stats');grid.append(stat(game.awayTeam.abbrev,'—','Goles esperados'),stat(game.homeTeam.abbrev,'—','Goles esperados'),stat('Total','—','Goles esperados'));view.append(grid);
    view.append(note('Las medias experimentales se registran antes del partido; su presentación en la ficha permanece pendiente de validación.'));
    view.append(goalTracking());
    view.append(note('Goles por equipo y total: marcador final oficial, incluyendo OT y el gol asignado al ganador del SO. No se vuelve a añadir ese gol ni se suman los lanzamientos de la tanda. Validación y probabilidades de totales pendientes.'));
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
  function renderMarkets(){
    view.append(node('h3','','Probabilidades por mercado'),table(['Resultado','Prob.','Estado'],[
      [game.homeTeam.abbrev+' gana · final','—','Validación pendiente'],[game.awayTeam.abbrev+' gana · final','—','Validación pendiente'],
      ['Puck line','—','Modelo pendiente'],
      ['Over 4.5 · final','—','Candidato experimental'],['Under 4.5 · final','—','Candidato experimental'],
      ['Over 5.5 · final','—','Candidato experimental'],['Under 5.5 · final','—','Candidato experimental'],
      ['Over 6.5 · final','—','Candidato experimental'],['Under 6.5 · final','—','Candidato experimental'],
      ['Total por equipo','—','Modelo pendiente']]));
    view.append(totalsTracking());
    view.append(note('El ganador final y los goles de equipos/total incluyen OT y SO según el marcador final oficial. Totales 4.5/5.5/6.5: candidato multinomial sin porcentajes activados. Su validación y el modelo de puck line siguen pendientes.'));
  }
  function renderPlayers(){
    view.append(node('h3','','Proyecciones de jugadores'),table(['Variable','Probabilidad modelada'],[
      ['Tiros a puerta','Modelo pendiente'],['Puntos','Modelo pendiente'],['Goles','Modelo pendiente'],['Asistencias','Modelo pendiente']]));
    view.append(note('Las frecuencias del análisis individual siguen siendo descriptivas. No se convierten en probabilidades de este modelo.'));
  }
  function renderScenarios(){
    view.append(node('h3','','Escenarios y sensibilidad'),table(['Cambio','Efecto en la probabilidad'],[
      ['Titular o suplente en portería','Sin cuantificar'],['Baja de un jugador de PP1','Sin cuantificar'],['Cambio de línea o minutos','Sin cuantificar']]));
    view.append(note('Los efectos de porteros, bajas y roles están pendientes de estimación específica.'));
    view.append(riskPanel());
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
    badge.textContent=data.trusted?(data.status.phase==='shadow_evaluation'?'Seguimiento experimental':'Preparando seguimiento'):'Datos pendientes';
    notice.hidden=!data.warning;notice.textContent=data.warning||'';
    ({summary:renderSummary,goals:renderGoals,markets:renderMarkets,players:renderPlayers,scenarios:renderScenarios,quality:renderQuality})[selected]();
    if((!data.trusted||!goalData.trusted||!totalsData.trusted||riskWarning)&&!loading){const retry=node('button','md-retry','Volver a leer datos');retry.type='button';retry.addEventListener('click',load);view.append(retry);}
    const stamp=selected==='goals'?(goalData.trusted?goalData.status.updated_at:null):selected==='markets'?(totalsData.trusted?totalsData.status.updated_at:null):selected==='scenarios'?(!riskWarning?riskData.updated_at:null):(data.trusted?data.status.updated_at:null);
    updated.textContent='Actualizado: '+(stamp?date(stamp)+' · Caracas':'pendiente.');
  }
  for(const [id,title] of tabs){
    const button=node('button','md-tab',title);button.type='button';button.dataset.modelTab=id;button.id='model-tab-'+id;
    button.setAttribute('role','tab');button.setAttribute('aria-controls',view.id);button.addEventListener('click',()=>{selected=id;render();});nav.append(button);
    button.addEventListener('keydown',event=>{let next=tabs.findIndex(t=>t[0]===selected);if(event.key==='ArrowRight')next=(next+1)%tabs.length;else if(event.key==='ArrowLeft')next=(next+tabs.length-1)%tabs.length;else if(event.key==='Home')next=0;else if(event.key==='End')next=tabs.length-1;else return;event.preventDefault();selected=tabs[next][0];render();root.querySelector('#model-tab-'+selected).focus();});
  }
  async function load(){
    loading=true;root.setAttribute('aria-busy','true');
    try{
      const read=async name=>{const response=await fetch('data/nhl/'+name+'.json',{cache:'no-store'});if(!response.ok)throw new Error('No disponible');return response.json();};
      const results=await Promise.allSettled([read('model_status'),read('model_shadow'),read('model_goals_status'),read('model_goals_shadow'),read('model_totals_status'),read('model_totals_shadow'),read('model_risk')]);
      totalsData=inspectTotalsView(results[4].status==='fulfilled'?results[4].value:null,results[5].status==='fulfilled'?results[5].value:null,schedule);
      riskData=results[6].status==='fulfilled'?results[6].value:null;
      const riskIssue=inspectModelRisk(riskData,schedule);riskWarning=riskIssue===riskPending?null:riskIssue;
      goalData=inspectGoalsView(results[2].status==='fulfilled'?results[2].value:null,results[3].status==='fulfilled'?results[3].value:null,schedule);
      data=inspectModelView(results[0].status==='fulfilled'?results[0].value:null,results[1].status==='fulfilled'?results[1].value:null,schedule);
    }catch{data={trusted:false,warning:'No se pudo leer el seguimiento. Se conservan los demás análisis del partido.'};}
    loading=false;root.setAttribute('aria-busy','false');render();
  }
  render();await load();
}
