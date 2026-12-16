import {gameLineup,sideStatus,formationRows,portraitUrl} from './lineups.mjs?v=b54354cc6a72';
const pics=/^https:\/\/cdn\.pitchapi\.dev\/images\/players\/[0-9a-f]{64}\.webp$/;
const fmt=(n,d=1)=>new Intl.NumberFormat('es-VE',{maximumFractionDigits:d,minimumFractionDigits:d}).format(n);
const ok=(x,a=0,b=Infinity)=>typeof x==='number'&&Number.isFinite(x)&&x>=a&&x<=b;
const sides=['home','away'];
const make=(tag,text,className)=>{const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(className)e.className=className;return e;};
const fields=[['xg','Goles esperados',2],['on_target','Tiros a puerta',2],['xag','xG de tiros asistidos',2],['passes','Pases clave',2]];
export function playerForm(history,snapshot,code,g,n){
 const l=history?.source==='PitchAPI'?history.competitions?.[code]:null;
 const p=snapshot?.source==='PitchAPI'&&snapshot.schema_version===1?snapshot.competitions?.[code]:null;
 const start=Date.parse(g?.start);
 if(!l?.events||!p||p.league_id!==l.league_id||p.season!==l.season||!Number.isFinite(start))return null;
 const times=Object.entries(l.events).filter(([_,r])=>Date.parse(r.start)<start).sort((a,b)=>Date.parse(b[1].start)-Date.parse(a[1].start)||a[0].localeCompare(b[0]));
 const out={};
 for(const side of sides){
  const club=l.teams?.[g[side].id], list=new Map();
  const candidates=club?times.filter(([_,r])=>r.home===club||r.away===club):[];
  const sample=n?candidates.slice(0,n):candidates;
  let available=0;
  for(const [mid,ref] of sample){
   const row=Object.hasOwn(p.events??{},mid)?p.events[mid]:null;
   if(ref.status!=='verified'||!row||row.home!==ref.home||row.away!==ref.away||Date.parse(row.start)!==Date.parse(ref.start))continue;
   available++;
   for(const [id,x] of Object.entries(row.players??{})){
    if(!/^p_[A-Za-z0-9]+$/.test(id)||x.team!==club||!ok(x.minutes,1,102)||typeof x.name!=='string'||!x.name)continue;
    if(!list.has(id))list.set(id,{id,side,name:x.name,photo:pics.test(x.photo??'')?x.photo:null,apps:0,minutes:0,keeper:x.keeper===true,stats:{},stop:{saves:0,faced:0,n:0}});
    const m=list.get(id);
    if(m.keeper!==(x.keeper===true))continue;
    m.apps++;m.minutes+=x.minutes;
    const totals=x.metrics??{};
    for(const [key,max] of Object.entries({xg:30,on_target:50,shots:70,xag:20,passes:100,goals:20,assists:20,saves:50,prevented:25})){
     const value=totals[key];
     if(!ok(value,key==='prevented'?-25:0,max))continue;
     const a=m.stats[key]??{sum:0,min:0,n:0};a.sum+=value;a.min+=x.minutes;a.n++;m.stats[key]=a;
    }
    if(ok(totals.faced,0,50)&&ok(totals.paired_saves,0,totals.faced)){m.stop.faced+=totals.faced;m.stop.saves+=totals.paired_saves;m.stop.n++;}
   }
  }
  out[side]={available,total:sample.length,players:[...list.values()].sort((a,b)=>b.minutes-a.minutes||a.name.localeCompare(b.name))};
 }
 return out;
}
// Jugadores clave: participación en gol esperada por 90 = xG/90 + xG asistido/90.
// Solo entran jugadores de campo con al menos 90 minutos con cada dato
// (xG y xG asistido presentes) (un dato ausente no se convierte en cero). Desempate:
// goles + asistencias de la muestra, luego minutos y nombre.
export const KEY_MIN_MINUTES=90;
export function keyPlayers(players,limit=5){
 const rate=(p,key)=>p.stats?.[key]?.min>=KEY_MIN_MINUTES?p.stats[key].sum*90/p.stats[key].min:null;
 return (players??[]).filter(p=>!p.keeper&&p.minutes>=KEY_MIN_MINUTES)
  .map(player=>{const xg90=rate(player,'xg'),xag90=rate(player,'xag');
   return xg90===null||xag90===null?null:{player,xg90,xag90,involvement90:xg90+xag90,
    goalInvolvements:(player.stats.goals?.sum??0)+(player.stats.assists?.sum??0)};})
  .filter(Boolean)
  .sort((a,b)=>b.involvement90-a.involvement90||b.goalInvolvements-a.goalInvolvements||
   b.player.minutes-a.player.minutes||a.player.name.localeCompare(b.player.name,'es'))
  .slice(0,limit);
}
// Portero a mostrar: si la alineación cargada trae un once verificable
// (confirmado o proyectado) con posiciones, el titular es el portero de ese
// once y se dice así, con su estado. Si no, es el de más minutos de la
// muestra y se etiqueta como probable, nunca como titular confirmado.
export function probableKeeper(players,lineupSide){
 const list=players??[];
 const status=sideStatus(lineupSide);
 if(status!=='missing'){
  const rows=formationRows(lineupSide);
  if(rows.length){
   const starter=rows[0][0];
   const player=list.find(p=>p.id===starter.id&&p.keeper)??null;
   return {kind:'lineup',status,starter,player};
  }
  const player=list.find(p=>p.keeper)??null;
  return {kind:player?'minutes':'none',player,lineupUnusable:true};
 }
 const player=list.find(p=>p.keeper)??null;
 return {kind:player?'minutes':'none',player};
}
function avatar(m){
 const frame=make('div',undefined,'fpl-avatar');frame.append(make('span',m.name.trim().split(/\s+/).slice(0,2).map(n=>n[0]).join('')));
 if(m.photo){const img=make('img');img.alt='';img.referrerPolicy='no-referrer';img.loading='lazy';img.src=m.photo;img.onerror=()=>img.remove();frame.append(img);}
 return frame;
}
function chip(label,active,on){const b=make('button',label);b.type='button';b.setAttribute('aria-pressed',String(active));b.onclick=on;return b;}
function tag(node,label,active,opts,on){node.setAttribute('aria-label',label);for(const [val,name] of opts)node.append(chip(name,active===val,()=>on(val)));return node;}
const samples=m=>m.apps+' PJ · '+m.minutes+' min';
const per90=(p,key,d=2)=>p.stats[key]?.min?fmt(p.stats[key].sum*90/p.stats[key].min,d):'Sin datos';
const total=(p,key)=>p.stats[key]?fmt(p.stats[key].sum,0):'Sin datos';
function cell(title,result,sample){
 const k=make('div',undefined,'fpl-metric');
 k.append(make('small',title),make('strong',result),make('small',sample));return k;
}
function keyList(game,form){
 const card=make('div',undefined,'fpl-card');
 card.append(make('h4','Jugadores clave'),
  make('p','Orden por participación en gol esperada por 90 min (xG + xG de tiros asistidos), con al menos '+KEY_MIN_MINUTES+' minutos con cada dato en la ventana elegida. Desempate: goles + asistencias y minutos. Si un equipo muestra menos de cinco, es porque no hay más jugadores que cumplan la muestra mínima.','muted'));
 const grid=make('div',undefined,'fpl-key-grid');
 for(const s of sides){
  const team=make('section',undefined,'fpl-key-team');
  team.setAttribute('aria-label','Jugadores clave de '+game[s].name);
  team.append(make('h5',game[s].name));
  const key=keyPlayers(form[s].players);
  if(!key.length){team.append(make('p','Sin jugadores con la muestra mínima en esta ventana.','muted'));grid.append(team);continue;}
  const list=make('ol',undefined,'fpl-key-list');
  for(const [i,{player:p,xg90,xag90,involvement90}] of key.entries()){
   const item=make('li',undefined,'fpl-key-player');
   const head=make('div',undefined,'fpl-name');
   const words=make('div');
   words.append(make('strong',(i+1)+'. '+p.name),make('p',samples(p),'muted'));
   const score=make('span',fmt(involvement90,2),'fpl-key-score');score.setAttribute('aria-label','Participación en gol esperada por 90 minutos: '+fmt(involvement90,2));score.title='xG + xG asistido por 90 min';
   head.append(avatar(p),words,score);
   const metrics=make('p',undefined,'fpl-key-metrics');
   metrics.textContent='xG/90 '+fmt(xg90,2)+' · xG asistido/90 '+fmt(xag90,2)+
    ' · Tiros a puerta/90 '+per90(p,'on_target')+' · Pases clave/90 '+per90(p,'passes')+
    ' · Goles '+total(p,'goals')+' · Asistencias '+total(p,'assists');
   item.append(head,metrics);list.append(item);
  }
  team.append(list);grid.append(team);
 }
 card.append(grid);
 return card;
}
export function renderPlayerForm(history,snapshot,code,game,{size,side,selected,pending,setSize,setSide,setSelected,lineups=null,lineupsPending=false,lineupsFailed=false}){
 const wrap=make('section',undefined,'fpl-block');wrap.setAttribute('aria-label','Jugadores y porteros');
 const top=make('div',undefined,'fpl-top');top.append(make('h3','Jugadores y porteros'),
 tag(make('div',undefined,'tabs fpl-range'),'Ventana',size,[[5,'Últimos 5'],[10,'Últimos 10'],[0,'Historial disponible']],setSize));
 wrap.append(top);
 if(pending){wrap.append(make('p','Cargando el historial de jugadores…','muted'));return wrap;}
 const form=playerForm(history,snapshot,code,game,size);
 if(!form||!sides.some(s=>form[s].available)){wrap.append(make('p','Sin datos verificados de jugadores para este cruce.','muted'));return wrap;}
 wrap.append(keyList(game,form));
 const card=make('div',undefined,'fpl-card');
 const heading=make('div',undefined,'fpl-top');heading.append(make('h4','Detalle por jugador'),
 tag(make('div',undefined,'tabs fpl-teams'),'Equipo',side,[['both','Ambos'],['home','Local'],['away','Visitante']],setSide));
 card.append(heading);
 const players=sides.flatMap(s=>side==='both'||side===s?form[s].players.filter(p=>!p.keeper):[]);
 // Pick the player with the most verified xG if none has been selected.
 const sorted=[...players].sort((a,b)=>(b.stats.xg?.sum??-1)-(a.stats.xg?.sum??-1)||b.minutes-a.minutes);
 const player=players.find(p=>p.id===selected)??sorted[0];
 if(player){
  const label=make('label','Elegir jugador','fpl-select');
  const select=make('select');for(const p of [...players].sort((a,b)=>a.name.localeCompare(b.name,'es'))){const o=make('option',p.name+' · '+game[p.side].name);o.value=p.id;o.selected=p.id===player.id;select.append(o);}
  select.onchange=()=>setSelected(select.value);label.append(select);card.append(label);
  const name=make('div',undefined,'fpl-name');const words=make('div');
  words.append(make('h4',player.name),make('p',game[player.side].name+' · '+samples(player),'muted'));
  name.append(avatar(player),words);card.append(name);
  const boxes=make('div',undefined,'fpl-metrics');
  for(const [field,title,d] of fields){const r=player.stats[field];boxes.append(cell(title,r?.min?fmt(r.sum*90/r.min,d):'Sin datos',r?.min?r.n+' PJ · por 90 min':'Sin muestra'));}
  card.append(boxes);
  const totals=make('div',undefined,'fpl-totals');
  for(const [k,name] of [['shots','Tiros totales'],['goals','Goles'],['assists','Asistencias']]){const r=player.stats[k];totals.append(make('span',name+': '+(r?fmt(r.sum,0)+' · '+r.n+' PJ':'Sin datos')));}
  card.append(totals);
 }else card.append(make('p','Sin jugadores con minutos verificados para este filtro.','muted'));
 wrap.append(card,make('h4','Porteros'));
 const lineup=gameLineup(lineups,code,game);
 const keepers=make('div',undefined,'fpl-keepers');
 for(const s of sides){
  const pick=probableKeeper(form[s].players,lineup?.[s]);
  const block=make('div',undefined,'fpl-card fpl-keeper');
  if(pick.kind==='none'){block.append(make('strong',game[s].name),make('p','Sin datos de porteros','muted'));keepers.append(block);continue;}
  const k=pick.player;
  const shown=k??{name:pick.starter.name,photo:portraitUrl(lineups?.portraits,pick.starter)};
  const name=make('div',undefined,'fpl-name');const words=make('div');
  words.append(make('h4',shown.name),make('p',game[s].name+(k?' · '+samples(k):''),'muted'));
  name.append(avatar(shown),words);block.append(name);
  if(pick.kind==='lineup'){
   const state=pick.status==='confirmed'?'Confirmado':'Proyectado (no confirmado)';
   block.append(make('p','Titular según alineación cargada · '+state,'fpl-keeper-tag fpl-keeper-'+pick.status));
   if(lineup?.phase==='post')block.append(make('p','Once del partido jugado. No es una captura previa al inicio.','muted'));
  }else{
   block.append(make('p','Probable por minutos recientes, no confirmado','fpl-keeper-tag fpl-keeper-probable'));
   block.append(make('p',pick.lineupUnusable
    ?'Hay un once cargado, pero sin posiciones verificables para identificar al portero; se muestra el de más minutos de la muestra.'
    :lineupsPending?'Cargando las alineaciones; mientras tanto se muestra el portero con más minutos de la muestra.'
    :lineupsFailed?'No se pudo cargar la captura de alineaciones; se muestra el portero con más minutos de la muestra.'
    :'No hay un once cargado verificable para este partido; se muestra el portero con más minutos de la muestra.','muted'));
  }
  if(!k){block.append(make('p','Sin muestra de este portero en la ventana elegida.','muted'));keepers.append(block);continue;}
  const st=k.stop;const grid=make('div',undefined,'fpl-metrics');
  grid.append(cell('Tiros al arco',st.n?fmt(st.faced,0):'Sin datos',st.n+' PJ'),
   cell('Paradas',k.stats.saves?fmt(k.stats.saves.sum,0):'Sin datos',(k.stats.saves?.n??0)+' PJ'),
   cell('% de paradas',st.faced>0?fmt(100*st.saves/st.faced,0)+' %':'Sin datos',st.n+' PJ'));
  block.append(grid);
  const prevented=k.stats.prevented;
  block.append(make('p','Goles evitados: '+(prevented?(prevented.sum>0?'+':'')+fmt(prevented.sum,2)+' · '+prevented.n+' PJ':'Sin datos')));
  keepers.append(block);
 }
 wrap.append(keepers,make('p','El portero solo se marca titular cuando la alineación cargada trae su once (confirmado o proyectado, según la fuente); en los demás casos es el probable por minutos recientes, no un titular confirmado. Los números usan solo partidos previos y pueden cubrir menos que el período elegido.','muted'));
 const c=sides.map(s=>game[s].name+': '+form[s].available+' de '+(size||form[s].total)+' partidos con historial').join(' · ');
 wrap.append(make('p',c,'muted'));
 return wrap;
}
