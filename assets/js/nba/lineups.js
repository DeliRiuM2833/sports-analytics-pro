import {el, when} from "./shared.js?v=36b99051013f";

const states={
  confirmed:"Confirmado · 2 de 3 o más",one_source:"Una fuente · Sin confirmar",
  projected:"Proyectado · Sin confirmar",disputed:"En revisión · Fuentes en desacuerdo",
  pending:"Pendiente de verificación"
};
const sourceLabels={explicit:"Cinco titulares publicados",projected:"Proyección",pending:"Sin quinteto verificable"};
const sources=[
  ["NBA", "www.nba.com", "cdn.nba.com"],
  ["ESPN", "site.api.espn.com"],
  ["RotoWire", "www.rotowire.com"]
];
function renderTeam(side,game,row){
  const data=row[side], box=el("article","nba-panel");
  const title=el("h3","",game[side+"Team"].name);
  box.append(title,el("p",data.state==="confirmed"?"":"nba-warn",states[data.state]||states.pending));
  if(Array.isArray(data.players)&&data.players.length===5){
    const list=el("ol");for(const n of data.players)list.append(el("li","",n));box.append(list);
  }
  if(data.state==="disputed")box.append(el("p","nba-note","Puede haber un cambio de última hora o un titular listado como baja oficial."));
  if(data.state==="confirmed")box.append(el("p","nba-note","Coinciden: "+data.agreement.join(" y ")));
  const detail=el("details","nba-sources");
  detail.append(el("summary","","Fuentes del quinteto"));
  for(const [name,...hosts] of sources){
    const item=data.sources?.[name];const p=el("p","nba-note",name+": "+(sourceLabels[item?.state]||sourceLabels.pending));
    try{
      const u=new URL(item.url);
      if(u.protocol==="https:"&&hosts.includes(u.hostname)){
        const a=el("a","nba-source-link","Ver fuente");a.href=u.href;a.target="_blank";a.rel="noopener noreferrer";
        p.append(" · ",a);
      }
    }catch{}
    detail.append(p);
  }
  box.append(detail);
  return box;
}
export async function loadLineups(root,game,date){
  if(!root)return;
  root.hidden=false;
  const title=el("h2","","Alineaciones, bajas y rotaciones");
  const sub=el("p","nba-note","Quintetos titulares · Las bajas oficiales siguen en Disponibilidad.");
  root.replaceChildren(title,sub,el("p","nba-note","Consultando quintetos…"));
  try{
    const r=await fetch("data/nba/lineups.json",{cache:"no-store",signal:AbortSignal.timeout(7000)});
    if(!r.ok)throw Error();
    const d=await r.json(), row=d.games?.[game.id];
    if(d.schema_version!==1||d.date!==date||row?.cutoff!==game.startTimeUTC||row.pregame!==true||
        row.away?.team_id!==game.awayTeam.id||row.home?.team_id!==game.homeTeam.id)throw Error();
    const checked=Date.parse(row.checked_at),cutoff=Date.parse(row.cutoff);
    if(!Number.isFinite(checked)||!Number.isFinite(cutoff)||checked>=cutoff)throw Error();
    if(Date.now()<cutoff && Date.now()-checked>45*60000){
      root.replaceChildren(title,sub,el("p","nba-warn","La última consulta no está al día. Quinteto pendiente de revalidación."));return;
    }
    const cols=el("div","nba-cols");
    for(const s of ["away","home"])cols.append(renderTeam(s,game,row));
    root.replaceChildren(title,sub,cols,el("p","nba-note","Última consulta prepartido: "+when(row.checked_at)+" · Caracas."));
  }catch{root.replaceChildren(title,sub,el("p","nba-warn","Aún no hay quinteto prepartido verificable para este encuentro."));}
}
