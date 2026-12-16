import {el, panel, table, when} from "./shared.js?v=7a61f4b20a98";

const periods=[["season","Temporada"],["ten","Últimos 10"],["five","Últimos 5"]];
const views=[["summary","Resumen"],["zones","Zonas"],["styles","Estilos"],["control","Rebote y balón"],["pace","Ritmo"]];
const zones=[["rim","Área restringida"],["paint","Resto de la pintura"],["mid","Media distancia"],["corner","Triple de esquina"],["arc","Triple por encima del arco"],["unknown","Sin zona verificable"]];
const styles=[["transition","Transición"],["handler","Pick-and-roll · Manejador"],["roll","Pick-and-roll · Continuador"],["isolation","Aislamiento"],["post","Poste bajo"]];
const n=new Intl.NumberFormat("es-VE",{maximumFractionDigits:1,minimumFractionDigits:1});
const ppp=new Intl.NumberFormat("es-VE",{maximumFractionDigits:2,minimumFractionDigits:2});
const pct=new Intl.NumberFormat("es-VE",{style:"percent",maximumFractionDigits:1,minimumFractionDigits:1});
const fmt=(x,f=n)=>Number.isFinite(x)?f.format(x):"—";
const ratio=(a,b)=>Number.isFinite(a)&&Number.isFinite(b)&&b>0?a/b:null;
const coverage=w=>w?`${w.verified}/${w.expected}`:"—";
const valid=(d,g,date)=>{
  const v=d?.games?.[g.id];
  return d?.schema_version===1&&d.date===date&&v?.cutoff===g.startTimeUTC&&
    ["away","home"].every(s=>v.teams?.[s]?.team_id===g[s+"Team"].id)?v:null;
};
async function doc(file){
  try{
    const r=await fetch("data/nba/"+file+".json",{cache:"no-store",signal:AbortSignal.timeout(7000)});
    return r.ok?await r.json():null;
  }catch{return null;}
}
function toggle(key, options, selected, event, title){
  const row=el("div","nba-switch mt-switch");
  row.setAttribute("role","group");row.setAttribute("aria-label",title);
  for(const [k,label] of options){
    const b=el("button","",label);b.type="button";b.dataset[key]=k;
    b.setAttribute("aria-pressed",String(k===selected));b.addEventListener("click",()=>event(k));row.append(b);
  }
  return row;
}
function profile(t,k){
  const a=t?.zones?.[k];
  return a && t.attempts>0 ? [a[0],a[1],ratio(a[1],t.attempts),k==="unknown"?null:ratio(a[0],a[1])] : null;
}
function fast(t){
  const f=t?.fast_break;
  return f?.[1]>0?`${fmt(ratio(...f))} · ${f[1]} PJ`:"—";
}

function styleCell(v){
  if(!v||!Number.isFinite(v.freq)||!Number.isFinite(v.ppp)||!Number.isInteger(v.poss)||v.poss<10||!Number.isInteger(v.games))return "—";
  return `${fmt(v.freq,pct)} frec. · ${fmt(v.ppp,ppp)} PPP · ${v.poss} pos. · ${v.games} PJ`;
}

