const rows=[
 ['goals','Goles reales',2],['xg','Goles esperados · xG / xGA',2],['shots','Tiros',1],
 ['sot','Tiros a puerta',1],['quality','Calidad media · xG por tiro',3],
];
const toDate=x=>Date.parse(x);
const both=(x,y)=>Number.isFinite(x)&&Number.isFinite(y);
const el=(tag,value,cls)=>{const x=document.createElement(tag);if(value!==undefined)x.textContent=value;if(cls)x.className=cls;return x;};

export function compareForm(context,perf,code,game,side,windowSize,split){
 const club=game[side].id;
 const candidates=(context.competitions[code]?.games??[]).filter(g=>{
  if(!g.complete||g.dateTBD||!(toDate(g.start)<toDate(game.start)))return false;
  return split?!g.neutral&&g[side].id===club:g.home.id===club||g.away.id===club;
 }).sort((a,b)=>toDate(b.start)-toDate(a.start)||b.id.localeCompare(a.id));
 const src=perf?.competitions?.[code]?.events??{};
 const eligible=windowSize?candidates.slice(0,windowSize):candidates;
 const samples=[];
 for(const m of eligible){
  const r=Object.hasOwn(src,m.id)?src[m.id]:null;
  if(r?.status!=='ok'||toDate(r.start)!==toDate(m.start)||r.home!==m.home.id||r.away!==m.away.id)continue;
  const other=m.home.id===club?m.away.id:m.home.id;
  const baseUs=r.stats?.[club], baseThem=r.stats?.[other];
  if(!baseUs||!baseThem)continue;
  const xgRow=perf?.xg?.source==='PitchAPI'?perf.xg.competitions?.[code]?.events?.[m.id]:null;
  const xgSide = x=>x&&both(x.xg,x.shots)&&Number.isInteger(x.shots)&&x.shots>0&&x.xg>=0&&x.xg<=x.shots;
  const good=xgRow&&toDate(xgRow.start)===toDate(m.start)&&xgRow.home_id===m.home.id&&xgRow.away_id===m.away.id&&
    xgRow.home_score===m.home.score&&xgRow.away_score===m.away.score&&xgSide(xgRow.home)&&xgSide(xgRow.away);
  const xUs=good?xgRow[m.home.id===club?'home':'away']:null, xThem=good?xgRow[m.home.id===club?'away':'home']:null;
  const us={...baseUs,xg:xUs?.xg??null,xgShots:xUs?.shots??null};
  const them={...baseThem,xg:xThem?.xg??null,xgShots:xThem?.shots??null};
  samples.push([us,them,r.season]);
 }
 const season=samples.find(x=>Number.isInteger(x[2]))?.[2];
 const verified=samples.filter(x=>season===undefined||x[2]===season);
 return summarize(verified,eligible.length,'Muestra ESPN + xG verificado');
}

function summarize(verified,listed,source){
 const result={listed,verified:verified.length,source,metrics:{}};
 for(const [key] of rows){
  let n=0,a=0,b=0,sa=0,sb=0;
  for(const [us,them] of verified){
   if(key==='quality'){
    if(!both(us.xg,them.xg)||!both(us.xgShots,them.xgShots)||us.xgShots<=0||them.xgShots<=0)continue;
    a+=us.xg;b+=them.xg;sa+=us.xgShots;sb+=them.xgShots;n++;continue;
   }
   if(!both(us[key],them[key]))continue;
   a+=us[key];b+=them[key];n++;
  }
  result.metrics[key]=n?{for:a/(key==='quality'?sa:n),against:b/(key==='quality'?sb:n),n}:{for:null,against:null,n:0};
 }
 return result;
}
export function compareHistory(perf,code,game,side,n,split){
 const l=perf?.history?.source==='PitchAPI'?perf.history.competitions?.[code]:null;
 const id=l?.teams?.[game[side].id];
 if(!id||!Number.isFinite(toDate(game.start)))return null;
 const candidates=Object.values(l.events??{}).filter(r=>toDate(r.start)<toDate(game.start)&&
   (split?r.neutral===false&&r[side]===id:r.home===id||r.away===id))
   .sort((a,b)=>toDate(b.start)-toDate(a.start));
 const batch=n?candidates.slice(0,n):candidates;
 const rows=[];
 for(const r of batch){
  if(r.status!=='verified'||!r.metrics?.home||!r.metrics?.away||r.home===r.away)continue;
  const home=r.home===id;
  const us=r.metrics[home?'home':'away'],them=r.metrics[home?'away':'home'];
  rows.push([{...us,xgShots:us.shots},{...them,xgShots:them.shots}]);
 }
 return rows.length?summarize(rows,batch.length,'PitchAPI '+l.season+(split?' · sede verificada':'')):null;
}

