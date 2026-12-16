import {el, when} from "./shared.js?v=e4de616cfbc5";

const sides = ["away","home"];
const ranges = [["five","Últimos 5"],["ten","Últimos 10"],["season","Temporada"]];
const format = new Intl.NumberFormat("es-VE",{minimumFractionDigits:1,maximumFractionDigits:1});
const dash = "—";
const minGames = 2, minPoss = 25;

function controls(label, options, current, name) {
  const row = el("div","nba-switch");
  row.setAttribute("role","group");
  row.setAttribute("aria-label",label);
  for (const [key,title] of options) {
    const b=el("button","",title);
    b.type="button";
    b.dataset[name]=key;
    b.setAttribute("aria-pressed",String(key===current));
    row.append(b);
  }
  return row;
}
function stats(bucket) {
  if (!bucket?.games) return {games:0, time:dash, for:dash, against:dash, OR:dash, DR:dash, net:dash, enough:false};
  const [time,pf,pa,o,d]=bucket.values;
  const enough=bucket.games>=minGames && Math.min(o,d)>=minPoss;
  const off=o ? 100*pf/o : null, def=d ? 100*pa/d : null;
  return {games:bucket.games,time:`${format.format(time/6000)} min`,for:`${pf} pts / ${o} pos.`,against:`${pa} pts / ${d} pos.`,
    OR:enough ? format.format(off) : dash,DR:enough ? format.format(def) : dash,
    net:enough ? (off-def>0?"+":"")+format.format(off-def) : dash,enough};
}
function card(label,row,kind) {
  const box=el("section",`nba-oo-card nba-oo-${kind}`);
  box.append(el("h3","",label),el("p","nba-oo-sample",`${row.games} PJ · ${row.time}`));
  const metrics=el("dl","nba-oo-metrics");
  for (const [label,value,note] of [
    ["Ataque",row.OR,row.for],["Defensa",row.DR,row.against],["Diferencial",row.net,"Por 100 posesiones"]
  ]) {
    const cell=el("div");
    cell.append(el("dt","",label),el("dd","",value),el("small","",note));
    metrics.append(cell);
  }
  box.append(metrics);
  return box;
}

export async function loadOnOff(root, game, date) {
  if (!root) return;
  root.hidden=false;
  const header=el("div","nba-oo-heading"), title=el("div"), status=el("p","nba-oo-source","NBA · Juego por juego");
  title.append(el("p","nba-oo-eyebrow","ROTACIÓN EN CANCHA"),el("h2","","Con/sin jugador"));
  header.append(title,status);
  const setup=el("div","nba-oo-controls"), content=el("div");
  content.setAttribute("aria-live","polite");
  root.replaceChildren(header,setup,content);
  content.append(el("p","nba-note","Cargando comparación…"));
  const health=text=>document.getElementById("nba-health")?.append(el("p","nba-note",text));
  let report, entry;
  try {
    const response=await fetch("data/nba/onoff.json",{cache:"no-store"});
    if (!response.ok) throw Error();
    report=await response.json();
    entry=report.games?.[game.id];
    if (report.schema_version!==1 || report.source!=="NBA" || report.date!==date
        || !Number.isFinite(Date.parse(report.updated_at)) || entry?.cutoff!==game.startTimeUTC
        || sides.some(s=>entry.teams?.[s]?.team_id!==game[s+"Team"].id)) throw Error();
  } catch {
    content.replaceChildren(el("p","nba-warn","— · Comparación sin datos verificados para esta jornada."));
    health("Con/sin NBA: informe pendiente o no compatible con esta jornada.");
    return;
  }
  health(`Con/sin NBA · ${report.coverage.verified}/${report.coverage.expected} partidos reproducidos · ${when(report.updated_at)} (Caracas).`);
  const state={team:"away",range:"five",player:{}};
  function refresh(focus) {
    const t=entry.teams[state.team], range=t.windows?.[state.range];
    const pool=Object.entries(t.players);
    pool.sort(([idA,a],[idB,b])=>
      (t.windows?.five?.players[idB]?.on.values[0]??0)-(t.windows?.five?.players[idA]?.on.values[0]??0)
      || (t.windows?.season?.players[idB]?.on.values[0]??0)-(t.windows?.season?.players[idA]?.on.values[0]??0)
      || a.localeCompare(b,"es"));
    const player=state.player[state.team]=state.player[state.team]??pool[0]?.[0];
    const select=el("select","nba-oo-player");
    select.setAttribute("aria-label","Jugador");
    for (const [id,label] of pool) {
      const option=el("option","",label);
      option.value=id;
      select.append(option);
    }
    const label=el("label","nba-oo-picker");
    label.append(el("span","","Jugador"),select);
    if (player) select.value=player;
    select.disabled=!pool.length;
    select.addEventListener("change",()=>{state.player[state.team]=select.value;refresh("player");});
    setup.replaceChildren(controls("Equipo",sides.map(s=>[s,game[s+"Team"].name]),state.team,"onoffTeam"),
      controls("Período",ranges,state.range,"onoffRange"),label);
    if (focus==="player") select.focus({preventScroll:true});
    else if (focus) setup.querySelector(`[data-onoff-${focus}][aria-pressed="true"]`)?.focus({preventScroll:true});
    content.replaceChildren();
    if (!range?.verified || !player) {
      content.append(el("p","nba-warn",range?.expected===0 ? "No hay partidos anteriores en esta ventana." : "— · No hay partidos reproducidos para el equipo y período elegidos."));
      return;
    }
    content.append(el("p",range.verified<range.expected?"nba-warn":"nba-oo-sample",
      `${range.verified} de ${range.expected} partidos del equipo verificados · ${t.players[player]}`));
    const data=range.players[player];
    const on=stats(data?.on),off=stats(data?.off),absent=stats(data?.absent);
    const paired=el("div","nba-oo-grid");
    paired.append(card("En cancha",on,"on"),card("En el banco",off,"off"));
    content.append(paired);
    if (!on.enough || !off.enough) content.append(el("p","nba-oo-hint",
      `Muestra corta: se muestran puntos y posesiones. Para dar un valor por 100 hacen falta ${minGames} partidos y ${minPoss} posesiones propias y rivales por lado.`));
    const rest=el("details","nba-oo-details");
    rest.append(el("summary","","Partidos completos sin jugar"),absent.games
      ? card("No jugó",absent,"absent")
      : el("p","nba-oo-sample","No se registraron ausencias verificadas en esta muestra."));
    content.append(rest,el("p","nba-note",
      "Ataque: puntos anotados por 100 posesiones propias. Defensa: puntos recibidos por 100 posesiones rivales (menor es mejor). Las posesiones se estiman jugada a jugada y se asignan al quinteto que termina cada posesión. La comparación describe lo ocurrido, no el efecto aislado del jugador."));
  }
  setup.addEventListener("click",event=>{
    const b=event.target.closest("button");
    if (b?.dataset.onoffTeam) {state.team=b.dataset.onoffTeam;refresh("team");}
    else if (b?.dataset.onoffRange) {state.range=b.dataset.onoffRange;refresh("range");}
  });
  refresh();
}
