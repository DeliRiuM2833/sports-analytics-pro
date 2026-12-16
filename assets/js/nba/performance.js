import {el, table, panel, when} from "./shared.js?v=7a61f4b20a98";

const periods = [["season","Temporada"],["ten","Últimos 10"],["five","Últimos 5"]];
const tabs = [["summary","Resumen"],["shooting","Tiro"],["poss","Posesiones"],["form","Forma"],["data","Datos"]];
const num = new Intl.NumberFormat("es-VE",{minimumFractionDigits:1,maximumFractionDigits:1});
const pct = new Intl.NumberFormat("es-VE",{style:"percent",maximumFractionDigits:1,minimumFractionDigits:1});
const show = (value, percentage=false) => Number.isFinite(value)?(percentage?pct:num).format(value):"—";
const volume = (s,pre,k) => Number.isFinite(s?.[pre+k+"a"])?show(s[pre+k+"m"])+" / "+show(s[pre+k+"a"]):"—";

function toggles(options,current,onChange,label){
  const bar=el("div","nba-switch");bar.setAttribute("role","group");bar.setAttribute("aria-label",label);
  for(const [key,name] of options){
    const b=el("button","",name);b.type="button";b.setAttribute("aria-pressed",String(key===current));
    b.onclick=()=>{onChange(key);};bar.append(b);
  }
  return bar;
}

