import {el,table,when} from "./shared.js?v=e4de616cfbc5";

const fields=["pts","reb","ast","tov","stl","blk","oreb","dreb","pf","fgm","fga","tpm","tpa","ftm","fta","usage_num","usage_den"];
const periods=[["season","Temporada",Infinity],["ten","Últimos 10",10],["five","Últimos 5",5]];
const views=[["summary","Resumen"],["shots","Tiro y uso"],["chances","Oportunidades"],["form","Forma y rol"],["lines","Líneas"]];
const markets=[
  ["pts","Puntos",24.5,49.5],["reb","Rebotes",5.5,24.5],["ast","Asistencias",5.5,19.5],
  ["tpm","Triples",2.5,10.5],["pr","Puntos + rebotes",24.5,69.5],
  ["pa","Puntos + asistencias",24.5,69.5],["ra","Rebotes + asistencias",9.5,39.5],
  ["pra","Puntos + rebotes + asistencias",29.5,89.5],["tov","Pérdidas",1.5,9.5],
  ["stl","Robos",0.5,8.5],["blk","Tapones",0.5,8.5],["oreb","Rebotes ofensivos",1.5,12.5],
  ["dreb","Rebotes defensivos",3.5,19.5],["pf","Faltas personales",2.5,5.5]
];
const names={Out:"Baja",Available:"Disponible",Questionable:"Cuestionable",Doubtful:"Dudoso",Probable:"Probable","Day-To-Day":"Día a día"};
const num=new Intl.NumberFormat("es-VE",{maximumFractionDigits:1,minimumFractionDigits:1});
const display=n=>Number.isFinite(n)?num.format(n):"—";
const percent=(a,b)=>b>0?display(100*a/b)+" %":"—";
const avg=(xs,k)=>xs.length?xs.reduce((a,x)=>a+x[k],0)/xs.length:null;
const median=(xs,k)=>{const a=xs.map(x=>x[k]).sort((x,y)=>x-y),i=Math.floor(a.length/2);return a.length?(a[i]+a[Math.floor((a.length-1)/2)])/2:null;};
const amount=(row,key)=>({pr:row.pts+row.reb,pa:row.pts+row.ast,ra:row.reb+row.ast,pra:row.pts+row.reb+row.ast})[key]??row[key];
export function parseLine(raw){
  const s=String(raw).trim().replace(",",".");
  const n=Number(s);
  return /^\d+(?:\.\d+)?$/.test(s)&&n>=0&&n<=200&&Number.isInteger(n*2)?n:null;
}
export function frequency(rows,key,line){
  const v=rows.map(x=>amount(x,key));
  return [v.filter(x=>x>line).length,v.filter(x=>x===line).length,v.filter(x=>x<line).length];
}
const label=(parent,id,name,input)=>{
  const l=el("label","np-label",name);l.htmlFor=id;input.id=id;
  parent.append(l,input);return input;
};
const option=(id,text)=>{const n=el("option","",text);n.value=id;return n;};
const button=(label,value,selected,action)=>{
  const b=el("button","",label);b.type="button";b.value=value;b.setAttribute("aria-pressed",String(selected===value));
  b.addEventListener("click",()=>action(value));return b;
};
function switcher(label,opts,current,choose){
  const row=el("div","np-switch");row.setAttribute("role","group");row.setAttribute("aria-label",label);
  for(const [k,v] of opts)row.append(button(v,k,current,choose));
  return row;
}
const panel=(title)=>{const box=el("section","np-card");box.append(el("h3","",title));return box;};
const statsTable=(rows)=>table(["Estadística","Valor"],rows);
const note=t=>el("p","nba-note",t);
const nrows=(xs)=>xs.length+" apariciones";
const means=(a,b,k)=>[display(avg(a,k)),display(avg(b,k))];
const starts=xs=>xs.filter(x=>x.start===1).length;
const mixed=(xs,k)=>[display(avg(xs,k)),display(median(xs,k))];
const sum=(xs,k)=>xs.reduce((a,x)=>a+x[k],0);

function decode(row,games){
  if(!Array.isArray(row)||row.length!==fields.length+3||row.some(x=>!Number.isSafeInteger(x)||x<0)
       ||!games[row[0]]||row[2]>1)return null;
  return {game:games[row[0]],min:row[1]/60,start:row[2],...Object.fromEntries(fields.map((k,i)=>[k,row[i+3]]))};
}
function coverage(root,t,subtitle){
  if(!t)return;
  const detail=el("details","np-coverage");detail.append(el("summary","",subtitle));
  const heading=el("p","",`Box scores verificados: ${t.verified} de ${t.expected} partidos del equipo.`);
  detail.append(heading,note("Ventanas de apariciones con este equipo, previas al encuentro. Los partidos sin jugar no cuentan como cero. Si falta un box score, la muestra puede estar incompleta."));
  root.append(detail);
}

