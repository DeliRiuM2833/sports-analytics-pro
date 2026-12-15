const finite=(x,min=0,max=Infinity)=>typeof x==='number'&&Number.isFinite(x)&&x>=min&&x<=max;
const days=x=>Date.parse(x);
const metricBounds={open_xg:30,set_xg:30,corners:90,yellow_cards:50,fast_break_xg:30,wide_shots:100,ppda:300,possession:100,passes:2000,accurate_passes:2000,fouls:60,red_cards:10};
const specs=[
 ['open_xg','xG en juego abierto',2,true],['set_xg','xG a balón parado',2,true],
 ['corners','Córners',1,true],['yellow_cards','Amarillas',1,false],
 ['fast_break_xg','xG de contragolpe',2,true],['wide_shots','Tiros desde las bandas',1,true],
 ['ppda','Presión (PPDA)',1,false],
 ['possession','Posesión %',1,false],['passes','Pases',0,true],
 ['accurate_passes','Pases precisos',0,true],['fouls','Faltas',1,false],
 ['red_cards','Rojas',2,false]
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
 const details=el('div',undefined,'ft-detail-grid');
 function compare(title,ids){
  const block=el('section',undefined,'ft-card ft-compare');
  block.append(el('h4',title));
  const table=el('table',undefined,'ft-table');table.setAttribute('aria-label',title);
  const column=(tag,label,scope,cls)=>{const h=el(tag,label,cls);if(scope)h.scope=scope;return h;};
  const header=el('tr');header.append(column('th','Métrica','col','ft-sr'));
  for(const side of ['home','away'])header.append(column('th',names(side),'col','ft-team ft-'+side));
  const thead=el('thead');thead.append(header);table.append(thead);
  const tbody=el('tbody');
  for(const id of ids){
   const [key,label,d,against]=specs.find(x=>x[0]===id);
   const row=el('tr');row.append(column('th',label,'row'));
   for(const side of ['home','away']){
    const v=data?.[side].stats[key], td=el('td');
    if(!finite(v?.for)||!v.n){td.append(el('small','Sin datos','ft-sample'));}
    else{
     const numbers=el('div',undefined,'ft-values');
     for(const [n,tag] of against?[[v.for,'A favor'],[v.against,'En contra']]:[[v.for,key==='ppda'?'Pases por acción':key==='possession'?'% del balón':'Por partido']]){
      const pair=el('span');pair.append(el('strong',fmt(n,d)),el('small',tag));numbers.append(pair);
     }
     td.append(numbers,el('small',v.n+' PJ','ft-sample'));
    }
    row.append(td);
   }
   tbody.append(row);
  }
  table.append(tbody);block.append(table);
  if(ids.includes('ppda'))block.append(el('p','Menos pases por acción defensiva indica más presión.','ft-foot'));
  return block;
 }
 details.append(compare('Presión, bandas y contragolpe',['fast_break_xg','wide_shots','ppda']),compare('Posesión y pases',['possession','passes','accurate_passes']),compare('Balón parado y disciplina',['set_xg','corners','yellow_cards','red_cards','fouls']));
 section.append(details);
 if(data?.meetings.length){
  const m=data.meetings[0];const date=new Intl.DateTimeFormat('es-VE',{timeZone:'America/Caracas',day:'2-digit',month:'short',year:'numeric'}).format(new Date(m.start));
  section.append(el('p','Cara a cara en esta competición: '+data.meetings.length+' PJ verificados esta temporada. Último: '+names('home')+' '+m.home+'–'+m.away+' '+names('away')+' ('+date+').','muted'));
 }
 if(data){
  const note=el('section',undefined,'ft-card ft-read');
  note.append(el('h4','Lectura del cruce'));
  const grid=el('div',undefined,'ft-read-grid');
  for(const [side,other] of [['home','away'],['away','home']]){
   const f=data[side].stats.open_xg,a=data[other].stats.open_xg;
   const card=el('div',undefined,'ft-reading ft-'+side);
   card.append(el('h5',names(side)+' ataca · '+names(other)+' defiende'));
   if(f.n>=3&&a.n>=3){
    const p=el('div',undefined,'ft-values');
    for(const [label,val] of [['xG generado',f.for],['xG concedido por el rival',a.against]]){
     const v=el('span');v.append(el('strong',fmt(val,2)),el('small',label));p.append(v);
    }
    card.append(p);
   }else card.append(el('p','Aún no hay tres partidos con datos de cada lado.','ft-foot'));
   grid.append(card);
  }
  note.append(grid,el('p','Tendencias en juego abierto, no un pronóstico.','ft-foot'));section.append(note);
 }
 section.append(el('p','Promedios previos al partido en tiempo reglamentario. El historial de temporada puede estar incompleto.','ft-foot'));
 return section;
}
