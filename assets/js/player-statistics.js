import { inspectPlayerPair } from './players-health.js?v=4a364ea5c2f9';

const windows={season:'Temporada',last10:'Últimas 10 apariciones',last5:'Últimas 5 apariciones'};
const situations={general:'General', '5v5':'5v5','5v4':'5v4','4v5':'4v5'};
const markets={shots:'Tiros a puerta',points:'Puntos',goals:'Goles',assists:'Asistencias'};
const n=(tag,cls='',text)=>{const el=document.createElement(tag);el.className=cls;if(text!==undefined)el.textContent=String(text);return el;};
const valid=v=>typeof v==='number' && Number.isFinite(v);
const fmt=(v,d=2)=>valid(v)?new Intl.NumberFormat('es-VE',{maximumFractionDigits:d}).format(v):'—';
const pct=v=>valid(v)?`${fmt(v,1)} %`:'—';
const mins=v=>valid(v)?`${Math.floor(Math.round(v)/60)}:${String(Math.round(v)%60).padStart(2,'0')}`:'—';
const note=text=>n('p','lp-note',text);
function table(headers,rows) {
  const wrap=n('div','ps-table-wrap'), t=n('table','ps-table'), head=n('thead'), tr=n('tr');
  for(const h of headers)tr.append(n('th','',h));head.append(tr);t.append(head);
  const body=n('tbody');for(const row of rows){const r=n('tr');for(const v of row)r.append(n('td','',v));body.append(r);}t.append(body);wrap.append(t);return wrap;
}
function selector(title,values,value,onChange,key) {
  const label=n('label','ps-control',title), select=n('select');select.dataset.control=key;
  for(const [id,text] of Object.entries(values)){const option=n('option','',text);option.value=id;select.append(option);}select.value=value;
  select.addEventListener('change',()=>onChange(select.value));label.append(select);return label;
}
function detail(title) {const box=n('details','lp-details');box.append(n('summary','',title));return box;}
function sample(p,situation){return `${situations[situation]} · ${p.sample_appearances} apariciones del jugador · ${p.games_with_situation_time} con minutos · ${fmt(p.sample_minutes,1)} min acumulados`;}
function warning(p) {
  if(!p?.sample_appearances)return note('Sin apariciones previas en esta temporada y fase. No hay una muestra que permita calcular tasas o frecuencias.');
  if(p.status==='zero_minutes')return note('Cero minutos reales en esta situación. Los contadores son cero; las tasas /60 quedan sin denominador.');
  if(p.coverage_verified)return null;
  const box=n('div','lp-warning');box.append(n('p','','Cobertura parcial. Se conserva la estadística oficial disponible; las métricas incompletas aparecen con —.'));
  const reasons={source_difference_shots:'Diferencia de SOG entre NHL y MoneyPuck',source_difference_seconds:'Diferencia de minutos entre fuentes',missing_moneypuck_row:'Falta la fila de MoneyPuck',missing_or_mismatched_situation:'Falta detalle comparable de la situación',official_fields_quarantined:'Contadores oficiales incompatibles, campos afectados sin calcular'};
  for(const issue of p.issues || [])box.append(n('p','lp-sub',`Partido ${issue.game_id}: ${reasons[issue.reason] || 'Diferencia entre fuentes: '+issue.reason}.`));return box;
}

export async function loadPlayerStatistics(schedule,game) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 16000);
  try {
    const response=await fetch('data/nhl/players.json',{cache:'no-store',signal:controller.signal});
    if(!response.ok)throw new Error('Rendimiento individual todavía no disponible.');
    const data=await response.json(),pair=data.games?.[String(game.id)];
    if(data.mode!=='production' || data.calculation_version!==2 || data.official_coverage_policy!=='per_player_team_reference_v1' || data.date!==schedule.date)throw new Error('Rendimiento individual de otra jornada o formato sin validar.');
    const problem=inspectPlayerPair(pair,game);if(problem)throw new Error(problem);
    for(const side of ['away','home'])if(pair[side]?.team_id!==game[`${side}Team`].id)throw new Error('Los equipos no corresponden a la captura individual.');
    return {data,pair};
  } catch(error){return {error:controller.signal.aborted?'El rendimiento individual no respondió a tiempo.':error.message};}
  finally {clearTimeout(timer);}
}

