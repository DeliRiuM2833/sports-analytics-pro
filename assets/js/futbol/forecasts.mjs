const MODEL='futbol-xg-localia-v1';
const CARACAS='America/Caracas';
const el=(tag,text,cls)=>{const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e;};
const finite=(v,min,max)=>typeof v==='number'&&Number.isFinite(v)&&v>=min&&v<=max;
const pct=p=>Math.round(p*100)+' %';
const decimal=(n,d=2)=>new Intl.NumberFormat('es-VE',{minimumFractionDigits:d,maximumFractionDigits:d}).format(n);
const probabilityKeys=['over_2_5','btts','home_over_1_5','away_over_1_5','home_minus_1_5'];

export function findForecast(doc,code,game){
 const start=Date.parse(game?.start);
 if(doc?.schema_version!==1||doc.source!=='model'||doc.model!==MODEL||!Number.isFinite(start))return null;
 const k=code+':'+game.id+':'+Math.floor(start/1000),r=Object.hasOwn(doc.forecasts??{},k)?doc.forecasts[k]:null;
 if(!r||r.model!==MODEL||r.competition!==code||r.game_id!==String(game.id)||Date.parse(r.start)!==start||
    !Number.isFinite(Date.parse(r.captured_at))||Date.parse(r.captured_at)+900000>start||Date.parse(r.captured_at)>Date.now()||
    r.teams?.[0]!==String(game.home.id)||r.teams?.[1]!==String(game.away.id))return null;
 const p=r.markets?.p_1x2;
 const tables=r.markets?.totals;
 if(!['match','home','away'].every(k=>{
  const v=tables?.[k];
  return Array.isArray(v)&&v.length===(k==='match'?6:4)&&v.every((x,i)=>finite(x,0,1)&&(i===0||x<=v[i-1]+1e-9));
 }))return null;
 if(!Array.isArray(p)||p.length!==3||!p.every(x=>finite(x,0,1))||Math.abs(p.reduce((a,b)=>a+b,0)-1)>1e-8||
    (!Array.isArray(r.expected)||r.expected.length!==2)||!r.expected.every(x=>finite(x,.2,4.5))||!probabilityKeys.every(k=>finite(r.markets[k],0,1)))return null;
 return {r,k};
}
export function rounded1x2(p){
 const f=p.map(x=>Math.floor(100*x));
 const order=p.map((x,i)=>[100*x-f[i],i]).sort((a,b)=>b[0]-a[0]);
 for(let n=100-f.reduce((a,b)=>a+b,0),i=0;i<n;i++)f[order[i][1]]++;
 return f;
}
function card(title,subtitle){
 const e=el('section',undefined,'fb6-card');e.append(el('h4',title));if(subtitle)e.append(el('p',subtitle,'fb6-muted'));return e;
}
function stat(label,value){
 const d=el('div',undefined,'fb6-stat');d.append(el('small',label),el('strong',value));return d;
}
function row(title,left,a,right,b){
 const r=el('div',undefined,'fb6-row');r.append(el('b',title),stat(left,a),stat(right,b));return r;
}
function lineMarket(title,values,defaultIndex){
 const wrapper=el('div',undefined,'fb6-row fb6-total-line');
 const left=el('label',undefined,'fb6-line-control');
 const select=el('select');select.setAttribute('aria-label',title+': elegir línea de goles');
 values.forEach((_,i)=>{const o=el('option',decimal(i+.5,1)+' goles');o.value=String(i);o.selected=i===defaultIndex;select.append(o);});
 left.append(el('b',title),select);
 const over=stat('',''),under=stat('','');
 const update=()=>{
  const i=Number(select.value),label=decimal(i+.5,1),value=Math.round(values[i]*100);
  over.querySelector('small').textContent='Más de '+label;
  under.querySelector('small').textContent='Menos de '+label;
  over.querySelector('strong').textContent=value+' %';
  under.querySelector('strong').textContent=(100-value)+' %';
 };
 select.addEventListener('change',update);
 wrapper.append(left,over,under);update();return wrapper;
}
function information(r){
 const info=card('Qué usa el modelo',r.home_advantage?'Goles esperados (xG) a favor y en contra, más localía.':'Goles esperados (xG) a favor y en contra, sin ajuste de localía.');
 const s=r.sample;
 if(Number.isInteger(s?.home)&&Number.isInteger(s?.away))info.append(el('p','Historial con datos: local '+s.home+' PJ · visitante '+s.away+' PJ.','fb6-muted'));
 info.append(el('p','Alineaciones y bajas no forman parte de esta versión.','fb6-note'));return info;
}
function evaluation(e){
 const box=card('Fiabilidad','Compara con una referencia histórica de la competición.');
 if(!Number.isInteger(e?.n)||e.n===0){
   box.append(el('p','Aún sin partidos evaluados. Primer corte: 50 partidos en 10 jornadas.','fb6-note'));return box;
 }
 box.append(el('p',e.n+' partidos evaluados · '+e.days+' jornadas. '+(e.first_review?'Primer corte disponible.':'Resultado preliminar.'),'fb6-note'));
 box.append(row('Brier 1X2','Modelo',decimal(e.model.brier,3),'Referencia',decimal(e.baseline.brier,3)));
 box.append(row('MAE de goles','Modelo',decimal(e.model.mae),'Referencia',decimal(e.baseline.mae)));
 box.append(el('p','En ambas medidas, menos error es mejor.','fb6-muted'));return box;
}
export function renderForecasts(doc,code,game,{pending=false}={}){
 const root=el('section',undefined,'fb6');
 root.setAttribute('aria-label','Pronósticos');
 const title=el('div',undefined,'fb6-head');
 const copy=el('div');copy.append(el('h3','Pronósticos'),el('p','90 minutos más descuento. Sin prórroga ni penales.','fb6-muted'));
 title.append(copy,el('span','Experimental','fb6-chip'));root.append(title);
 if(pending){root.append(el('p','Cargando el registro prepartido…','fb6-muted'));return root;}
 const chosen=findForecast(doc,code,game);
 if(!chosen){
   const missing=card('Sin pronóstico','No hay un pronóstico prepartido guardado con datos suficientes para este cruce.');
   root.append(missing);return root;
 }
 const {r,k}=chosen,p=r.markets,summary=el('div',undefined,'fb6-grid');
 const outcome=card('Resultado (1X2)','Probabilidades de ganar o empatar.'),yes=el('div',undefined,'fb6-three');
 const rounded=rounded1x2(p.p_1x2);
 ['Local','Empate','Visitante'].forEach((n,i)=>yes.append(stat(n,rounded[i]+' %')));
 outcome.append(yes);
 const goals=card('Proyección de goles','Promedio del modelo, no marcador exacto.'),nums=el('div',undefined,'fb6-three');
 [r.expected[0],r.expected[1],r.expected[0]+r.expected[1]].forEach((n,i)=>nums.append(stat(['Local','Visitante','Total'][i],decimal(n))));
 goals.append(nums);summary.append(outcome,goals);root.append(summary);
 const market=card('Mercados de goles');
 market.append(lineMarket('Total del partido',p.totals.match,2),
   lineMarket('Goles del local',p.totals.home,1),
   lineMarket('Goles del visitante',p.totals.away,1),
   row('Ambos marcan','Sí',pct(p.btts),'No',pct(1-p.btts)),
   row('Hándicap asiático','Local −1,5',pct(p.home_minus_1_5),'Visitante +1,5',pct(1-p.home_minus_1_5)));
 root.append(market);
 const future=card('Córners y tarjetas','Se probarán con cálculos separados. Aún sin pronóstico.');
 const detail=el('div',undefined,'fb6-grid');
 detail.append(stat('Total de córners','Sin pronóstico'),stat('Tarjetas amarillas','Sin pronóstico'));future.append(detail);root.append(future);
 const model=el('div',undefined,'fb6-grid');model.append(information(r),evaluation(doc.evaluation?.overall));root.append(model);
 const clock=new Intl.DateTimeFormat('es-VE',{dateStyle:'short',timeStyle:'short',timeZone:CARACAS});
 root.append(el('p','Guardado antes del inicio: '+clock.format(new Date(r.captured_at))+' (Caracas).','fb6-muted'));
 const fin=doc.results?.[k]?.score;
 if(fin?.length===2&&fin.every(x=>Number.isInteger(x)&&x>=0))root.append(el('p','Resultado verificado a los 90 minutos: '+fin.join('–')+'.','fb6-muted'));
 return root;
}