export async function loadPerformance(root, game, date){
  const heading=el("header","perf-head");
  heading.append(el("p","perf-eyebrow","Comparativa NBA"),el("h2","","Rendimiento de los equipos"),
    el("p","perf-caption","Datos prepartido · Posesiones y ratings estimados."));
  root.hidden=false;
  root.replaceChildren(heading,el("p","nba-note","Cargando estadísticas del encuentro…"));
  let doc, item;
  try{
    const res=await fetch("data/nba/performance.json",{cache:"no-store",signal:AbortSignal.timeout(7000)});
    if(!res.ok)throw new Error("Sin datos");
    doc=await res.json();item=doc.games?.[game.id];
    if(doc.schema_version!==1||doc.date!==date||!item||item.cutoff!==game.startTimeUTC||
        item.teams.away.team_id!==game.awayTeam.id||item.teams.home.team_id!==game.homeTeam.id)throw new Error("Sin datos");
  }catch{
    root.replaceChildren(heading,el("p","nba-warn","Sin datos verificados de rendimiento para esta jornada. El contexto del partido sigue disponible."));return;
  }
  let period="season", loc="all", tab="summary";
  const teams=[game.awayTeam,game.homeTeam];
  const names=teams.map(t=>t.name);
  const sides=["away","home"];
  const abbreviations=teams.map((t,i)=>t.abbrev || (i===0?"VIS":"LOC"));
  function teamTile(i,window) {
    const tile=el("div","perf-team perf-"+sides[i]);
    const ticker=el("span","perf-ticker",abbreviations[i]);ticker.setAttribute("aria-hidden","true");
    const info=el("div");
    info.append(el("strong","",names[i]), el("span","perf-sample",(game.neutral?"Sede neutral":i===0?"Visitante":"Local")+" · "+
      (window?window.verified+"/"+window.expected+" PJ":"Sin muestra")));
    tile.append(ticker,info); return tile;
  }
  function ratingCard(label,detail,key,stats) {
    const card=el("section","perf-kpi");
    const scores=el("div","perf-scores");
    stats.forEach((st,i)=>{
      const value=st?.[key],score=el("div","perf-score perf-"+sides[i]);
      score.append(el("small","",abbreviations[i]),el("strong","",key==="net"&&value>0?"+"+show(value):show(value)));
      scores.append(score);
    });
    card.append(el("h3","",label),el("p","",detail),scores);
    return card;
  }
  function render(){
    const windows=["away","home"].map(side=>item.teams[side].windows?.[loc]?.[period]);
    const stats=windows.map(w=>w?.stats);
    function pair(title,key,percentage=false){return [title,...stats.map(s=>show(s?.[key],percentage))];}
    function shooting(prefix){return [["Campo · anotados / intentados",...stats.map(s=>volume(s,prefix,"fg"))],
      ["Triples · anotados / intentados",...stats.map(s=>volume(s,prefix,"three"))],
      ["Libres · anotados / intentados",...stats.map(s=>volume(s,prefix,"ft"))],
      pair("eFG% · Eficiencia de campo",prefix+"efg",true),pair("TS% · Incluye libres",prefix+"ts",true),
      pair("FTA/FGA · Libres por intento de campo",prefix+"ftr",true)];}
    const grid=(title,rows)=>{
      const result=panel(title,table(["Estadística",...names],rows));result.classList.add("perf-compare");return result;
    };
    const controls=el("div","nba-performance-controls");
    const range=el("div","perf-filter");
    range.append(el("span","perf-control-label","Período"),toggles(periods,period,k=>{period=k;render();root.querySelector("[aria-label='Período estadístico'] [aria-pressed=true]")?.focus();},"Período estadístico"));
    controls.append(range);
    const label=el("label","perf-filter");
    label.append(el("span","perf-control-label","Condición de los equipos"));
    const select=el("select");select.setAttribute("aria-label","Condición de los equipos");
    for(const [key,label] of [["all","Todos sus partidos"],["split","Visitante / local"]]){const o=el("option","",label);o.value=key;o.selected=loc===key;select.append(o);}
    select.onchange=()=>{loc=select.value;render();root.querySelector("select")?.focus();};label.append(select);controls.append(label);
    const matchup=el("div","perf-matchup");windows.forEach((w,i)=>matchup.append(teamTile(i,w)));
    const tabBar=toggles(tabs,tab,k=>{tab=k;render();root.querySelector("[aria-label='Vistas de rendimiento'] [aria-pressed=true]")?.focus();},"Vistas de rendimiento");
    tabBar.classList.add("perf-views");
    const view=el("div");view.setAttribute("aria-live","polite");
    root.replaceChildren(heading,matchup,controls,tabBar,view);
    if(windows.some(w=>!w?.stats))view.append(el("p","nba-warn","Si no está completa la muestra de un equipo, se muestra —. No se sustituye por partidos más antiguos."));
    if(tab==="summary"){
      const kpis=el("div","perf-kpis");
      kpis.append(ratingCard("Ataque","Puntos a favor por 100","ortg",stats),
        ratingCard("Defensa","Puntos en contra por 100","drtg",stats),
        ratingCard("Balance","Diferencia por 100","net",stats));
      view.append(kpis,grid("Eficiencia y ritmo",[
        pair("Ritmo · Posesiones por 48 min","pace"),
        pair("Puntos anotados por partido","points"),pair("Puntos recibidos por partido","opp_points")]));
    }
    if(tab==="shooting")view.append(grid("Tiro a favor · Por partido",shooting("")),grid("Tiro permitido · Por partido",shooting("opp_")));
    if(tab==="poss")view.append(grid("Cuidado del balón y rebote",[
      pair("TOV% · Pérdidas propias","tov",true),pair("TOV% · Pérdidas del rival","opp_tov",true),
      pair("ORB% · Rebote ofensivo","orb",true),pair("DRB% · Rebote defensivo","drb",true),
      pair("ORB% · Rebote ofensivo permitido","opp_orb",true)]));
    if(tab==="form"){
      for(let i=0;i<2;i++){
        const team=item.teams[["away","home"][i]].windows?.[loc];
        view.append(panel(names[i],table(["Período","PJ verificados","Net Rating","Ritmo"],
          periods.map(([key,label])=>{const w=team?.[key];return [label,w?w.verified+"/"+w.expected:"—",show(w?.stats?.net),show(w?.stats?.pace)];}))));
      }
      view.append(el("p","nba-note","Forma observada. No se ajusta por fuerza de los rivales ni predice el resultado."));
    }
    if(tab==="data"){
      const link=el("a","","Ver fuente ESPN");link.href="https://www.espn.com/nba/scoreboard";link.rel="noopener noreferrer";
      view.append(panel("Fuente y método",el("p","","Actualizado: "+when(doc.updated_at)+" · Caracas"), el("p","nba-note",doc.method),
        el("p","nba-note","La comparación local/visitante excluye sedes neutrales. El ritmo por 48 minutos incluye el tiempo real de prórroga. No se usa el resultado del partido seleccionado."),link));
    }
  }
  render();
}
