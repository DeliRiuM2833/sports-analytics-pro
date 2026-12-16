import {el,table,when} from "./shared.js?v=7a61f4b20a98";
const VERSION="nba-team-pace-efficiency-v0.1";
const VERSION02="nba-team-context-v0.2";
const views=[["summary","Resumen"],["points","Puntos"],["quality","Fiabilidad"],["props","Props de jugadores"]];
const number=(v,n=1)=>Number.isFinite(v)?new Intl.NumberFormat("es-VE",{minimumFractionDigits:n,maximumFractionDigits:n}).format(v):"—";
const dec=(v)=>number(v,3);
const valid=(r,g)=>r?.version===VERSION&&r.game?.id===g.id&&r.game.start===g.startTimeUTC&&
  ["away","home"].every(s=>r.game.teams?.[s]===g[s+"Team"].id)&&Date.parse(r.captured_at)<Date.parse(g.startTimeUTC)&&
  Number.isFinite(r.forecast?.home_win)&&r.forecast.home_win>=0&&r.forecast.home_win<=1&&
  [r.forecast.points?.home,r.forecast.points?.away,r.forecast.total].every(x=>Number.isFinite(x)&&x>0)&&
  r.forecast.simulations===6000&&r.forecast.bins?.length===6&&
  r.forecast.bins.every(x=>Number.isInteger(x)&&x>=0)&&r.forecast.bins.reduce((a,b)=>a+b,0)===6000;
const valid02=(r,g)=>r?.version===VERSION02&&r.game?.id===g.id&&r.game.start===g.startTimeUTC&&
  ["away","home"].every(s=>r.game.teams?.[s]===g[s+"Team"].id)&&Date.parse(r.captured_at)<Date.parse(g.startTimeUTC)&&
  Number.isFinite(r.forecast?.home_win)&&r.forecast.home_win>=0&&r.forecast.home_win<=1&&
  [r.forecast.points?.home,r.forecast.points?.away,r.forecast.total,
   r.adjustments?.away?.margin,r.adjustments?.home?.margin].every(Number.isFinite)&&
  r.forecast.simulations===6000;
