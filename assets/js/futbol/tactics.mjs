const finite=(x,min=0,max=Infinity)=>typeof x==='number'&&Number.isFinite(x)&&x>=min&&x<=max;
const days=x=>Date.parse(x);
const metricBounds={open_xg:30,set_xg:30,corners:90,yellow_cards:50,fast_break_xg:30,wide_shots:100,ppda:300};
const specs=[
 ['open_xg','xG en juego abierto',2,true],['set_xg','xG a balón parado',2,true],
 ['corners','Córners',1,true],['yellow_cards','Amarillas',1,false],
 ['fast_break_xg','xG de contragolpe',2,true],['wide_shots','Tiros desde los carriles exteriores',1,true],
 ['ppda','Presión · pases rivales por acción defensiva',1,false]
];
const el=(tag,t,c)=>{const node=document.createElement(tag);if(t!==undefined)node.textContent=t;if(c)node.className=c;return node;};
const fmt=(n,d)=>new Intl.NumberFormat('es-VE',{maximumFractionDigits:d,minimumFractionDigits:d}).format(n);
const sidePairs=(row,team)=>row.home===team?['home','away']:['away','home'];
export function tacticalForm(history,tactical,code,game,size){
 const group=history?.source==='PitchAPI'?history.competitions?.[code]:null;
 const recent=tactical?.source==='PitchAPI'&&tactical.schema_version===1?tactical.competitions?.[code]:null;
 const matches=group?.events;
 const time=days(game.start);
 if(!matches||!Number.isFinite(time))return null;
 const h=group.teams?.[game.home.id],a=group.teams?.[game.away.id];
 if(!h||!a||h===a)return null;
 const checked=recent?.season===group.season&&recent.league_id===group.league_id?recent.events??{}:{};
 const eligible=Object.entries(matches).filter(([,r])=>days(r.start)<time).sort((a,b)=>days(b[1].start)-days(a[1].start)||a[0].localeCompare(b[0]));
 function team(id){
  const candidates=eligible.filter(([,r])=>r.home===id||r.away===id);
  const sample=size?candidates.slice(0,size):candidates;
  const stats=Object.fromEntries(Object.keys(metricBounds).map(k=>[k,{n:0,for:0,against:0}]));
  for(const [mid,r] of sample){
   const m=Object.hasOwn(checked,mid)?checked[mid]:null;
   if(r.status!=='verified'||!m||m.regulation!==true||m.home!==r.home||m.away!==r.away||days(m.start)!==days(r.start)||r.home===r.away)continue;
   const [us,them]=sidePairs(r,id);
   for(const [k,max] of Object.entries(metricBounds)){
    const x=m.metrics?.[us]?.[k],y=m.metrics?.[them]?.[k];
    if(!finite(x,0,max)||!finite(y,0,max))continue;
    stats[k].for+=x;stats[k].against+=y;stats[k].n++;
   }
  }
  for(const row of Object.values(stats)){row.for=row.n?row.for/row.n:null;row.against=row.n?row.against/row.n:null;}
  return {sample:sample.length,stats};
 }
 const meetings=eligible.flatMap(([,r])=>{
  if(r.status!=='verified'||!(r.home===h&&r.away===a||r.home===a&&r.away===h))return [];
  const [us,them]=sidePairs(r,h);
  const x=r.metrics?.[us]?.goals,y=r.metrics?.[them]?.goals;
  return Number.isInteger(x)&&Number.isInteger(y)&&x>=0&&y>=0?[{start:r.start,home:x,away:y}]:[];
 }).slice(0,5);
 return {home:team(h),away:team(a),meetings};
}
export function renderTactics(history,tactical,code,game,{size,onPeriod,pending}){
 const section=el('section',undefined,'ft-tactics');
 section.setAttribute('aria-label','Cruce táctico');
 const head=el('div',undefined,'ft-head');head.append(el('h3','Cruce táctico'));
 const filters=el('div',undefined,'tabs');filters.setAttribute('aria-label','Período del cruce táctico');
 for(const [n,label] of [[5,'Últimos 5'],[10,'Últimos 10'],[0,'Temporada']]){
  const b=el('button',label);b.type='button';b.setAttribute('aria-pressed',String(n===size));b.onclick=()=>onPeriod(n);filters.append(b);
 }
 head.append(filters);section.append(head);
 if(pending){section.append(el('p','Cargando la captura táctica…','muted'));return section;}
 const data=tacticalForm(history,tactical,code,game,size);
 const grid=el('div',undefined,'ft-grid');
 function tile(side,other){
  const card=el('div',undefined,'ft-card');
  card.append(el('small','ATAQUE CONTRA DEFENSA','ft-kicker'),el('h4',game[side].name+' vs. '+game[other].name));
  const us=data?.[side].stats.open_xg, them=data?.[other].stats.open_xg;
  const pairs=el('div',undefined,'ft-pair');
  for(const [label,value,n] of [['xG generado',us?.for,us?.n],['xG concedido por el rival',them?.against,them?.n]]){
   const cell=el('div');cell.append(el('small',label),el('strong',finite(value)?fmt(value,2):'Sin datos'),el('small',size?(n??0)+' de '+size+' partidos':(n??0)===1?'1 partido':(n??0)+' partidos'));
   pairs.append(cell);
  }
  card.append(pairs);return card;
 }
 grid.append(tile('home','away'),tile('away','home'));section.append(grid);
 const names=ther=>game[ther].shortName||game[ther].abbreviation||game[ther].name;
 for(const [title,ids] of [['Presión, bandas y contragolpe',['ppda','wide_shots','fast_break_xg']],['Balón parado y disciplina',['set_xg','corners','yellow_cards']]]){
  const block=el('div',undefined,'ft-card');block.append(el('h4',title));
  const list=el('dl',undefined,'ft-list');
  for(const [key,label,d,against] of specs.filter(x=>ids.includes(x[0]))){
   const line=el('div');line.append(el('dt',label));
   for(const side of ['home','away']){
    const v=data?.[side].stats[key];const valid=finite(v?.for)&&v.n>0;
    line.append(el('dd',names(side)+': '+(valid?fmt(v.for,d)+(against?' a favor · '+fmt(v.against,d)+' en contra':'')+' · '+v.n+' PJ':'Sin datos')));
   }
   list.append(line);
  }
  block.append(list);
  if(title==='Balón parado y disciplina')block.append(el('p','Árbitro del partido: Sin datos verificados.','muted'));
  section.append(block);
 }
 if(data?.meetings.length){
  const m=data.meetings[0];const date=new Intl.DateTimeFormat('es-VE',{timeZone:'America/Caracas',day:'2-digit',month:'short',year:'numeric'}).format(new Date(m.start));
  section.append(el('p','Cara a cara en esta competición: '+data.meetings.length+' PJ verificados esta temporada. Último: '+names('home')+' '+m.home+'–'+m.away+' '+names('away')+' ('+date+').','muted'));
 }
 if(data){
  const note=el('div',undefined,'ft-card');
  note.append(el('h4','Lectura del cruce'));
  for(const [side,other] of [['home','away'],['away','home']]){
   const f=data[side].stats.open_xg, a=data[other].stats.open_xg;
   const text=f.n>=3&&a.n>=3
     ? names(side)+' generó '+fmt(f.for,2)+' xG en juego abierto; '+names(other)+' concedió '+fmt(a.against,2)+'. Es un cruce de tendencias, no un pronóstico.'
     : 'Para '+names(side)+' todavía no hay tres partidos con datos de cada lado.';
   note.append(el('p',text));
  }
  section.append(note);
 }
 section.append(el('p','Promedios en tiempo reglamentario y anteriores al partido elegido. La captura prioriza los próximos cruces; el historial de temporada puede estar incompleto. Menos pases por acción indica mayor presión.','muted'));
 return section;
}