export async function loadMatchup(root,game,date){
  const heading=el("header","mt-head");
  heading.append(el("p","mt-kicker","COMPARATIVA NBA"),el("h2","","Matchup táctico"),
    el("p","nba-note","Dónde encuentra tiros cada ataque y qué permite la defensa rival."));
  root.hidden=false;root.replaceChildren(heading,el("p","nba-note","Cargando comparación…"));
  const [zd,pd,sd]=await Promise.all([doc("matchup"),doc("performance"),doc("styles")]);
  const shots=valid(zd,game,date),perf=valid(pd,game,date);
  const stored=valid(sd,game,date);
  const style=stored?.phase===game.season_type&&stored.date===date&&
    Date.parse(stored.captured_at)<Date.parse(game.startTimeUTC)?stored:null;
  const names=Object.fromEntries(["away","home"].map(k=>[k,game[k+"Team"].name]));
  let side="away",window="season",tab="summary";
  function change(key,k){
    if(key==="side")side=k;else if(key==="window")window=k;else tab=k;
    render();
    root.querySelector(`[data-${key}="${k}"]`)?.focus();
  }
  function render(){
    const rival=side==="away"?"home":"away";
    const az=shots?.teams[side].windows?.[window],dz=shots?.teams[rival].windows?.[window];
    const aw=perf?.teams[side].windows?.all?.[window],dw=perf?.teams[rival].windows?.all?.[window];
    const a=az?.for,d=dz?.against;
    const columns=["Estadística",names[side]+" · Ataque",names[rival]+" · Permite"];
    const c=el("div","mt-cross",`${names[side]} ataca → ${names[rival]} defiende`);
    const source=el("p","nba-note",`Muestra de tiros: ${coverage(az)} PJ de ataque · ${coverage(dz)} PJ de defensa`);
    const out=el("div","mt-content");
    out.setAttribute("aria-live","polite");
    root.replaceChildren(heading,
      toggle("window",periods,window,k=>change("window",k),"Período táctico"),
      toggle("side",Object.entries(names).map(([k,v])=>[k,"Ataca "+v]),side,k=>change("side",k),"Dirección del matchup"),
      c,source,toggle("view",views,tab,k=>change("view",k),"Vistas tácticas"),out);
    if(tab==="summary"){
      const grid=el("div","mt-cards");
      for(const [k,label] of zones.filter(([k])=>["rim","corner","arc"].includes(k))){
        const x=profile(a,k),y=profile(d,k);
        grid.append(panel(label,el("strong","mt-number",`${fmt(x?.[2],pct)} / ${fmt(y?.[2],pct)}`),
          el("p","nba-note","Parte de los tiros del ataque / de los tiros que permite el rival.")));
      }
      const leader=zones.filter(([k])=>k!=="unknown")
        .map(([k,label])=>({label, attack:profile(a,k), defense:profile(d,k)}))
        .sort((x,y)=>(y.attack?.[1]??0)-(x.attack?.[1]??0))[0];
      const line=leader.attack?.[1]>0 && leader.defense?.[1]>0
        ? `${names[side]} ha buscado más esta zona: ${leader.label.toLowerCase()} (${fmt(leader.attack[2],pct)} de sus tiros). Ahí, ${names[rival]} permitió ${fmt(leader.defense[3],pct)} de acierto en ${leader.defense[1]} intentos.`
        : "Sin muestra suficiente para comparar la zona más usada.";
      out.append(el("h3","","Lectura del cruce"),el("p","mt-reading",line),grid,
        el("p","nba-note","El volumen dice dónde buscan el tiro; el acierto dice cómo les fue. Una diferencia histórica no es una proyección."));
    }
    if(tab==="zones"){
      const blocks=zones.map(([k,label])=>{
        const row=[profile(a,k),profile(d,k)].map(x=>x?`${x[0]}/${x[1]} · ${fmt(x[2],pct)} vol. · ${fmt(x[3],pct)} FG`:"—");
        return [label,...row];
      });
      out.append(panel("Mapa de tiro: volumen y acierto",table(columns,blocks)),
        el("p","nba-note","Formato: anotados/intentos · % de todos los tiros · % de acierto. Zona aproximada según las coordenadas NBA. Los tiros sin ubicación cuentan en el total, pero no se asignan a otra zona."));
    }
    if(tab==="styles"){
      const src=el("a","nba-source-link","Ver NBA Stats · Synergy");src.href="https://www.nba.com/stats/teams/transition";src.target="_blank";src.rel="noopener noreferrer";
      const notes=el("p","nba-note",style?
        `Temporada hasta antes del partido. Captura: ${when(style.captured_at)} · Caracas. Los Últimos 5/10 no cambian esta tabla.`:
        "Sin captura de temporada verificable antes de este partido. No se usan cifras publicadas después del inicio.");
      out.append(panel("Contraataque · ventana seleccionada",table(columns,[
        ["Puntos de contraataque por partido",fast(a),fast(d)]
      ])),panel("Tipos de jugada · Temporada",notes,table(columns,styles.map(([key,label])=>[
        label,styleCell(style?.teams[side]?.offensive?.[key]),styleCell(style?.teams[rival]?.defensive?.[key])
      ])),el("p","nba-note","Frec. = porcentaje de posesiones clasificadas; PPP = puntos por posesión; pos. y PJ muestran la muestra. En defensa, son la frecuencia y los puntos que concede el equipo."),src));
    }
    if(tab==="control"){
      out.append(panel("Rebote, pérdidas y tiros libres",table(columns,[
        ["Rebote ofensivo",fmt(aw?.stats?.orb,pct),fmt(dw?.stats?.opp_orb,pct)],
        ["Pérdidas",fmt(aw?.stats?.tov,pct),fmt(dw?.stats?.opp_tov,pct)],
        ["Intentos de libres por cada 100 tiros de campo",fmt(Number.isFinite(aw?.stats?.ftr)?100*aw.stats.ftr:null),fmt(Number.isFinite(dw?.stats?.opp_ftr)?100*dw.stats.opp_ftr:null)]
      ])),el("p","nba-note",`Fuente: Rendimiento ESPN · ${coverage(aw)} y ${coverage(dw)} PJ. El rebote compara lo que captura el ataque con lo que concede el rival.`));
    }
    if(tab==="pace"){
      const grid=el("div","mt-cards");
      for(const [s,w] of [[side,aw],[rival,dw]])grid.append(panel(names[s],
        el("strong","mt-number",fmt(w?.stats?.pace)),el("p","nba-note","Posesiones estimadas por 48 min · "+coverage(w)+" PJ")));
      out.append(el("h3","","Ritmo observado"),grid,
        el("p","nba-note","Los ritmos muestran cómo han jugado, no quién impondrá el ritmo. No se promedian para pronosticar un total."));
    }
    if(!shots||!az?.verified||!dz?.verified)out.append(el("p","nba-warn","Faltan tiros verificados para uno o ambos equipos. Las cifras no disponibles se muestran como —."));
    else if(az.verified<az.expected||dz.verified<dz.expected)out.append(el("p","nba-note","Muestra parcial. No se sustituyen los partidos faltantes por partidos más antiguos."));
    const info=el("details","mt-source");
    info.append(el("summary","","Fuentes, cobertura y definiciones"),
      el("p","nba-note",`Tiros: jugada por jugada NBA y totales del acta · ${shots?when(zd.updated_at):"—"} Caracas. Rendimiento: ESPN · ${perf?when(pd.updated_at):"—"} Caracas.`),
      el("p","nba-note","Solo partidos anteriores al inicio. No genera probabilidades ni recomendaciones."));
    out.append(info);
  }
  render();
  const health=document.getElementById("nba-health");
  if(health){
    health.append(panel("Tipos de jugada · NBA Stats",el("p",style?"nba-note":"nba-warn",
      style?`Captura para este partido: ${when(style.captured_at)} · Caracas`:"Aún no hay captura prepartido verificable.")));
    const status=shots? Object.values(shots.teams).every(t=>t.windows?.season?.verified===t.windows?.season?.expected && t.windows?.season)
      ?"Cobertura completa de tiros":"Cobertura parcial de tiros":"No disponible para esta jornada";
    health.append(panel("Matchup táctico",el("p",shots?"nba-note":"nba-warn",status),
      el("p","nba-note",`Fuente NBA · ${shots?when(zd.updated_at):"—"} Caracas`)));
  }
}
