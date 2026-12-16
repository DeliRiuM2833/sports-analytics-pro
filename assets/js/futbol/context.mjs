import { renderLineups } from "./lineups.mjs?v=7a61f4b20a98";
import { renderTactics } from "./tactics.mjs?v=7a61f4b20a98";
import { renderForecasts } from "./forecasts.mjs?v=7a61f4b20a98";
import { renderDecisions } from "./decisions.mjs?v=7a61f4b20a98";
import { renderPlayerForm } from "./player-form.mjs?v=7a61f4b20a98";
import savedCrests from "./crests.mjs?v=7a61f4b20a98";
import { renderPerformance } from "./performance.mjs?v=7a61f4b20a98";
import { initDataHealth } from "./data-health.mjs?v=7a61f4b20a98";
const competitions = [
  ['eng.1','Premier League'],['esp.1','LaLiga'],['ita.1','Serie A'],
  ['ger.1','Bundesliga'],['fra.1','Ligue 1'],['uefa.champions','Champions League'],
  ['uefa.europa','Europa League'],['uefa.europa.conf','Conference League'],['usa.1','MLS'],
];
const zone = 'America/Caracas';
const iso = new Intl.DateTimeFormat('en-CA',{timeZone:zone,year:'numeric',month:'2-digit',day:'2-digit'});
const dateText = new Intl.DateTimeFormat('es-VE',{timeZone:zone,weekday:'short',day:'numeric',month:'short'});
const clock = new Intl.DateTimeFormat('es-VE',{timeZone:zone,hour:'numeric',minute:'2-digit',hour12:true});
export const localDay = x => iso.format(new Date(x));
const dayLabel = day => dateText.format(new Date(day+'T12:00:00Z'));
const dayDiff = (from,to) => (Date.parse(to)-Date.parse(from))/86400000;
const valid = game => game && !game.dateTBD && Number.isFinite(Date.parse(game.start));
const before = (a,b) => Date.parse(a.start)<Date.parse(b.start);
const scores = game => Number.isInteger(game.home.score)&&Number.isInteger(game.away.score);
export function teamForm(data, game, id, side, n, code) {
 const all=new Map();
 for(const [key,group] of Object.entries(data.competitions)) for(const prev of group.games) {
   if(valid(prev)&&prev.complete&&scores(prev)&&before(prev,game)&&(prev.home.id===id||prev.away.id===id)) {
     if(!all.has(prev.id)||key===code) all.set(prev.id,{prev,key});
   }
 }
 const recent=[...all.values()].sort((a,b)=>Date.parse(b.prev.start)-Date.parse(a.prev.start));
 const inLeague=recent.filter(x=>x.key===code);
 function outcome(g) {
   const diff=(g.home.id===id?1:-1)*(g.home.score-g.away.score);
   return diff>0?'V':diff<0?'D':'E';
 }
 const split=inLeague.filter(x=>!x.prev.neutral&&x.prev[side].id===id).map(x=>outcome(x.prev));
 const date=localDay(game.start);
 // Detalle de la forma con marcador y rival, del más reciente al más
 // antiguo. El marcador va con los goles del equipo primero.
 const recentDetail=inLeague.slice(0,n).map(({prev})=>{
   const own=prev.home.id===id?'home':'away', other=own==='home'?'away':'home';
   return {result:outcome(prev),opponent:prev[other].name||'Rival no disponible',
     scoreFor:prev[own].score,scoreAgainst:prev[other].score,
     venue:prev.neutral?'sede neutral':own==='home'?'local':'visitante',
     start:prev.start};
 });
 return {last:recentDetail.map(x=>x.result),recent:recentDetail,split,
   rest:recent.length?Math.max(0,dayDiff(localDay(recent[0].prev.start),date)-1):null,
   load:recent.filter(x=>dayDiff(localDay(x.prev.start),date)<7).length+1};
}
const phases=[
 [/league phase/i,'Fase de liga'],[/western conference.*semifinals/i,'Oeste · Semifinales'],
 [/eastern conference.*semifinals/i,'Este · Semifinales'],
 [/western conference.*final/i,'Oeste · Final'],[/eastern conference.*final/i,'Este · Final'],
 [/quarterfinal/i,'Cuartos de final'],[/semifinal/i,'Semifinal'],[/round of 16/i,'Octavos de final'],
 [/first leg/i,'Ida'],[/second leg/i,'Vuelta'],[/regular season/i,'Temporada regular'],
];
function phaseOf(game,code) {
 const note=[game.phase,...game.notes].join(' · ');
 const p=phases.find(([re])=>re.test(note));
 const leg=/second leg/i.test(note)?'Vuelta':/first leg/i.test(note)?'Ida':'';
 return p?[...new Set([p[1],leg].filter(Boolean))].join(' · '):
   game.phase || (code.startsWith('uefa.')||code==='usa.1'?'Fase sin confirmar':'Liga regular');
}
const crestAllowed = /^https:\/\/a\.espncdn\.com\/i\/teamlogos\/soccer\/500\/[0-9]+\.png$/;
const el = (tag,text,cls) => {
 const node=document.createElement(tag);
 if(text!==undefined) node.textContent=text;
 if(cls) node.className=cls;
 return node;
};
const byId = id => document.getElementById(id);
function crest(t, small=false) {
 const b=el('span',undefined,small?'crest small':'crest');
 b.setAttribute('aria-hidden','true');
 b.append(el('span',t.abbr||t.name.slice(0,3).toUpperCase()));
 if(Object.hasOwn(savedCrests,t.id)||crestAllowed.test(t.crest||'')) {
   const img=el('img');img.alt='';img.decoding='async';
   img.addEventListener('error',()=>img.remove(),{once:true});img.src=savedCrests[t.id]??t.crest;b.append(img);
 }
 return b;
}
function button(label,fn,selected) {
 const b=el('button',label);b.type='button';b.addEventListener('click',fn);
 if(selected!==undefined)b.setAttribute('aria-pressed',String(selected));
 return b;
}
function status(game) {
 if(game.state==='cancelled')return 'Reprogramado o cancelado';
 if(game.complete)return 'Finalizado';
 if(game.state==='in')return 'En juego al guardar';
 return game.timeValid?clock.format(new Date(game.start)):'Hora por confirmar';
}
function tagFor(team,standings) {
 const group=standings.find(g=>g.rows.some(r=>r.id===team.id));
 const row=group?.rows.find(r=>r.id===team.id);
 return row&&Number.isFinite(row.points)?row.rank+'.º · '+row.points+' pts':'';
}
const standingsColumns=[
 ['Equipo','Equipo'],['PJ','Partidos jugados'],['G','Ganados'],['E','Empatados'],
 ['P','Perdidos'],['GF','Goles a favor'],['GC','Goles en contra'],
 ['DG','Diferencia de goles'],['Pts','Puntos'],
];
export function table(groups) {
 const div=el('div',undefined,'table-scroll');
 if(!groups.length)div.append(el('p','Clasificación no disponible para esta captura.','muted'));
 for(const g of groups) {
   const tbl=el('table'); const caption=el('caption',g.name);
   const head=el('thead'), hr=el('tr'), body=el('tbody');
   for(const [short,full] of standingsColumns){
     const th=el('th');th.scope='col';
     if(short===full)th.textContent=short;
     else{const abbr=el('abbr',short);abbr.title=full;th.append(abbr);}
     hr.append(th);
   }
   head.append(hr);tbl.append(caption,head,body);
   for(const r of g.rows) {
     const tr=el('tr'),name=el('td');
     name.append(crest(r,true),document.createTextNode(r.rank+'. '+r.name));
     const gd=Number.isFinite(r.gd)&&r.gd>0?'+'+r.gd:r.gd;
     // Capturas anteriores a este cambio no traen G/E/P ni GF/GC: se
     // muestran como «—» hasta la próxima actualización, sin inventarlos.
     tr.append(name,...[r.played,r.won,r.drawn,r.lost,r.gf,r.ga,gd,r.points]
       .map(v=>el('td',String(v??'—'))));body.append(tr);
   }
   div.append(tbl);
 } return div;
}
export function card(data,game,side,code,n) {
 const team = game[side], f = teamForm(data,game,team.id,side,n,code);
 const a=el('article',undefined,'card');
 a.append(el('h3',team.name),el('p',f.rest===null?'Descanso no disponible':f.rest+(f.rest===1?' día':' días')+' sin jugar en los registros disponibles','muted'));
 const tokens=el('div',undefined,'tokens');tokens.setAttribute('aria-label','Resultados del más reciente al más antiguo');
 for(const v of f.last)tokens.append(el('b',v,v));
 a.append(tokens);
 if(f.recent.length){
   const list=el('ul',undefined,'form-list');
   list.setAttribute('aria-label','Últimos resultados con marcador y rival, del más reciente al más antiguo');
   for(const r of f.recent){
     const item=el('li');
     item.append(el('b',r.result,r.result),
       el('span',r.scoreFor+'–'+r.scoreAgainst+' vs. '+r.opponent+' · '+r.venue+' · '+dayLabel(localDay(r.start))));
     list.append(item);
   }
   a.append(list);
 }
 a.append(el('p',f.last.length?f.last.length+' de '+n+' partidos en esta competición':'No hay partidos previos en esta captura','muted'));
 const counts=['V','E','D'].map(x=>f.split.filter(y=>x===y).length+' '+x);
 a.append(el('p',(side==='home'?'Como local: ':'Como visitante: ')+(f.split.length?counts.join(' · ')+' ('+f.split.length+' PJ)':'—')),
          el('p','Carga en 7 días: '+f.load+(f.load===1?' partido registrado, este encuentro.':' partidos registrados, incluido este.'),'muted'));
 return a;
}
function init(data) {
 let code='eng.1', day='', picked='', tab=5, activeSection="context", period=5, split=false;
 let performance=null, performancePending=false, performanceFailed=false;
 function ensurePerformance(){
   if(performance||performancePending||performanceFailed)return;
   performancePending=true;
   const read=path=>fetch(path,{cache:'no-store'}).then(r=>{if(!r.ok)throw new Error();return r.json()});
   Promise.all([read('data/futbol/performance.json'),read('data/futbol/xg.json').catch(()=>null),read('data/futbol/history.json').catch(()=>null)])
   .then(([d,xg,history])=>{
     if(d.schema_version!==1||!d.competitions||!Number.isFinite(Date.parse(d.updated_at)))throw new Error();
     const valid=data=>data?.schema_version===1&&data.source==='PitchAPI'&&Number.isFinite(Date.parse(data.updated_at));
     performance={...d,xg:valid(xg)?xg:null,history:valid(history)?history:null};
   })
   .catch(()=>{performanceFailed=true}).finally(()=>{performancePending=false;if(activeSection==="performance")render()});
 }
 let forecastData=null, forecastPending=false, forecastTried=false;
 function ensureForecasts(){
   if(forecastPending||forecastTried)return;
   forecastPending=true;
   fetch('data/futbol/forecasts.json',{cache:'no-store'})
    .then(r=>{if(!r.ok)throw new Error();return r.json();})
    .then(doc=>{if(doc?.schema_version!==1||doc.source!=='model'||!doc.forecasts||typeof doc.forecasts!=='object'||Array.isArray(doc.forecasts))throw new Error();forecastData=doc;})
    .catch(()=>{})
    .finally(()=>{forecastPending=false;forecastTried=!!forecastData;if(['forecasts','decisions'].includes(activeSection))render();});
 }
 let players=null, loadingPlayers=false, playersTried=false, playerWindow=5, playerSide='both', playerPicked='';
 function ensurePlayers(){
   if(playersTried||loadingPlayers)return;
   loadingPlayers=true;
   const read=path=>fetch(path,{cache:'no-store'}).then(r=>{if(!r.ok)throw new Error();return r.json()}).catch(()=>null);
   Promise.all([read('data/futbol/history.json'),read('data/futbol/player-form.json')])
    .then(([history,snapshot])=>{players={history,snapshot};})
    .finally(()=>{loadingPlayers=false;playersTried=true;if(activeSection==='players')render();});
 }
 let tacticalData=null, tacticalPending=false, tacticalLoaded=false, tacticalPeriod=5;
 function ensureTactics(){
   if(tacticalLoaded||tacticalPending)return;
   tacticalPending=true;
   const read=path=>fetch(path,{cache:'no-store'}).then(r=>{if(!r.ok)throw new Error();return r.json()}).catch(()=>null);
   Promise.all([read('data/futbol/history.json'),read('data/futbol/tactics.json')])
    .then(([history,tactical])=>{tacticalData={history,tactical};})
    .finally(()=>{tacticalPending=false;tacticalLoaded=true;if(activeSection==='tactics')render();});
 }
 let lineupData=null, lineupPending=false, lineupFailed=false;
 function ensureLineups(){
   if(lineupData||lineupPending)return;
   lineupPending=true;lineupFailed=false;
   fetch('data/futbol/lineups.json',{cache:'no-store'})
     .then(r=>{if(!r.ok)throw new Error();return r.json()})
     .then(d=>{if(d.schema_version!==1||d.source!=='PitchAPI'||!d.competitions)throw new Error();lineupData=d})
     .catch(()=>{lineupFailed=true})
     .finally(()=>{lineupPending=false;if(activeSection==='lineups'||activeSection==='players')render()});
 }
 const comp=byId('competitions'), state=byId('data-state'), match=byId('match');
 const prev=byId('prev'), next=byId('next');
 byId('updated').textContent='Fuente: ESPN · Captura '+dayLabel(localDay(data.updated_at))+' '+clock.format(new Date(data.updated_at));
 function render() {
   comp.replaceChildren(...competitions.map(([key,name])=>button(name,()=>{code=key;day='';picked='';tab=5;render();comp.querySelector('[aria-pressed=true]')?.focus()},key===code)));
   const group=data.competitions[code], games=(group?.games??[]).filter(valid);
   const days=[...new Set(games.map(g=>localDay(g.start)))].sort();
   if(!days.includes(day)) day=days.find(d=>d>=data.date)??days.at(-1)??'';
   const index=days.indexOf(day);
   state.textContent=group?.source_ok
     ? (group.failed_days.length?'Captura parcial: faltan algunas fechas. ':'')+(Date.now()-Date.parse(data.updated_at)>30*3600000?'Se conserva la última actualización disponible. ':'')+'La forma y la carga reflejan solo partidos guardados.'
     : 'Competición incluida en el selector. Todavía no hay datos guardados.';
   byId('date').textContent=day?dayLabel(day):'Sin fechas cargadas';
   prev.disabled=index<=0;next.disabled=index<0||index>=days.length-1;
   prev.onclick=()=>{day=days[index-1];render();if(prev.disabled)next.focus();};
   next.onclick=()=>{day=days[index+1];render();if(next.disabled)prev.focus();};
   const onDay=games.filter(g=>localDay(g.start)===day);
   const current=onDay.find(g=>g.id===picked)??onDay[0];
   picked=current?.id??'';
   const list=byId('games');
   list.replaceChildren(...onDay.map(g=>{
     const b=button(undefined,()=>{picked=g.id;tab=5;render();list.querySelector('[aria-pressed=true]')?.focus();},picked===g.id);
     b.className='game';
     const icons=el('span',undefined,'pair');icons.append(crest(g.home,true),crest(g.away,true));
     const title=el('span');title.append(el('small',status(g)),el('strong',g.home.name+' vs. '+g.away.name),el('small',g.venue||'Sede por confirmar'));
     b.append(icons,title);return b;
   }));
   match.replaceChildren();
   if(!current){match.append(el('p','No hay partidos disponibles en esta captura.','muted'));return;}
   const g=current;
   const hero=el('div',undefined,'hero');
   const middle=el('div',undefined,'score');
   middle.append(el('span',scores(g)?g.home.score+' : '+g.away.score:status(g)));
   if(scores(g))middle.append(el('small',status(g)));
   function team(side) {
     const node=el('div',undefined,'team '+side), text=el('div');
     text.append(el('strong',g[side].name),el('div',(side==='home'?'Local':'Visitante')+(g.neutral?' nominal · sede neutral':''),'muted'));
     const rank=tagFor(g[side],group.standings);
     if(rank)text.append(el('div',rank+' · tabla de la captura','muted'));
     node.append(crest(g[side]),text);return node;
   }
   hero.append(team('home'),middle,team('away'));
   match.append(el('p',phaseOf(g,code)+(g.venue?' · '+g.venue:''),'muted'),hero);
   if(g.home.aggregate!==null&&g.away.aggregate!==null)match.append(el('p','Global según la fuente: '+g.home.aggregate+'–'+g.away.aggregate));
   const subnav=el('nav',undefined,'fp-nav');
   subnav.setAttribute('aria-label','Secciones del partido');
   for(const [on,label] of [['context','Contexto y calendario'],['performance','Rendimiento de equipos'],['lineups','Alineaciones y bajas'],['tactics','Cruce táctico'],['players','Jugadores y porteros'],['forecasts','Pronósticos'],['decisions','Centro de decisiones']]){
     subnav.append(button(label,()=>{activeSection=on;if(on==='performance')ensurePerformance();if(on==='lineups')ensureLineups();if(on==='tactics')ensureTactics();if(on==='players'){ensurePlayers();ensureLineups();}if(on==='forecasts'||on==='decisions')ensureForecasts();render();match.querySelector('.fp-nav [aria-pressed=true]')?.focus()},activeSection===on));
   }
   match.append(subnav);
   if(activeSection==='lineups'){
     match.append(renderLineups(lineupData,code,g,{pending:lineupPending,failed:lineupFailed}));
     return;
   }
   if(activeSection==='players'){
     match.append(renderPlayerForm(players?.history,players?.snapshot,code,g,{
       size:playerWindow,side:playerSide,selected:playerPicked,pending:loadingPlayers,
       lineups:lineupData,lineupsPending:lineupPending,lineupsFailed:lineupFailed,
       setSize:n=>{playerWindow=n;render();match.querySelector('.fpl-range [aria-pressed=true]')?.focus()},
       setSide:s=>{playerSide=s;playerPicked='';render();match.querySelector('.fpl-teams [aria-pressed=true]')?.focus()},
       setSelected:p=>{playerPicked=p;render();match.querySelector('.fpl-select select')?.focus()}
     }));
     return;
   }
   if(activeSection==='decisions'){
     match.append(renderDecisions(forecastData,code,g,{pending:forecastPending,crest}));
     return;
   }
   if(activeSection==='forecasts'){
     match.append(renderForecasts(forecastData,code,g,{pending:forecastPending}));
     return;
   }
   if(activeSection==='tactics'){
     match.append(renderTactics(tacticalData?.history,tacticalData?.tactical,code,g,{
       size:tacticalPeriod,pending:tacticalPending,onPeriod:n=>{tacticalPeriod=n;render();match.querySelector('.ft-head [aria-pressed=true]')?.focus();}
     }));
     return;
   }
   if(activeSection==='performance'){
     const set=(change,n)=>{change(n);render();match.querySelectorAll('.fp-controls [aria-pressed=true]')[n===true||n===false?1:0]?.focus()};
     match.append(renderPerformance(data,performance,code,g,{
       windowSize:period,split,onPeriod:n=>set(v=>{period=v},n),onSplit:n=>set(v=>{split=v},n),
       pending:performancePending,failed:performanceFailed
     }));
     return;
   }
   const head=el('div',undefined,'formhead'), tabs=el('div',undefined,'tabs');
   tabs.setAttribute('aria-label','Vistas del partido');
   for(const [id,label] of [[5,'Últimos 5'],[10,'Últimos 10'],['table','Tabla']])tabs.append(button(label,()=>{tab=id;render();match.querySelector('.tabs [aria-pressed=true]')?.focus()},id===tab));
   head.append(el('h3',tab==='table'?'Clasificación de la captura':'Forma y carga'),tabs);
   match.append(head);
   if(tab==='table'){match.append(table(group.standings));return;}
   const forms=el('div',undefined,'forms');
   forms.append(card(data,g,'home',code,tab),card(data,g,'away',code,tab));
   match.append(forms,el('p','V: victoria · E: empate · D: derrota. El marcador lleva los goles del equipo primero. Viajes: todavía no disponibles.','muted'));
 }
 render();
}
if(typeof document!=='undefined'){
 initDataHealth(byId('futbol-health'));
 fetch('data/futbol/context.json',{cache:'no-store'})
 .then(r=>{if(!r.ok)throw new Error('snapshot');return r.json()})
 .then(d=>{if(d.schema_version!==1||!d.competitions)throw new Error('schema');init(d)})
 .catch(()=>{byId('data-state').textContent='No se pudo cargar la captura de fútbol.'});
}
