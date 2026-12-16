import {findForecast,rounded1x2} from './forecasts.mjs?v=ef68837897c5';

const markets=[
 ['winner','Ganador 1X2'],['match','Total de goles'],['teams','Goles por equipo'],
 ['handicap','Hándicap'],['btts','Ambos marcan'],['unavailable','Córners y tarjetas'],
];
const el=(tag,value,cls)=>{const e=document.createElement(tag);if(value!==undefined)e.textContent=value;if(cls)e.className=cls;return e;};
const decimal=(v,d)=>new Intl.NumberFormat('es-VE',{minimumFractionDigits:d,maximumFractionDigits:d}).format(v);
const clock=new Intl.DateTimeFormat('es-VE',{dateStyle:'short',timeStyle:'short',timeZone:'America/Caracas'});
const count=v=>Number.isSafeInteger(v)&&v>=0;
const pct=v=>v+' %';
const labelLine=i=>decimal(i+.5,1);

export function decisionMarket(p,kind,{match=2,home=1,away=1}={}){
 const split=(labels,v)=>{const n=Math.round(v*100);return labels.map((label,i)=>({label,percent:i?100-n:n}));};
 const over=(series,i)=>{
   const data=p.totals[series];
   if(!Number.isInteger(i)||i<0||i>=data.length)return [];
   return split(['Más de '+labelLine(i),'Menos de '+labelLine(i)],data[i]);
 };
 switch(kind){
  case 'winner': return [{values:rounded1x2(p.p_1x2).map((percent,i)=>({label:['Local','Empate','Visitante'][i],percent}))}];
  case 'match': return [{series:'match',title:'Línea global',index:match,values:over('match',match)}];
  case 'teams': return [{series:'home',title:'Goles del local',index:home,values:over('home',home)},{series:'away',title:'Goles del visitante',index:away,values:over('away',away)}];
  case 'handicap': return [{values:split(['Local −1,5','Visitante +1,5'],p.home_minus_1_5)}];
  case 'btts': return [{values:split(['Sí','No'],p.btts)}];
  default: return [];
 }
}

export function decisionReview(overall){
 const n=overall?.n, days=overall?.days;
 if(!count(n)||!count(days)||days>n)return {progress:'Sin evaluación disponible',caption:'Primer corte: 50 partidos evaluados en al menos 10 jornadas.'};
 return {progress:overall.first_review===true&&n>=50&&days>=10?'Primer corte disponible':'Primer corte pendiente',
  caption:n+' partidos evaluados · '+days+' jornadas. Alcanzar el corte no activa las recomendaciones.'};
}

function metric(label,value){
 const box=el('div',undefined,'fb7-metric');box.append(el('small',label),el('strong',value));return box;
}
function row(container,label,value){
 const out=el('div',undefined,'fb7-row');out.append(el('b',label),el('span',value));container.append(out);
}