export function injuryImpact(player) {
  const box=n('div','ps-impact');
  if(!player){box.append(n('p','lp-sub','Impacto por minutos sin muestra individual identificada.'));return box;}
  const p=player.periods?.last5, g=p?.situations?.general;
  if(!g?.sample_appearances){box.append(n('p','lp-sub','Sin apariciones previas para estimar el peso de esta ausencia.'));return box;}
  box.append(n('p','lp-sub',`Uso previo · últimas ${g.sample_appearances} apariciones · General: ${mins(g.metrics.toi_seconds_per_appearance)} / aparición; 5v5: ${mins(p.situations['5v5'].metrics.toi_seconds_per_appearance)}; PP: ${mins(p.official_usage.pp_seconds_per_appearance)}; PK: ${mins(p.official_usage.pk_seconds_per_appearance)}.`),
    n('p','lp-sub',`Producción General: ${fmt(g.totals.points,0)} puntos. PP/PK abarcan todas las superioridades/inferioridades NHL. Estos minutos no se asignan automáticamente a un sustituto.`));return box;
}

export function renderPlayerStatistics({region,loaded,side,tab,selected,state,onSelect,rerender,lineupTeam}) {
  if(loaded.error){region.append(n('p','lp-warning',loaded.error));return;}
  const pair=loaded.pair, team=pair[side], players=team.players || {}, ids=Object.keys(players).sort((a,b)=>players[a].name.localeCompare(players[b].name,'es'));
  const pid=selected?.player_id && players[selected.player_id] ? selected.player_id : ids[0], player=players[pid];
  if(!player){region.append(note('Sin jugadores con identidad individual resuelta.'));return;}
  const controls=n('div','ps-controls');controls.append(selector('Jugador',Object.fromEntries(ids.map(id=>[id,`${players[id].name} · ${players[id].position || '—'}`])),pid,onSelect,'player'));
  controls.append(selector('Ventana',windows,state.window,v=>{state.window=v;rerender();},'window'));
  const fixed=tab==='shots' || tab==='props' || tab==='form';
  const situation=fixed?'general':tab==='matchup'?'5v5':state.situation;
  if(!fixed && tab!=='matchup')controls.append(selector('Situación',situations,situation,v=>{state.situation=v;rerender();},'situation'));
  region.append(controls,n('h3','ps-player',player.name));
  const period=player.periods[state.window], p=period.situations[situation];
  region.append(n('p','ps-sample',`${windows[state.window]} · ${sample(p,situation)}`));
  const warn=warning(p);if(warn)region.append(warn);
  const published=[...(lineupTeam.groups || []),...(lineupTeam.special_units || [])].filter(g=>g.players?.some(x=>x.player_id===pid));
  region.append(n('p','lp-sub',published.length?`Roles publicados en la captura de alineaciones: ${published.map(g=>`${g.group.toUpperCase()} (${g.status==='confirmed'?'confirmado':g.status==='projected'?'proyectado':'por verificar'})`).join(' · ')}`:'Sin rol publicado contrastable para este jugador.'));
  if(pair.frozen || Date.now()>=Date.parse(pair.start_time_utc))region.append(note('Rendimiento congelado con la captura previa al inicio.'));
  if(pair.refresh_error)region.append(n('p','lp-warning',pair.refresh_error));

  if(tab==='stats') {
    const cards=n('div','ps-kpis');
    for(const [label,value] of [['SOG / aparición',fmt(p.metrics.shots_per_appearance)],['ixG / 60',fmt(p.metrics.ixg_per60)],['TOI / aparición',mins(p.metrics.toi_seconds_per_appearance)]]){const card=n('div','ps-kpi');card.append(n('span','lp-sub',label),n('strong','',value));cards.append(card);}region.append(cards);
    region.append(table(['Métrica','Acumulado','Por aparición','Cobertura'],[
      ...[['goals','Goles'],['assists','Asistencias'],['points','Puntos'],['shots','Tiros a puerta'],['attempts','Intentos']].map(([k,label])=>[label,fmt(p.totals[k],0),fmt(p.metrics[k+'_per_appearance']),`${p.available_games_by_field[k]}/${p.sample_appearances}`]),
      ['ixG',fmt(p.totals.ixg,3),'—',`${p.available_games_by_field.ixg}/${p.sample_appearances}`],
      ['Tiempo de hielo',`${fmt(p.sample_minutes,1)} min`,mins(p.metrics.toi_seconds_per_appearance),`${p.available_games_by_field.seconds}/${p.sample_appearances}`],
    ]));
    region.append(note('General: contadores y minutos NHL; intentos e ixG de MoneyPuck solo cuando coinciden los contadores de cada partido. En 5v5, 5v4 y 4v5 todo el detalle procede de MoneyPuck. Intentos incluye tiros a puerta, fallados y bloqueados. ixG suma la probabilidad de gol de los tiros propios; xA no está disponible con definición verificada.'));
    region.append(n('h4','','Roles especiales y uso real'),table(['Uso NHL','Min / aparición','Goles','Puntos'],[
      ['PP · todas las superioridades',mins(period.official_usage.pp_seconds_per_appearance),fmt(period.official_special_production.pp_goals,0),fmt(period.official_special_production.pp_points,0)],
      ['PK · todas las inferioridades',mins(period.official_usage.pk_seconds_per_appearance),fmt(period.official_special_production.pk_goals,0),fmt(period.official_special_production.pk_points,0)],
    ]),n('p','lp-sub',`Cobertura de minutos PP: ${period.official_usage_available_games.pp}/${period.sample_appearances}; PK: ${period.official_usage_available_games.pk}/${period.sample_appearances}. Los minutos son uso observado; no prueban por sí solos pertenencia a PP1/PP2 o PK1/PK2. 5v4 y 4v5 son situaciones exactas y no equivalen a todo PP/PK.`));
    region.append(n('h4','','Equipo con el jugador en hielo / en el banco'),table(['Con él en hielo · xGF%','En el banco · xGF%'],[[pct(p.metrics.on_xgf_pct),pct(p.metrics.off_xgf_pct)]]),note(player.on_off_definition+' Se agregan xGF y xGA antes de calcular porcentajes. Los contextos y rivales pueden cambiar; no se atribuye causalidad.'));
  } else if(tab==='shots') {
    region.append(note('Registro partido a partido · General · hasta las últimas 10 apariciones. La temporada completa se resume en Estadísticas y Props.'));
    const rows=player.recent_games.slice(state.window==='last5'?-5:-10).reverse();
    const chart=n('div','ps-bars');chart.setAttribute('aria-label','Tiros a puerta por aparición');const maximum=Math.max(1,...rows.map(r=>r.shots || 0));
    for(const row of rows){const item=n('div','ps-bar-row');item.append(n('span','',`${row.date.slice(5)} ${row.opponent}`));const track=n('div','ps-bar-track'),bar=n('div','ps-bar');bar.style.width=`${valid(row.shots)?row.shots/maximum*100:0}%`;track.append(bar);item.append(track,n('strong','',fmt(row.shots,0)));chart.append(item);}region.append(chart);
    region.append(table(['Fecha','Equipo / rival','SOG','G','A','P','TOI'],rows.map(r=>[r.date,`${r.team} / ${r.opponent}`,fmt(r.shots,0),fmt(r.goals,0),fmt(r.assists,0),fmt(r.points,0),mins(r.seconds)])));
  } else if(tab==='form') {
    region.append(table(['Ventana','Apariciones / min','SOG / aparición','P / aparición','TOI / aparición','ixG / 60'],Object.entries(windows).map(([key,label])=>{const v=player.periods[key].situations.general;return [label,`${v.sample_appearances} / ${fmt(v.sample_minutes,1)}`,fmt(v.metrics.shots_per_appearance),fmt(v.metrics.points_per_appearance),mins(v.metrics.toi_seconds_per_appearance),fmt(v.metrics.ixg_per60)];})));
    region.append(note('Ventanas General comparables por apariciones del jugador, incluidas las de otro equipo si fue traspasado. Temporada, últimas 10 y últimas 5 se solapan. Un cambio en cinco apariciones puede depender de rivales, minutos y compañeros; no se interpreta como una tendencia segura.'));
    region.append(note('Cambios históricos de línea y previsión de minutos: sin una serie de publicaciones contrastadas todavía. Se muestra el rol actual publicado y la evolución del uso real, sin atribuirle ascensos o descensos no documentados.'));
  } else if(tab==='props') {
    controls.append(selector('Registro',markets,state.market,v=>{state.market=v;rerender();},'market'));
    region.append(note('General · frecuencia histórica descriptiva. Superar 2,5 tiros significa registrar al menos 3. No es una probabilidad modelada ni una recomendación.'));
    region.append(table(['Umbral','Superó / muestra','Frecuencia histórica','Datos disponibles'],period.frequencies[state.market].map(f=>[
      `Más de ${fmt(f.line,1)} ${markets[state.market].toLowerCase()}`,
      f.coverage_verified?`${f.over_count} / ${f.sample}`:'—',
      f.coverage_verified?`${fmt(f.historical_frequency*100,1)} %`:'—',`${f.available_sample} / ${f.sample}`
    ])));
    region.append(note('La muestra incluye todas las apariciones elegidas, aunque no haya anotación. Una aparición ausente o incompatible no se convierte en cero. Los umbrales son referencias estadísticas fijas; no proceden de una casa de apuestas.'));
    rival(region,team,state.window);
  } else if(tab==='matchup') {
    region.append(table(['Jugador · 5v5','Valor'],[['SOG / 60',fmt(p.metrics.sog_per60)],['Intentos / 60',fmt(p.metrics.attempts_per60)],['ixG / 60',fmt(p.metrics.ixg_per60)],['Minutos / aparición',mins(p.metrics.toi_seconds_per_appearance)]]));
    rival(region,team,state.window);
    region.append(note('Las tasas del jugador y las colectivas del rival tienen exposiciones distintas. Se muestran como contexto; no se restan ni se convierten directamente en tiros o goles esperados del jugador.'));
    const units=team.historical_units?.[state.window], box=detail('Rendimiento conjunto · líneas y parejas realmente observadas · 5v5');
    if(units){box.append(n('p','lp-sub',`${units.team_sample_games} partidos del equipo · esta ventana usa partidos del equipo, no apariciones del jugador. Se muestran todas las unidades con registros, por minutos compartidos.`));
      box.append(table(['Unidad histórica','Partidos / min','GF / GA','xGF / xGA','xGF%'],units.units.map(u=>[u.name,`${u.sample_games} / ${fmt(u.sample_minutes,1)}`,`${fmt(u.totals.gf,0)} / ${fmt(u.totals.ga,0)}`,`${fmt(u.totals.xgf)} / ${fmt(u.totals.xga)}`,pct(u.xgf_pct)])));
      box.append(note(units.note));if(!units.units.length)box.append(note('Sin unidades observadas en esta ventana. La ausencia de filas no demuestra cero minutos.'));
    }else box.append(note('Sin cobertura de unidades históricas.'));
    box.append(note('Estas unidades pertenecen al equipo completo y pueden diferir de las líneas proyectadas actuales. El con/sin un compañero concreto sigue sin cálculo validado. Muestras pequeñas no permiten atribuir el resultado a sus integrantes.'));region.append(box);
  }
  if(player.official_scoring_notes?.length){const box=detail('Notas del registro oficial');for(const row of player.official_scoring_notes)box.append(n('p','lp-sub',`Partido ${row.game_id}: hay un gol oficial sin SOG asociado. Se conservan ambos contadores oficiales.`));region.append(box);}
  const sources=detail('Definiciones y fuentes individuales');sources.append(note('NHL Stats REST: apariciones, G/A/P/SOG, minutos y uso PP/PK. MoneyPuck: intentos, ixG, situaciones exactas, on/off y unidades históricas. Consulta NHL por jugador contrastada con referencia por equipo; fecha de corte exclusiva anterior al partido.'));
  sources.append(n('p','lp-sub',`Captura individual: ${new Intl.DateTimeFormat('es-VE',{timeZone:'America/Caracas',dateStyle:'short',timeStyle:'short'}).format(new Date(pair.observed_at))} · Caracas. Corte: partidos anteriores a ${pair.cutoff_date} (fecha de Nueva York).`));
  for(const source of Object.values(pair.source_audit || loaded.data.sources || {}))for(const [key,title] of [['moneypuck_skaters','Jugadores MoneyPuck'],['moneypuck_lines','Líneas MoneyPuck']])sources.append(n('p','lp-sub',`${title} · última modificación publicada: ${source[key]?.last_modified || 'no informada'}.`));region.append(sources);
}

function rival(region,team,window) {
  const context=team.rival_context, p=context?.periods?.[window];region.append(n('h4','','Contexto colectivo del rival · 5v5'));
  if(context?.status!=='available' || !p?.coverage_verified){region.append(note('Contexto del rival sin cobertura comparable verificada.'));return;}
  region.append(n('p','lp-sub',`${p.sample_games} partidos del rival · ${fmt(p.sample_minutes,1)} minutos · ${windows[window]} del equipo.`));
  region.append(table(['SOG recibidos / 60','xGA / 60','Ocasiones de alto peligro recibidas / 60'],[[fmt(p.metrics.sog_against_per60),fmt(p.metrics.xga_per60),fmt(p.metrics.hd_against_per60)]]));
}