const note=t=>el("p","nba-note",t);
const card=t=>{const n=el("div","np6-card");n.append(el("h3","",t));return n;};
const tile=(t,v,cls="")=>{const n=el("div","np6-tile "+cls);n.append(el("span","",t),el("strong","",v));return n;};
export async function loadModel(root,g,date){
  if(!root)return;
  root.hidden=false;root.replaceChildren(el("h2","","Modelo predictivo"),note("Consultando registro prepartido…"));
  let d=null,d02=null;
  const load=async(path,version)=>{
    try{
      const r=await fetch(path,{cache:"no-store",signal:AbortSignal.timeout(7000)});
      if(!r.ok)return null;
      const x=await r.json();
      return x.schema_version===1&&x.model===version&&x.experimental===true&&x.preview===false&&x.date===date?x:null;
    }catch{return null;}
  };
  [d,d02]=await Promise.all([load("data/nba/model_status.json",VERSION),
    load("data/nba/model_v02_status.json",VERSION02)]);
  const stored=d?.games?.[g.id]?.record, forecast=valid(stored,g)?stored.forecast:null;
  const evalData=d?.evaluation;
  const stored02=d02?.games?.[g.id]?.record, forecast02=valid02(stored02,g)?stored02.forecast:null;
  const eval02=d02?.evaluation;
  const h=el("header","np6-header");
  h.append(el("p","eyebrow","PRONÓSTICO DE EQUIPOS"),
    el("h2","","Modelo predictivo"),note("Ganador final, puntos proyectados y registro prepartido."),
    el("span","np6-badge","EXPERIMENTAL · SIN VALIDAR"));
  const controls=el("nav","np6-tabs"),body=el("div");
  controls.setAttribute("aria-label","Vistas del modelo");controls.setAttribute("role","tablist");
  body.id="np6-view";body.setAttribute("role","tabpanel");
  root.replaceChildren(h,controls,body);
  const state=el("p","",forecast?`Modelo NBA · Registro guardado · ${when(stored.captured_at)} Caracas`:"Modelo NBA · Sin registro prepartido para este encuentro");
  document.getElementById("nba-health")?.append(state);
  const buttons=[];
  const quiet="Aún no hay un pronóstico prepartido verificable para este encuentro.";
  function show(view,focus=false){
    for(const [k,b] of buttons){b.setAttribute("aria-selected",String(k===view));b.tabIndex=k===view?0:-1;if(focus&&k===view)b.focus();}
    body.setAttribute("aria-labelledby","np6-tab-"+view);body.replaceChildren();
    if(view==="summary"){
      if(!forecast){
        body.append(note(d?.games?.[g.id]?.state==="fixture_changed"?"El horario o los equipos cambiaron. No se reutiliza el pronóstico anterior.":quiet),
          note("No mostramos porcentajes inventados ni creamos pronósticos después del inicio."));return;
      }
      const win=card("Probabilidad de ganar"),pair=el("div","np6-pair");
      pair.append(tile(g.awayTeam.name,number(100*(1-forecast.home_win))+" %","np6-away"),
        tile(g.homeTeam.name,number(100*forecast.home_win)+" %","np6-home"));
      const bar=el("div","np6-track"),fill=el("span");
      bar.setAttribute("aria-hidden","true");fill.style.width=100*(1-forecast.home_win)+"%";bar.append(fill);
      win.append(pair,bar,note("Ganador final, incluida la prórroga."));
      const score=card("Puntos proyectados"),tiles=el("div","np6-score");
      tiles.append(tile(g.awayTeam.name,number(forecast.points.away)),
        tile(g.homeTeam.name,number(forecast.points.home)),tile("Total",number(forecast.total),"np6-total"));
      score.append(tiles,note("Promedios estimados, no un marcador exacto."));
      body.append(win,score,note(`Guardado: ${when(stored.captured_at)} · Caracas. Usa ataque, defensa y ritmo; no incluye bajas ni alineaciones.`));
      if(forecast02){
        const c02=card("Versión experimental v0.2 · con contexto");
        c02.append(el("span","np6-badge","EXPERIMENTAL · EN EVALUACIÓN"));
        const pair02=el("div","np6-pair");
        pair02.append(tile(g.awayTeam.name,number(100*(1-forecast02.home_win))+" %","np6-away"),
          tile(g.homeTeam.name,number(100*forecast02.home_win)+" %","np6-home"));
        const tiles02=el("div","np6-score");
        tiles02.append(tile(g.awayTeam.name,number(forecast02.points.away)),
          tile(g.homeTeam.name,number(forecast02.points.home)),tile("Total",number(forecast02.total),"np6-total"));
        const adj=stored02.adjustments;
        c02.append(pair02,tiles02,note(`Ajuste de contexto al margen: ${g.awayTeam.name} ${number(adj.away.margin)} pts · ${g.homeTeam.name} ${number(adj.home.margin)} pts (bajas oficiales, descanso y viaje). Guardado: ${when(stored02.captured_at)} · Caracas.`),
          note("Se está probando contra la v0.1 en los mismos partidos. No reemplaza al modelo principal ni es una recomendación de apuesta."));
        body.append(c02);
      }else{
        body.append(note("Versión experimental v0.2 (bajas, descanso y viaje): aún sin registro prepartido verificable para este encuentro."));
      }
    }
    if(view==="points"){
      if(!forecast){body.append(note(quiet));return;}
      const c=card("Distribución del total");
      ["209 o menos","210–219","220–229","230–239","240–249","250 o más"].forEach((label,i)=>{
        const pct=forecast.bins[i]/forecast.simulations*100,row=el("div","np6-dist"),track=el("div","np6-track"),fill=el("span");
        track.setAttribute("aria-hidden","true");fill.style.width=pct+"%";track.append(fill);
        row.append(el("span","",label),track,el("span","",number(pct)+" %"));c.append(row);
      });
      c.append(note("Las barras son una distribución experimental, no una medida de confianza validada."));body.append(c);
    }
    if(view==="quality"){
      const c=card("Fiabilidad y registro prepartido");
      const sample=Number.isSafeInteger(evalData?.games)?evalData.games:0;
      c.append(note(`Partidos evaluados: ${sample} · Jornadas: ${evalData?.dates??0}`));
      const steps=el("div","np6-score");
      for(const [title,txt] of [["Antes","Guardar el pronóstico"],["Después","Leer el marcador final"],["Comparar","Mismos partidos"]]){
        const box=el("div","np6-tile");box.append(el("b","",title),el("span","",txt));steps.append(box);
      }
      const m=evalData?.metrics?.model,b=evalData?.metrics?.baseline;
      c.append(steps,table(["Qué medimos","Modelo","Referencia"],[
        ["Victoria · Brier",dec(m?.brier),sample?dec(b?.brier):"50/50"],
        ["Equipo · MAE de puntos",dec(m?.mae_team),sample?dec(b?.mae_team):"Promedio previo"],
        ["Total · MAE de puntos",dec(m?.mae_total),sample?dec(b?.mae_total):"Suma de promedios"]
      ]),note("Brier: error de probabilidades. MAE: error medio en puntos. Menor es mejor en ambos."));
      if(d?.result_source_errors)c.append(note("Algunos resultados están pendientes de verificación."));
      body.append(c);
      const c02=card("Versión experimental v0.2 · con contexto");
      const sample02=Number.isSafeInteger(eval02?.games)?eval02.games:0;
      c02.append(el("span","np6-badge","EXPERIMENTAL · EN EVALUACIÓN"),
        note(`Partidos evaluados: ${sample02} · Jornadas: ${eval02?.dates??0}. Mismos partidos para v0.2, v0.1 y referencias.`));
      const m02=eval02?.metrics?.model,b01=eval02?.metrics?.base_v01,ref02=eval02?.metrics?.baseline;
      c02.append(table(["Qué medimos","v0.2","v0.1","Referencia"],[
        ["Victoria · Brier",dec(m02?.brier),dec(b01?.brier),sample02?dec(ref02?.brier):"50/50"],
        ["Equipo · MAE de puntos",dec(m02?.mae_team),dec(b01?.mae_team),sample02?dec(ref02?.mae_team):"Promedio previo"],
        ["Total · MAE de puntos",dec(m02?.mae_total),dec(b01?.mae_total),sample02?dec(ref02?.mae_total):"Suma de promedios"]
      ]),note("Menor es mejor. Con pocos partidos, cualquier diferencia puede ser ruido; no es una recomendación de apuesta."));
      body.append(c02);
    }
    if(view==="props"){
      const c=card("Props de jugadores");
      c.append(el("span","np6-badge","MÁS ADELANTE"),
        note("Puntos, rebotes, asistencias, triples y combinaciones como PRA. Todavía no hay probabilidades individuales."),
        note("Mientras tanto, los resultados anteriores están en Jugadores → Líneas."));body.append(c);
    }
  }
  for(const [key,name] of views){
    const b=el("button","",name);b.type="button";b.id="np6-tab-"+key;
    b.setAttribute("role","tab");b.setAttribute("aria-controls",body.id);b.addEventListener("click",()=>show(key));
    controls.append(b);buttons.push([key,b]);
  }
  controls.addEventListener("keydown",event=>{
    const active=buttons.findIndex(([,b])=>b===event.target);if(active<0)return;
    const j=({ArrowRight:(active+1)%buttons.length,ArrowLeft:(active-1+buttons.length)%buttons.length,Home:0,End:buttons.length-1})[event.key];
    if(j!==undefined){event.preventDefault();show(buttons[j][0],true);}
  });
  show("summary");
}