export function renderDecisions(doc,code,game,{pending=false,crest}={}){
 const root=el('section',undefined,'fb7');
 root.setAttribute('aria-label','Centro de decisiones');
 const eyebrow=el('p','SPORTS ANALYTICS PRO / FÚTBOL','fb7-kicker');
 const h=el('h3','Centro de decisiones');
 const subtitle=el('p','Qué pronostica el modelo, qué datos usa y por qué sale «Sin jugada».','fb7-muted');
 const summary=el('div',undefined,'fb7-summary'), review=decisionReview(doc?.evaluation?.overall);
 summary.append(el('b','Modo experimental'),el('span','No hay recomendaciones activas'),el('small',review.progress));
 root.append(eyebrow,h,subtitle,summary);
 const nav=el('nav',undefined,'fb7-markets');nav.setAttribute('aria-label','Mercados del Centro');
 const grid=el('div',undefined,'fb7-grid'),left=el('section',undefined,'fb7-card'),right=el('section',undefined,'fb7-card');
 left.append(el('p','LECTURA DEL PARTIDO','fb7-kicker'));
 const heading=el('div',undefined,'fb7-match');
 if(crest)heading.append(crest(game.home,true),crest(game.away,true));
 heading.append(el('h4',game.home.name+' vs. '+game.away.name));
 const reading=el('div',undefined,'fb7-reading');reading.setAttribute('aria-live','polite');
 left.append(heading,reading);
 right.append(el('p','ESTADO DE LA DECISIÓN','fb7-kicker'),el('h4','Sin jugada'));
 const r=findForecast(doc,code,game)?.r;
 const sourceReady=doc?.schema_version===1&&doc.source==='model'&&doc.model==='futbol-xg-localia-v1'&&doc.forecasts&&typeof doc.forecasts==='object'&&!Array.isArray(doc.forecasts);
 right.append(el('p',pending?'Cargando el registro.':r?'Hay un pronóstico, pero el modelo todavía no está aprobado para recomendar.':sourceReady?'No hay pronóstico prepartido verificable para este partido.':'El registro de pronósticos no está disponible.','fb7-muted'));
 const sample=r?.sample;
 row(right,'Muestra de xG',count(sample?.home)&&count(sample?.away)?sample.home+' PJ local · '+sample.away+' PJ visitante':'Sin muestra verificada');
 row(right,'Córners y tarjetas','Sin pronóstico');
 row(right,'Cuota mínima del modelo','No disponible');
 right.append(el('p',review.caption,'fb7-muted'));
 grid.append(left,right);root.append(nav,grid);
 let active='winner';const lines={match:2,home:1,away:1},buttons=new Map();
 function paint(focusSeries){
   reading.replaceChildren();
   for(const [key,button] of buttons)button.setAttribute('aria-pressed',String(key===active));
   if(active==='unavailable'){
    reading.append(el('p','Sin pronóstico','fb7-alert'),el('p','Córners y tarjetas requieren modelos separados. El modelo de goles no se usa para estimarlos.','fb7-muted'));return;
   }
   if(!r){
    reading.append(el('p',pending?'Cargando el registro prepartido…':sourceReady?'No hay un pronóstico prepartido verificable para este cruce.':'No se pudo cargar un registro válido.','fb7-alert'));return;
   }
   for(const group of decisionMarket(r.markets,active,lines)){
    if(group.series){
     const label=el('label',undefined,'fb7-line');label.append(el('span',group.title));
     const select=el('select');select.setAttribute('aria-label',group.title+': elegir línea');select.dataset.series=group.series;
     r.markets.totals[group.series].forEach((_,i)=>{const option=el('option',labelLine(i)+' goles');option.value=String(i);select.append(option);});
     select.value=String(group.index);select.addEventListener('change',()=>{lines[group.series]=Number(select.value);paint(group.series);});
     label.append(select);reading.append(label);
    }
    const values=el('div',undefined,'fb7-metrics');values.style.setProperty('--columns',String(group.values.length));
    for(const v of group.values)values.append(metric(v.label,pct(v.percent)));
    reading.append(values);
   }
   const evidence=el('p',undefined,'fb7-evidence');evidence.append(el('b','Qué pesa: '),document.createTextNode(
    (r.home_advantage?'xG a favor y en contra, más localía.':'xG a favor y en contra, sin ajuste por localía.')+
    ' El modelo proyecta '+decimal(r.expected[0],2)+' goles para el local y '+decimal(r.expected[1],2)+' para el visitante.'));
   reading.append(evidence,el('p','Las alineaciones y bajas son contexto; no ajustan estos porcentajes.','fb7-alert'),
    el('p','Guardado antes del inicio: '+clock.format(new Date(r.captured_at))+' · Caracas.','fb7-muted'));
   if(focusSeries)reading.querySelector('[data-series="'+focusSeries+'"]')?.focus();
 }
 for(const [key,name] of markets){
   const b=el('button',name);b.type='button';b.dataset.market=key;
   b.addEventListener('click',()=>{active=key;paint();});buttons.set(key,b);nav.append(b);
 }
 paint();
 root.append(el('p','90 minutos más descuento · Sin cuotas de casas de apuestas.','fb7-muted fb7-foot'));
 return root;
}