export async function loadPlayers(root,game,date){
  if(!root)return;
  root.hidden=false;root.replaceChildren(el("h2","","Jugadores"),note("Cargando historial individual…"));
  const health=document.getElementById("nba-health");
  const healthLine=el("p","", "Jugadores · Consultando");
  health?.append(healthLine);
  let d,match;
  try{
    const res=await fetch("data/nba/players.json",{cache:"no-store",signal:AbortSignal.timeout(9000)});
    if(!res.ok)throw Error("Sin archivo");
    d=await res.json();match=d?.games?.[game.id];
    if(d.schema_version!==1||d.date!==date||match?.cutoff!==game.startTimeUTC||
       !Array.isArray(d.fields)||d.fields.join()!==fields.join()||
       !["away","home"].every(s=>{
         const t=match.teams?.[s];return t?.team_id===game[s+"Team"].id&&
           Array.isArray(t.players)&&Array.isArray(t.games)&&t.verified===t.games.length&&
           Number.isSafeInteger(t.expected)&&t.expected>=t.verified;
       }))throw Error("Jornada distinta");
  }catch{
    root.replaceChildren(el("h2","","Jugadores"),note("Aún no hay datos individuales verificados para este encuentro. El resto de la ficha sigue disponible."));
    healthLine.textContent="Jugadores · Pendiente para este encuentro";return;
  }
  const ht=Object.values(match.teams);
  healthLine.textContent=`Jugadores · ${ht.every(t=>t.verified===t.expected)?"Cobertura completa":"Cobertura parcial"} · ${when(d.updated_at)} Caracas`;
  let side="away", period="ten", view="summary", key="pts", line=24.5, id=null;
  let tracking, trackingPending;
  async function loadTracking(){
    try{
      const r=await fetch("data/nba/player_tracking.json",{cache:"no-store",signal:AbortSignal.timeout(8000)});
      if(!r.ok)return null;
      const x=await r.json(),v=x.games?.[game.id];
      return x.schema_version===1&&x.date===date&&v?.cutoff===game.startTimeUTC&&
        ["away","home"].every(s=>v.teams?.[s]?.team_id===game[s+"Team"].id)?{v,updated:x.updated_at}:null;
    }catch{return null;}
  }
  const header=el("header","np-header");header.append(el("p","eyebrow","ANÁLISIS INDIVIDUAL"),el("h2","","Jugadores"),note("Producción, oportunidades y cambios de rol."));
  const teams=el("div"), profile=el("div"), controls=el("div"), body=el("div","np-body"), footer=el("footer","np-footer");
  footer.append(note(`Actualizado: ${when(d.updated_at)} · Caracas · ESPN`));
  root.replaceChildren(header,teams,profile,controls,body,footer);

  function render(focus){
    const team=match.teams[side],person=team.players.find(p=>p.id===id)||team.players[0];
    const all=(person?.rows??[]).map(x=>decode(x,team.games)).filter(Boolean);
    const rows=all.slice(-periods.find(([k])=>k===period)[2]);
    const recent=all.slice(-5), ten=all.slice(-10);
    teams.replaceChildren(switcher("Equipo",["away","home"].map(s=>[s,game[s+"Team"].name]),side,k=>{side=k;id=null;render("team");}));
    if(focus==="team")teams.querySelector('[aria-pressed="true"]')?.focus({preventScroll:true});
    profile.replaceChildren();controls.replaceChildren();body.replaceChildren();
    if(!person){
      body.append(note("Todavía no hay box scores previos verificables de este equipo."));coverage(body,team,"Fuentes y cobertura");return;
    }
    const select=el("select","np-select");
    for(const p of team.players)select.append(option(p.id,`${p.name}${p.pos?" · "+p.pos:""}`));
    select.value=person.id;
    select.addEventListener("change",()=>{id=select.value;render("person");});
    label(profile,"np-player-select","Seleccionar jugador",select);
    if(focus==="person")select.focus({preventScroll:true});
    const who=el("div","np-card np-person");
    const face=el("div","np-avatar",person.name.trim().split(/\s+/).map(x=>x[0]).slice(0,2).join(""));
    if(/^\d+$/.test(person.id)){
      const portrait=el("img");portrait.alt="";portrait.referrerPolicy="no-referrer";
      portrait.addEventListener("load",()=>face.replaceChildren(portrait),{once:true});
      portrait.src=`https://a.espncdn.com/i/headshots/nba/players/full/${person.id}.png`;
    }
    const info=el("div");info.append(el("h3","",person.name));
    if(person.status&&Object.hasOwn(names,person.status))info.append(el("span","np-badge",names[person.status]+" · Reporte NBA"));
    info.append(note(ten.length?`${starts(ten)}/${ten.length} como titular · ${display(avg(ten,"min"))} min de media reciente`:"Sin apariciones verificadas con este equipo."));
    who.append(face,info);profile.append(who);
    controls.append(switcher("Ventana de apariciones",periods,period,k=>{period=k;render("period");}),
      switcher("Vista de jugadores",views,view,k=>{view=k;render("view");}));
    if(focus==="period"||focus==="view")controls.children[focus==="period"?0:1].querySelector('[aria-pressed="true"]')?.focus({preventScroll:true});
    if(!rows.length){body.append(note("Sin apariciones verificadas. No se registra como cero."));coverage(body,team,"Fuentes y cobertura");return;}
    if(team.verified<team.expected)body.append(note(`Muestra parcial: ${team.verified} de ${team.expected} partidos del equipo verificados.`));

    if(view==="summary"){
      const card=panel("Producción por aparición");card.append(note(nrows(rows)));
      const tiles=el("div","np-tiles");
      for(const [k,label] of markets.slice(0,3)){
        const t=el("div","np-tile");t.append(el("span","",label),el("strong","",display(avg(rows,k))),note("Por partido"));tiles.append(t);
      }
      card.append(tiles,table(["Estadística","Media","Mediana"],[
        ["Minutos",...mixed(rows,"min")],["Triples",...mixed(rows,"tpm")],
        ["Pérdidas",...mixed(rows,"tov")],["Rebotes ofensivos",...mixed(rows,"oreb")],
        ["Rebotes defensivos",...mixed(rows,"dreb")],["Robos",...mixed(rows,"stl")],
        ["Tapones",...mixed(rows,"blk")],["Faltas personales",...mixed(rows,"pf")]
      ]));body.append(card);
    }
    if(view==="shots"){
      const card=panel("Tiro, volumen y uso"), denominator=2*(sum(rows,"fga")+.44*sum(rows,"fta"));
      card.append(note(nrows(rows)),table(["Tiro","Anotados/PJ","Intentos/PJ","Acierto"],[
        ...[["Campo","fg"],["Triples","tp"],["Libres","ft"]].map(([n,k])=>[n,...mixedShot(rows,k),percent(sum(rows,k+"m"),sum(rows,k+"a"))])
      ]),statsTable([["Eficiencia real de tiro (TS%)",percent(sum(rows,"pts"),denominator)],
        ["Tiros de campo por 36 min",sum(rows,"min")>0?display(36*sum(rows,"fga")/sum(rows,"min")):"—"],
        ["Uso ofensivo estimado (USG%)",percent(sum(rows.filter(r=>r.min>0),"usage_num"),sum(rows,"usage_den"))]]),
      note("TS% y USG% usan 0,44 por tiro libre. El uso es una estimación de box score: compara tiros y pérdidas del jugador con el volumen del equipo, ajustado por sus minutos. No mide posesiones reales en cancha."));body.append(card);
    }
    if(view==="chances"){
      const card=panel("Oportunidades de producción");
      if(tracking===undefined&&!trackingPending){
        trackingPending=loadTracking().then(x=>{tracking=x;if(view==="chances")render();});
      }
      const observed=tracking?.v.teams[side]?.players?.[person.id]??{};
      const trackingRows=i=>rows.flatMap(row=>{
        const v=observed[row.game[0]]?.[i];
        return Number.isSafeInteger(v)&&v>=0&&v<=200?[{...row,tracked:v}]:[];
      });
      const pass=trackingRows(0),reb=trackingRows(1);
      const count=xs=>`${xs.length} de ${rows.length}`;
      card.append(note(nrows(rows)),table(["Estadística","Promedio","Muestra"],[
        ["Asistencias potenciales",display(avg(pass,"tracked")),count(pass)],
        ["Asistencias logradas",display(avg(pass.length?pass:rows,"ast")),count(pass.length?pass:rows)],
        ["Oportunidades de rebote",display(avg(reb,"tracked")),count(reb)],
        ["Rebotes logrados",display(avg(reb.length?reb:rows,"reb")),count(reb.length?reb:rows)]
      ]));
      if(tracking===undefined)card.append(note("Consultando cobertura de seguimiento…"));
      else card.append(note(tracking
        ? `Seguimiento: NBA Stats · ${when(tracking.updated)} Caracas. Cuando hay seguimiento, lo comparamos con lo logrado en esos mismos partidos. Muestra parcial si falta algún registro.`
        : "Seguimiento verificado aún no disponible para este encuentro."));
      card.append(note("Un guion significa que no hay datos verificados, no que el jugador hizo cero."));
      body.append(card);
    }
    if(view==="form"){
      const card=panel("Forma reciente y rol");
      card.append(table(["Por aparición",`Temporada · ${all.length}`,`Últimos 10 · ${ten.length}`,`Últimos 5 · ${recent.length}`],[
        ...[["Minutos","min"],["Puntos","pts"],["Rebotes","reb"],["Asistencias","ast"],["Intentos de campo","fga"],["Triples intentados","tpa"]].map(([n,k])=>[n,display(avg(all,k)),...means(ten,recent,k)]),
        ["Como titular",...[all,ten,recent].map(x=>`${starts(x)}/${x.length}`)]
      ]),note("Titularidades y minutos observados, no confirmaciones ni proyecciones del próximo encuentro."));body.append(card);
    }
    if(view==="lines")renderLines(rows,all,person);
    coverage(body,team,"Fuentes y cobertura de este jugador");
  }
  function mixedShot(rows,k){return [display(avg(rows,k+"m")),display(avg(rows,k+"a"))];}
  function renderLines(rows,all,person){
    const card=panel("Frecuencia histórica sobre una línea");
    const m=markets.find(x=>x[0]===key);
    const market=el("select","np-select");
    for(const [id,n] of markets)market.append(option(id,n));
    market.value=key;
    market.addEventListener("change",()=>{key=market.value;line=markets.find(x=>x[0]===key)[2];render();root.querySelector("#np-market").focus({preventScroll:true});});
    label(card,"np-market","Estadística",market);
    const grid=el("div","np-line-controls");
    const presets=el("div"),custom=el("div"),pick=el("select","np-select");
    for(let v=0.5;v<=m[3];v++)pick.append(option(v,display(v)));
    if(!Array.from(pick.options).some(o=>Number(o.value)===line))pick.append(option(line,display(line)+" · Personalizada"));
    pick.value=line;
    pick.addEventListener("change",()=>{line=Number(pick.value);render();root.querySelector("#np-presets").focus({preventScroll:true});});
    label(presets,"np-presets","Línea · Más de",pick);
    const form=el("form","np-custom"),input=el("input","np-select");input.value=display(line);input.inputMode="decimal";input.maxLength=8;
    const l=el("label","np-label","Escribir otra línea");l.htmlFor="np-line";input.id="np-line";custom.append(l,form);
    const submit=el("button","","Aplicar");submit.type="submit";form.append(input,submit);
    const error=el("p","np-error");error.setAttribute("role","alert");
    form.addEventListener("submit",e=>{
      e.preventDefault();const n=parseLine(input.value);
      if(n===null){error.textContent="Escribe una línea de 0 a 200, en pasos de 0,5.";input.setAttribute("aria-invalid","true");return;}
      line=n;render();root.querySelector("#np-line").focus({preventScroll:true});
    });
    grid.append(presets,custom);card.append(grid,error,note("Admite coma o punto: 19,5 o 19.5. Los empates en líneas enteras se muestran aparte."));
    const result=el("div","np-result");const [over,equal,under]=frequency(rows,key,line);
    result.append(el("h4","",`${person.name} · Más de ${display(line)} ${m[1].toLocaleLowerCase("es")}`),
      el("strong","",`${over} de ${rows.length}`),note(`Superó la línea · ${percent(over,rows.length)} del historial`),
      note(`${equal} igualaron · ${under} quedaron por debajo`));result.setAttribute("aria-live","polite");
    card.append(result,table(["Ventana","Superó","Igualó"],periods.map(([,n,count])=>{
      const sample=all.slice(-count),[h,t]=frequency(sample,key,line);return [n,`${h} / ${sample.length}`,t];
    })));
    const games=el("div","np-games");games.setAttribute("aria-label","Registro por aparición");
    for(const item of rows.slice(-10)){
      const value=amount(item,key),tile=el("div",`np-game ${value>line?"np-hit":value===line?"np-tie":""}`);
      const day=item.game[1]?.slice(5).split("-").reverse().join("/");
      tile.append(el("span","",`${day} · ${item.game[3]?"vs":"@"} ${item.game[2]}`),el("strong","",value),
        el("small","",value>line?"Superó":value===line?"Igualó":"Por debajo"));games.append(tile);
    }
    card.append(note("Últimas 10 apariciones de la ventana, de la más antigua a la más reciente."),games,
      note("Las combinaciones se calculan dentro de cada partido. La frecuencia histórica no es una probabilidad para hoy."));body.append(card);
  }
  render();
}
