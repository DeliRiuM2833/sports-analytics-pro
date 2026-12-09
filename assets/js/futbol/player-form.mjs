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
function avatar(m){
 const frame=make('div',undefined,'fpl-avatar');frame.append(make('span',m.name.trim().split(/\s+/).slice(0,2).map(n=>n[0]).join('')));
 if(m.photo){const img=make('img');img.alt='';img.referrerPolicy='no-referrer';img.loading='lazy';img.src=m.photo;img.onerror=()=>img.remove();frame.append(img);}
 return frame;
}
function chip(label,active,on){const b=make('button',label);b.type='button';b.setAttribute('aria-pressed',String(active));b.onclick=on;return b;}
function tag(node,label,active,opts,on){node.setAttribute('aria-label',label);for(const [val,name] of opts)node.append(chip(name,active===val,()=>on(val)));return node;}
const samples=m=>m.apps+' PJ · '+m.minutes+' min';
function cell(title,result,sample){
 const k=make('div',undefined,'fpl-metric');
 k.append(make('small',title),make('strong',result),make('small',sample));return k;
}
export function renderPlayerForm(history,snapshot,code,game,{size,side,selected,pending,setSize,setSide,setSelected}){
 const wrap=make('section',undefined,'fpl-block');wrap.setAttribute('aria-label','Jugadores y porteros');
 const top=make('div',undefined,'fpl-top');top.append(make('h3','Jugadores y porteros'),
 tag(make('div',undefined,'tabs fpl-range'),'Ventana',size,[[5,'Últimos 5'],[10,'Últimos 10'],[0,'Historial disponible']],setSize));
 wrap.append(top);
 if(pending){wrap.append(make('p','Cargando el historial de jugadores…','muted'));return wrap;}
 const form=playerForm(history,snapshot,code,game,size);
 if(!form||!sides.some(s=>form[s].available)){wrap.append(make('p','Sin datos verificados de jugadores para este cruce.','muted'));return wrap;}
 const card=make('div',undefined,'fpl-card');
 const heading=make('div',undefined,'fpl-top');heading.append(make('h4','Jugadores de campo'),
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
 const keepers=make('div',undefined,'fpl-keepers');
 for(const s of sides){
  const k=form[s].players.find(x=>x.keeper);const block=make('div',undefined,'fpl-card fpl-keeper');
  if(!k){block.append(make('strong',game[s].name),make('p','Sin datos de porteros','muted'));keepers.append(block);continue;}
  const name=make('div',undefined,'fpl-name');const words=make('div');words.append(make('h4',k.name),make('p',game[s].name+' · '+samples(k),'muted'));name.append(avatar(k),words);block.append(name);
  const st=k.stop;const grid=make('div',undefined,'fpl-metrics');
  grid.append(cell('Tiros al arco',st.n?fmt(st.faced,0):'Sin datos',st.n+' PJ'),
   cell('Paradas',k.stats.saves?fmt(k.stats.saves.sum,0):'Sin datos',(k.stats.saves?.n??0)+' PJ'),
   cell('% de paradas',st.faced>0?fmt(100*st.saves/st.faced,0)+' %':'Sin datos',st.n+' PJ'));
  block.append(grid);
  const prevented=k.stats.prevented;
  block.append(make('p','Goles evitados: '+(prevented?(prevented.sum>0?'+':'')+fmt(prevented.sum,2)+' · '+prevented.n+' PJ':'Sin datos')));
  keepers.append(block);
 }
 wrap.append(keepers,make('p','Porteros con más minutos de la muestra, no titulares confirmados. Los números usan solo partidos previos y pueden cubrir menos que el período elegido.','muted'));
 const c=sides.map(s=>game[s].name+': '+form[s].available+' de '+(size||form[s].total)+' partidos con historial').join(' · ');
 wrap.append(make('p',c,'muted'));
 return wrap;
}