function field(data,key,digits,direction){
 const t=data.metrics[key];
 const cell=el('td',undefined,key==='xg'?'fp-xg':undefined);
 const v=t[direction];
 cell.append(el('span',v===null?'—':new Intl.NumberFormat('es-VE',{minimumFractionDigits:digits,maximumFractionDigits:digits}).format(v)));
 if(t.n>0)cell.append(el('small',t.n+' PJ','fp-n'));
 return cell;
}
const button=(label,active,callback)=>{const b=el('button',label);b.type='button';b.setAttribute('aria-pressed',String(active));b.addEventListener('click',callback);return b;};
function controls(name,options,active,cb){
 const a=el('div',undefined,'fp-controls');a.append(el('span',name,'fp-label'));
 const b=el('div',undefined,'tabs');b.setAttribute('aria-label',name);
 for(const [i,label] of options)b.append(button(label,i===active,()=>cb(i)));
 a.append(b);return a;
}
export function renderPerformance(context,perf,code,game,options){
 const {windowSize,split,onPeriod,onSplit,pending,failed}=options;
 const wrap=el('section',undefined,'fp-block');
 wrap.setAttribute('aria-label','Rendimiento de equipos');
 const filters=el('div',undefined,'fp-filters');
 filters.append(controls('Período',[[0,'Temporada'],[10,'Últimos 10'],[5,'Últimos 5']],windowSize,onPeriod),
  controls('Condición',[[false,'Todos'],[true,'Local vs. visitante']],split,onSplit));
 wrap.append(filters);
 if(!perf){wrap.append(el('p',pending?'Cargando estadísticas guardadas…':failed?'No se pudo leer la captura de rendimiento. El calendario sigue disponible.':'Sin datos de rendimiento.','muted'));return wrap;}
 const a=compareHistory(perf,code,game,'home',windowSize,split)??compareForm(context,perf,code,game,'home',windowSize,split);
 const b=compareHistory(perf,code,game,'away',windowSize,split)??compareForm(context,perf,code,game,'away',windowSize,split);
 const note=el('p',game.home.name+': '+a.verified+' de '+a.listed+' PJ con ficha a 90 min · '+game.away.name+': '+b.verified+' de '+b.listed+' PJ.','muted');
 wrap.append(note,el('p',game.home.name+': '+a.source+' · '+game.away.name+': '+b.source+'.','muted'));
 const scroll=el('div',undefined,'fp-scroll');
 const tbl=el('table'), thead=el('thead'), th1=el('tr'),th2=el('tr'),body=el('tbody');
 const c=el('th','Métrica');c.rowSpan=2;c.scope='col';
 th1.append(c);
 for(const team of [game.home,game.away]){
  const h=el('th',team.name);h.colSpan=2;h.scope='colgroup';th1.append(h);
  for(const s of ['A favor','En contra']){const h=el('th',s);h.scope='col';th2.append(h);}
 }
 thead.append(th1,th2);
 for(const [key,label,digits] of rows){
  const tr=el('tr'),th=el('th',label);th.scope='row';
  tr.append(th,field(a,key,digits,'for'),field(a,key,digits,'against'),field(b,key,digits,'for'),field(b,key,digits,'against'));
  body.append(tr);
 }
 tbl.append(thead,body);scroll.append(tbl);wrap.append(scroll);
 wrap.append(el('p',(!windowSize?'Temporada: se muestran los partidos disponibles y su cobertura. ':'')+
   'Promedios por 90 minutos, excepto xG por tiro. PJ = partidos con dato para esa fila. «—» = sin dato.','muted'));
 const noXg=!a.metrics.xg.n||!b.metrics.xg.n;
 const call=el('aside',undefined,'fp-reading');
 call.append(el('strong',noXg?'Calidad de ocasiones':'Lectura de xG'),
  el('p',noXg?'Todavía no hay xG cruzado para los dos equipos en esta muestra. El volumen de tiros no sustituye la calidad de las ocasiones.':'Compara el xG con los goles reales y revisa el número de partidos antes de sacar conclusiones.'));
 wrap.append(call,el('p','Captura de referencia ESPN: '+new Intl.DateTimeFormat('es-VE',{timeZone:'America/Caracas',day:'numeric',month:'short',hour:'numeric',minute:'2-digit'}).format(new Date(perf.updated_at)),'muted'));
 return wrap;
}
