import {loadModel} from "./model.js?v=nba-b7-v1";
import {loadPlayers} from "./players.js?v=nba-b5-seguimiento-v1";
import {loadMatchup} from "./matchup.js?v=nba-b4-estilos-v1";
import {loadOnOff} from "./onoff.js?v=nba-b3-onoff-v1";
import {loadRotation} from "./rotation.js?v=nba-b3-rot-v2";
import {loadLineups} from "./lineups.js?v=nba-b3-v1";
import {loadPerformance} from "./performance.js?v=nba-b2-v2";
import {el,val,yes,when,loadData,gameHeader,saveButton,table,panel} from "./shared.js?v=nba-b1-v1";
const root=document.getElementById("nba-view"),tabs=document.getElementById("nba-tabs");
let active="summary",selected="away",period="five",game,context;
const compare=rows=>table(["Contexto",game.awayTeam.name,game.homeTeam.name],rows);
function switcher(options,current,attribute) {
  const box=el("div","nba-switch");
  for(const [key,label] of options){const b=el("button","",label);b.type="button";b.dataset[attribute]=key;b.setAttribute("aria-pressed",String(key===current));box.append(b);}return box;
}
function metric(label,value){const box=el("div","nba-metric");box.append(el("p","small muted",label),el("strong","",val(value)));return box;}
function record(v){return v && v.n ? `${v.wins}–${v.losses} (${v.n} PJ)` : "— (0 PJ)";}
function route(c){return c.travel.from && c.travel.to ? c.travel.from===c.travel.to ? `Sigue en ${c.travel.to}` : `${c.travel.from} → ${c.travel.to}` : "—";}
function shift(c){const h=c.travel.timezone_change_hours;return h===null ? "—" : h===0 ? "Sin cambio" : `${h>0?"+":""}${h} h`;}
function go(label,tab){const b=el("button","",label);b.type="button";b.dataset.tab=tab;return b;}
function summary(){
  const a=context.away,h=context.home;
  root.append(panel("Cómo llegan hoy",compare([
    ["Días completos de descanso",a.workload.rest_days,h.workload.rest_days],
    ["Back-to-back",yes(a.workload.back_to_back),yes(h.workload.back_to_back)],
    ["Partidos previos · 7 días",a.workload.previous_7,h.workload.previous_7],
    ["Partidos previos · 14 días",a.workload.previous_14,h.workload.previous_14],
    ["3 partidos en 4 días",yes(a.workload.three_in_four),yes(h.workload.three_in_four)],
    ["4 partidos en 6 días",yes(a.workload.four_in_six),yes(h.workload.four_in_six)],
    ["Ruta desde el partido anterior",route(a),route(h)],["Cambio de huso",shift(a),shift(h)]
  ])));
  const cols=el("div","nba-cols");
  for(const side of ["away","home"]){const c=context[side],w=c.workload,team=game[side+"Team"];
    const reading=w.rest_days===null ? "No se pudo verificar el descanso previo." : w.back_to_back ? "Juega por segundo día consecutivo." : `${w.rest_days} día(s) completo(s) sin partido.`;
    cols.append(panel(team.name,el("p","",reading),el("p","nba-note",route(c)),go("Ver calendario","calendar")));
  }
  root.append(cols,el("p","nba-note","Carga de 7/14 días: partidos anteriores, excluye el encuentro analizado. Los indicadores 3 en 4 y 4 en 6 lo incluyen. Se usa el día civil de la sede actual; los viajes son estimados entre sedes, no vuelos reales."));
  if([a,h].some(c=>c.workload.unresolved_prior_games))root.append(el("p","nba-warn","Hay partidos previos sin resultado verificado; descanso y carga aparecen como —."));
  if([a,h].some(c=>c.workload.zone_estimated))root.append(el("p","nba-warn","Zona de la sede no identificada: se usa Caracas para contar días. Cambio de huso: —."));
  root.append(el("p","nba-context-line","El descanso y el viaje son contexto. No se aplica una penalización fija ni se cuenta cada indicador de carga como una ventaja independiente."),go("Revisar disponibilidad","availability"));
}
function calendar(){
  const c=context[selected],w=c.workload;
  root.append(el("h2","","Descanso, carga y recorrido"),switcher([["away",game.awayTeam.name],["home",game.homeTeam.name]],selected,"team"));
  const metrics=el("div","nba-metrics");metrics.append(metric("Días completos de descanso",w.rest_days),metric("Partidos previos · 7 días",w.previous_7),metric("Partidos previos · 14 días",w.previous_14));root.append(metrics);
  root.append(panel("Carga incluyendo este partido",table(["Indicador","Lectura"],[["Partidos en 4 días",w.games_in_4_including_today],["3 en 4",yes(w.three_in_four)],["Partidos en 6 días",w.games_in_6_including_today],["4 en 6",yes(w.four_in_six)]])));
  const itinerary=panel("Recorrido reciente y próximo partido");
  for(const item of c.itinerary){const row=el("div","nba-event"),isTarget=item.id===game.id;
    row.append(el("span","small muted",when(item.startTimeUTC,{day:"2-digit",month:"short"})),el("p","",`${item.condition}${item.neutral ? " administrativo · Sede neutral" : ""} vs ${item.opponent} · ${item.venue.city || "Sede por verificar"}`),el("span","small muted",isTarget?"Este partido":item.status==="final"?item.result:"Próximo"));itinerary.append(row);
  }
  root.append(itinerary,panel("Viaje previo estimado",el("p","",route(c)),el("p","muted",`Cambio de huso: ${shift(c)}`),el("p","nba-note",`Zona de calendario: ${w.calendar_zone}. Los offsets se comparan en la fecha del encuentro, incluido horario de verano.`)));
  root.append(el("p","nba-note",c.next ? `Próximo: ${c.next.condition} vs ${c.next.opponent} · ${when(c.next.startTimeUTC)} (Caracas).` : "Próximo encuentro: — · No aparece otro partido en el calendario descargado."));
}
function form(){
  root.append(el("h2","","Resultados y nivel de los rivales"),switcher([["season","Temporada"],["ten","Últimos 10"],["five","Últimos 5"]],period,"period"));
  const a=context.away.windows[period],h=context.home.windows[period];
  root.append(panel("Forma anterior al encuentro",compare([
    ["Muestra · PJ",a.n,h.n],["Victorias – derrotas",record(a),record(h)],
    ["Porcentaje de victorias",a.win_pct===null?"—":`${(a.win_pct*100).toFixed(1)}%`,h.win_pct===null?"—":`${(h.win_pct*100).toFixed(1)}%`],
    ["Como local · V-D",record(a.home),record(h.home)],["Como visitante · V-D",record(a.away),record(h.away)],
    ["Rivales con récord positivo",`${a.opponents_positive} de ${a.opponents_known}`,`${h.opponents_positive} de ${h.opponents_known}`]
  ]),el("p","nba-note","Cada rival se evalúa con su récord anterior a aquel encuentro. Se usa la misma competición del partido analizado. Las ventanas muestran la muestra disponible, aunque sea menor a 5 o 10.")));
  const last=panel("Últimos 5 resultados previos");
  for(const side of ["away","home"]){last.append(el("h3","",game[side+"Team"].name));const row=el("p");
    for(const g of context[side].last_five){const r=el("span",`nba-result ${g.result==="D"?"loss":""}`,g.result);r.title=`${when(g.startTimeUTC)} · ${g.condition} vs ${g.opponent} · ${g.score_for}–${g.score_against}`;row.append(r);}
    if(!context[side].last_five.length)row.append(el("span","muted","— · Sin partidos previos"));last.append(row);
  }
  root.append(last,el("p","nba-note","Más antiguo a la izquierda → más reciente a la derecha. V: victoria · D: derrota."));
  const standings=panel("Clasificación actual de temporada");
  for(const side of ["away","home"]){const s=context[side].standing_current;standings.append(el("p","",`${game[side+"Team"].name} · ${s?`${s.conference} · Posición ESPN: ${val(s.position)} · ${val(s.wins)}–${val(s.losses)} · Juegos de diferencia: ${val(s.games_behind)}`:"— · Fuente no verificada"}`));}
  standings.append(el("p","nba-note","La clasificación es la actual al descargar y no cambia con la ventana. Puede incorporar resultados del día; no representa una clasificación histórica prepartido."));root.append(standings);
}
function availability(){
  root.append(el("h2","","Disponibilidad · Reporte oficial NBA"),
    el("p","nba-note","Se muestra el último reporte encontrado antes del inicio. No confirma el quinteto ni los minutos; el reporte puede seguir cambiando hasta el partido."));
  const cols=el("div","nba-cols");
  const labels={Out:"Baja",Available:"Disponible","Day-To-Day":"Día a día",Questionable:"Cuestionable",Doubtful:"Dudoso",Probable:"Probable"};
  for(const side of ["away","home"]){
    const c=context[side],p=panel(game[side+"Team"].name),official=c.official_availability;
    if(official){
      p.append(el("p","nba-note",`Publicado: ${when(official.published_at)} · Caracas`));
      if(typeof official.url==="string" && /^https:\/\/ak-static\.cms\.nba\.com\/referee\/injury\/Injury-Report_[0-9_AMP-]+\.pdf$/.test(official.url)){
        const link=el("a","nba-source-link","Abrir reporte oficial (PDF)");link.href=official.url;link.target="_blank";link.rel="noopener noreferrer";p.append(link);
      }
    }
    if(official?.state==="clear")p.append(el("p","muted","El reporte no lista jugadores para este equipo."));
    else if(official?.state==="reported"){
      for(const entry of official.players){
        const box=el("div","nba-entry");box.append(el("h3","",entry.player),el("p",entry.status==="Available"?"muted":"nba-warn",labels[entry.status]||"Estado por verificar"));p.append(box);
      }
    }else{
      p.append(el("p","nba-warn",official?.state==="not_submitted"?"El equipo aún no había enviado su reporte.":"— · No hay reporte oficial verificable para este equipo."));
      if(Array.isArray(c.availability)&&c.availability.length){
        const espn=el("details"),title=el("summary","","Avisos actuales de ESPN · Provisionales");
        espn.append(title,el("p","nba-note","Estos avisos no sustituyen el reporte oficial ni reconstruyen la previa."));
        for(const entry of c.availability)espn.append(el("p","",`${entry.player||"Jugador sin identificar"} · ${labels[entry.status]||entry.status||"Estado por verificar"}`));
        p.append(espn);
      }
    }
    cols.append(p);
  }
  root.append(cols,el("p","nba-note","Los quintetos, sustitutos y minutos previstos se mostrarán en Alineaciones, bajas y rotaciones."));
}
function headToHead(updatedAt){
  const box=document.getElementById("nba-head-to-head");if(!box)return;
  box.hidden=false;
  const heading=el("h2","","Enfrentamiento directo de la temporada");
  const meetings=context.head_to_head;
  if(!Array.isArray(meetings)){
    box.replaceChildren(heading,el("p","nba-warn","Sin datos guardados del enfrentamiento directo para esta jornada. No se afirma que no se hayan enfrentado: falta la próxima actualización del contexto NBA."));
    return;
  }
  const ids=[game.awayTeam.id,game.homeTeam.id];
  const valid=meetings.every(m=>m&&m.id!==game.id&&m.season_type===game.season_type&&
    Number.isFinite(Date.parse(m.startTimeUTC))&&Date.parse(m.startTimeUTC)<Date.parse(game.startTimeUTC)&&
    [m.away?.id,m.home?.id].sort().join()=== [...ids].sort().join()&&
    Number.isInteger(m.away?.score)&&Number.isInteger(m.home?.score)&&m.away.score!==m.home.score&&
    m.winner_id===(m.away.score>m.home.score?m.away.id:m.home.id));
  if(!valid){
    box.replaceChildren(heading,el("p","nba-warn","El historial directo guardado no se pudo verificar para este partido; no se muestran marcadores sin comprobar."));
    return;
  }
  if(!meetings.length){
    box.replaceChildren(heading,el("p","","Todavía no se han enfrentado esta temporada en esta competición, según el calendario guardado antes de este partido."));
    return;
  }
  const wins=ids.map(id=>meetings.filter(m=>m.winner_id===id).length);
  const rows=meetings.map(m=>{
    const winner=m.winner_id===m.away.id?m.away.name:m.home.name;
    const venue=[m.venue?.name,m.venue?.city].filter(Boolean).join(" · ")||"Sede por verificar";
    return [when(m.startTimeUTC,{day:"2-digit",month:"short",year:"numeric"}),
      venue+(m.neutral?" · Sede neutral":""),
      `${m.away.name} ${m.away.score}–${m.home.score} ${m.home.name}`,winner];
  });
  const scroll=el("div","nba-h2h-scroll");
  scroll.append(table(["Fecha (Caracas)","Sede","Marcador","Ganador"],rows));
  box.replaceChildren(heading,
    el("p","",`Serie de la temporada: ${game.awayTeam.name} ${wins[0]}–${wins[1]} ${game.homeTeam.name} · ${meetings.length} partido(s) previo(s)`),
    scroll,
    el("p","nba-note",`Solo partidos finalizados de la misma competición antes de este encuentro, según el calendario ESPN guardado en el contexto (actualizado: ${when(updatedAt)} · Caracas). Es historial, no una proyección.`));
}
function render(){
  tabs.querySelectorAll("[data-tab]").forEach(b=>b.setAttribute("aria-selected",String(b.dataset.tab===active)));
  root.setAttribute("aria-labelledby","nba-tab-"+active);root.replaceChildren();
  ({summary,calendar,form,availability}[active])();
}
try {
  const data=await loadData();const id=new URLSearchParams(location.search).get("id");
  game=data.games.find(g=>g.id===id);context=data.contexts[id];
  if(!game||!context)throw Error("El encuentro no está en la jornada disponible. Vuelve a la jornada NBA para seleccionar uno.");
  const header=gameHeader(game);header.append(saveButton(game));document.getElementById("nba-match").replaceChildren(header);tabs.hidden=false;
  document.title=`${game.awayTeam.name} vs ${game.homeTeam.name} | NBA`;
  const click=event=>{const b=event.target.closest("button");if(!b)return;if(b.dataset.tab)active=b.dataset.tab;if(b.dataset.team)selected=b.dataset.team;if(b.dataset.period)period=b.dataset.period;render();};
  tabs.addEventListener("click",click);root.addEventListener("click",click);render();
  void loadPerformance(document.getElementById("nba-performance"),game,data.date);
  void loadLineups(document.getElementById("nba-lineups"),game,data.date);
  void loadRotation(document.getElementById("nba-rotation"),game,data.date);
  void loadOnOff(document.getElementById("nba-onoff"),game,data.date);
  void loadMatchup(document.getElementById("nba-matchup"),game,data.date);
  void loadPlayers(document.getElementById("nba-players"),game,data.date);
  void loadModel(document.getElementById("nba-model"),game,data.date);
  try{headToHead(data.updated_at);}catch{
    const box=document.getElementById("nba-head-to-head");
    if(box){box.hidden=false;box.replaceChildren(el("h2","","Enfrentamiento directo de la temporada"),
      el("p","nba-warn","El historial directo no se pudo mostrar para este partido; el resto de la ficha sigue disponible."));}
  }
}catch(error){document.getElementById("nba-match").replaceChildren(panel("Encuentro no disponible",el("p","",error.message)));}
