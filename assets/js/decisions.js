import {readDecisionView,inspectDecisions,decisionsReady,decisionsPending,actionable,caracasDate,decisionsDetail} from './decisions-health.js?v=8cd0bdfadb40';
import {JOURNAL_KEY,emptyJournal,validateJournal,addEntry,settleEntry,journalMetrics} from './decision-journal.js?v=8cd0bdfadb40';

const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const number=v=>typeof v==='number'&&Number.isFinite(v)?v.toFixed(2):'—';
const pct=v=>typeof v==='number'&&Number.isFinite(v)?(100*v).toFixed(1)+'%':'—';
const stat=(label,value)=>`<div><span class="dc-value">${esc(value)}</span><span class="dc-label">${esc(label)}</span></div>`;
const teams=g=>`${g?.awayTeam?.abbrev||'Visitante'} vs ${g?.homeTeam?.abbrev||'Local'}`;
const names={core_score:'Marcador base',score:'Marcador ampliado',shots:'Tiros a puerta',goals:'Goles',assists:'Asistencias',points:'Puntos'};
const tabs=[['ranking','Ranking'],['analysis','Análisis'],['props','Props'],['combo','Combinadas'],['track','Seguimiento']];
function marketLabel(c,g) {
  if(c.player_id!==null)return `${c.player_name} · ${names[c.channel]} · ${c.market.startsWith('over')?'Más':'Menos'} de ${c.market.split('_')[1]}`;
  let m=c.market.replace(/^home/,g?.homeTeam?.abbrev||'Local').replace(/^away/,g?.awayTeam?.abbrev||'Visitante');
  if(m.endsWith('_win'))return m.replace('_win',' gana · final');
  return m.replace('_minus_',' −').replace('_plus_',' +').replace('_over_',' · Más de ').replace('_under_',' · Menos de ').replace('total','Total').replace(/_(\d)$/g,'.$1');
}

export function initializeDecisionCenter(initialSchedule=null) {
  const host=document.getElementById('decision-panel'),jornada=document.getElementById('jornada-panel');
  if(!host||!jornada||document.getElementById('sap-decisions'))return;
  host.innerHTML='<section id="sap-decisions" class="dc-nhl" aria-label="Centro de decisiones"><p class="eyebrow">NHL · ANÁLISIS PERSONAL</p><h2>Centro de decisiones</h2><p class="dc-muted">Pronósticos, fiabilidad y seguimiento</p><nav class="dc-switch" aria-label="Liga del Centro de decisiones"><a href="index.html#decisiones" aria-current="page">NHL</a><a href="nba.html#decisiones">NBA</a></nav><div id="dc-status" class="dc-box dc-callout" role="status"><h3>Consultando el modelo</h3></div><div id="dc-overview" class="dc-grid dc-overview"></div><div class="dc-tabs" role="tablist" aria-label="Centro de decisiones"></div><div id="dc-content" role="tabpanel"></div><p id="dc-message" role="alert" class="dc-error"></p><p id="dc-updated" class="dc-muted"></p></section>';
  const root=host.querySelector('#sap-decisions'),content=root.querySelector('#dc-content'),notice=root.querySelector('#dc-status'),message=root.querySelector('#dc-message');
  const nav=root.querySelector('.dc-tabs');
  nav.innerHTML=tabs.map(([id,label])=>`<button type="button" role="tab" id="dc-tab-${id}" data-tab="${id}" aria-controls="dc-content" aria-selected="${id==='ranking'}">${label}</button>`).join('');
  let view=null,schedule=initialSchedule,tab='ranking',selected=null,source='core_score',market='all',limit=12,journal=null,journalError='',loading=false;
  const singles=['',''];
  let expiryTimer=null;
  const priorityKey='sap:nhl:decision-priorities:v1',priorityValues=['Alta','Media','Descartada'];
  let priorities={},prioritiesAvailable=true,priorityFilter='all';
  try{const raw=localStorage.getItem(priorityKey);if(raw!==null){const p=JSON.parse(raw);if(p.version!==1||!p.values||typeof p.values!=='object'||Array.isArray(p.values)||!Object.values(p.values).every(v=>priorityValues.includes(v)))throw Error();priorities=p.values;}}catch{prioritiesAvailable=false;}
  const preferenceKey=c=>c.evidence.forecast_sha256+':'+c.id;
  const priority=c=>priorities[preferenceKey(c)]||'';
  try{const raw=localStorage.getItem(JOURNAL_KEY);journal=raw===null?emptyJournal():validateJournal(JSON.parse(raw));}catch{journalError='No se pudo leer el registro de este navegador. No se sobrescribirá. Puedes exportar la copia original para revisarla.';}
  const getGame=c=>schedule?.games?.find(g=>String(g.id)===c.game_id);
  const all=()=>inspectDecisions(view,schedule)===decisionsReady?view.data.candidates.filter(c=>actionable(c,schedule)):[];
  const chosen=()=>all().find(c=>c.id===selected);
  function save(next){try{localStorage.setItem(JOURNAL_KEY,JSON.stringify(validateJournal(next)));journal=next;journalError='';message.textContent='Guardado en este navegador.';return true;}catch{message.textContent='No se pudo guardar. El registro anterior se conserva.';return false;}}
  function setTab(next){tab=next;message.textContent='';render();}
  function openCenter(next='ranking') {
    jornada.hidden=true;host.hidden=false;
    document.getElementById('nav-jornada')?.setAttribute('aria-selected','false');
    document.getElementById('nav-decisions')?.setAttribute('aria-selected','true');
    setTab(next);
  }
  function hashNavigation(){if(location.hash.startsWith('#decisiones'))openCenter(location.hash.includes('seguimiento')?'track':'ranking');else{jornada.hidden=false;host.hidden=true;document.getElementById('nav-jornada')?.setAttribute('aria-selected','true');document.getElementById('nav-decisions')?.setAttribute('aria-selected','false');}}
  document.getElementById('nav-jornada')?.addEventListener('click',()=>{location.hash='jornada';hashNavigation();});
  document.getElementById('nav-decisions')?.addEventListener('click',()=>{location.hash='decisiones';hashNavigation();});
  window.addEventListener('hashchange',hashNavigation);
  const side=document.querySelector('aside .side');
  if(side){const a=document.createElement('a');a.className='follow-link';a.href='#decisiones/seguimiento';a.textContent='Ver seguimiento completo';side.append(a);}
  function todayGames(now=Date.now()){
    const stamp=Date.parse(schedule?.updated_at);
    if(schedule?.date!==caracasDate(now)||!Number.isFinite(stamp)||stamp>now+5000||now-stamp>3*3600000||!Array.isArray(schedule.games))return null;
    return schedule.games.filter(g=>/^\d{6,15}$/.test(String(g.id))&&Number.isFinite(Date.parse(g.startTimeUTC))&&g.gameScheduleState!=='PPD');
  }
  function heading(){
    const status=inspectDecisions(view,schedule),eligible=all(),games=todayGames();
    const ready=status===decisionsReady&&eligible.length>0;
    const valid=status===decisionsPending||status===decisionsReady;
    const error=!!view&&!valid;
    const badge=ready?'Comparación manual':error?'Datos por verificar':view?'Sin jugada':'Cargando';
    const title=ready?'Opciones verificadas':error?'No se confirmó la vigencia':valid&&status===decisionsReady?'No quedan opciones prepartido':valid?'Modelo en evaluación':'Consultando el modelo';
    const copy=ready?'Compara tus opciones manualmente. Sin cuotas de la casa ni recomendación automática.':error?status+'. No se muestran cuotas ni recomendaciones.':valid&&status===decisionsReady?'No se muestran opciones de partidos que ya empezaron.':valid?'Las pruebas siguen en curso. No se muestran recomendaciones ni cuotas mínimas.':'Verificando la jornada y el estado del registro.';
    notice.classList.toggle('dc-callout-warning',error);
    notice.innerHTML=`<span class="dc-tag">${esc(badge)}</span><h3>${esc(title)}</h3><p>${esc(copy)}</p>`;
    root.querySelector('#dc-overview').innerHTML=`<div class="dc-box">${stat('Partidos de hoy',games===null?'—':games.length)}</div><div class="dc-box">${stat('Partidos con opciones verificadas',valid?new Set(eligible.map(c=>c.game_id)).size:'—')}</div>`;
    const stamp=Date.parse(view?.data?.updated_at);
    root.querySelector('#dc-updated').textContent=Number.isFinite(stamp)?'Última publicación del Centro: '+new Intl.DateTimeFormat('es-VE',{timeZone:'America/Caracas',dateStyle:'short',timeStyle:'short'}).format(new Date(stamp))+' · Caracas':'';
  }
  function upcomingCards(){
    const now=Date.now(),games=todayGames(now);
    if(games===null)return '<p class="dc-muted">No se pudo verificar el calendario de hoy.</p>';
    const upcoming=games.filter(g=>['FUT','PRE'].includes(g.gameState)&&Date.parse(g.startTimeUTC)>now).sort((a,b)=>Date.parse(a.startTimeUTC)-Date.parse(b.startTimeUTC));
    if(!upcoming.length)return '<p class="dc-muted">No quedan partidos de hoy por empezar.</p>';
    const clock=new Intl.DateTimeFormat('es-VE',{timeZone:'America/Caracas',hour:'numeric',minute:'2-digit'});
    return '<div class="dc-grid dc-game-grid">'+upcoming.map(g=>`<article class="dc-box dc-game-tile"><span class="dc-label">${esc(clock.format(new Date(g.startTimeUTC)))} · Caracas</span><h4>${esc(teams(g))}</h4><p class="dc-muted">Sin recomendación verificada</p><a class="dc-match-link" href="partido.html?id=${encodeURIComponent(g.id)}">Ver partido</a></article>`).join('')+'</div>';
  }
  function pending(label){return `<div class="dc-box"><h3>${esc(label)}</h3><span class="dc-tag">Validación pendiente</span><div class="dc-grid">${stat('Probabilidad','—')}${stat('Cuota justa','—')}${stat('Cuota mínima','—')}</div><p>No hay una salida habilitada y publicada para mostrar aquí.</p><p class="dc-muted">Las capturas experimentales y las frecuencias descriptivas no se convierten en recomendaciones.</p></div>`;}
  function card(c){const g=getGame(c);return `<article class="dc-box" data-decision-candidate="${esc(c.id)}"><p class="dc-muted">${esc(teams(g))} · ${esc(names[c.channel])}</p><h4>${esc(marketLabel(c,g))}</h4><span class="dc-tag">${priority(c)==='Descartada'?'Descartada por revisión manual':'Comparar manualmente'}</span><div class="dc-grid">${stat('Probabilidad aprobada',pct(c.probability))}${stat('Cuota justa',c.fair_odds)}${stat('Cuota mínima · EV objetivo 8%',c.minimum_odds)}</div><p class="dc-muted">${c.player_id===null?'Final oficial con OT/SO.':'Condicional a participar; OT incluido y SO excluido.'} Confianza: —.</p><label>Tu prioridad de revisión<select data-priority="${esc(c.id)}" ${prioritiesAvailable?'':'disabled'}><option value="">Sin clasificar</option>${priorityValues.map(v=>`<option ${v===priority(c)?'selected':''}>${v}</option>`).join('')}</select></label><button type="button" data-open="${esc(c.id)}">Ver análisis</button></article>`;}
  function modelPicker(){return `<label>Versión de marcador<select id="dc-source"><option value="core_score" ${source==='core_score'?'selected':''}>Marcador base · contexto y 5v5</option><option value="score" ${source==='score'?'selected':''}>Marcador ampliado · cobertura propia</option></select></label>`;}
  function render(){
    heading();nav.querySelectorAll('[data-tab]').forEach(b=>b.setAttribute('aria-selected',String(b.dataset.tab===tab)));content.setAttribute('aria-labelledby','dc-tab-'+tab);
    if(tab==='ranking'){
      if(!all().length){
        content.innerHTML='<h3>Partidos por empezar</h3>'+upcomingCards()+quality();
        return;
      }
      const order=c=>({Alta:0,Media:1,'':2,Descartada:3}[priority(c)]);
      const candidates=all().filter(c=>c.player_id===null&&c.channel===source).filter(c=>priorityFilter==='all'||priorityFilter===priority(c)).filter(c=>market==='all'||market==='winner'&&c.market.endsWith('_win')||market==='puck'&&/_(minus|plus)_/.test(c.market)||market==='total'&&c.market.startsWith('total_')||market==='team'&&!c.market.startsWith('total_')&&/_(over|under)_/.test(c.market)).sort((a,b)=>order(a)-order(b)||Number(a.minimum_odds)-Number(b.minimum_odds)||a.id.localeCompare(b.id));
      const games=new Set(),top=[];for(const c of candidates)if(priority(c)!=='Descartada'&&!games.has(c.game_id)&&top.length<3){games.add(c.game_id);top.push(c);}
      content.innerHTML=`<h3>Ranking de oportunidades</h3><div class="dc-grid">${modelPicker()}<label>Mercado<select id="dc-market">${[['all','Todos'],['winner','Ganador final'],['puck','Puck line'],['total','Total de goles'],['team','Goles por equipo']].map(([id,label])=>`<option value="${id}" ${id===market?'selected':''}>${label}</option>`).join('')}</select></label><label>Tu prioridad<select id="dc-priority-filter">${[['all','Todas'],['Alta','Alta'],['Media','Media'],['Descartada','Descartadas'],['','Sin clasificar']].map(([id,label])=>`<option value="${id}" ${id===priorityFilter?'selected':''}>${label}</option>`).join('')}</select></label></div><p class="dc-muted">Tus prioridades manuales primero; después, cuota mínima de menor a mayor. No es un ranking de edge ni de confianza. Las prioridades se guardan por pronóstico y no aprueban el modelo.</p>${top.length?'<h3>Hasta tres candidatas de partidos distintos</h3>'+top.map(card).join(''):candidates.length?'<p>Consulta las alternativas descartadas por tu revisión.</p>':all().some(c=>c.player_id===null&&c.channel===source)?'<p>No hay alternativas con estos filtros.</p>':pending(names[source])}${candidates.length?`<details><summary>Todas las alternativas (${candidates.length})</summary>${candidates.slice(0,limit).map(card).join('')}${candidates.length>limit?'<button type="button" data-more>Mostrar más</button>':''}</details>`:''}<p class="dc-muted">No se suman las líneas como partidos. No hay un BET automático sin conocer el precio que tú compares.</p>`;
    }else if(tab==='analysis'){
      const c=chosen(),available=all();
      content.innerHTML=`<h3>Análisis de valor</h3>${available.length?`<label>Selección<select id="dc-pick"><option value="">Selecciona una alternativa</option>${available.map(p=>`<option value="${esc(p.id)}" ${p.id===selected?'selected':''}>${esc(teams(getGame(p))+' · '+marketLabel(p,getGame(p))+' · '+names[p.channel])}</option>`).join('')}</select></label>`:''}${c?card(c):pending('Selección por revisar')}${c?`<details open><summary>Control de calidad y evidencia</summary><div class="dc-box"><p>Versión: ${esc(c.model_version)}</p><p>Revisión: ${esc(view.data.channels[c.channel].review.review_note)}</p><p>Generado: ${esc(c.evidence.generated_at)}</p><p>Corte de entrenamiento: ${esc(c.evidence.training_cutoff)}</p><p>Publicación: ${esc(c.evidence.forecast_publication.commit)}</p><p>Huella: ${esc(c.evidence.forecast_sha256)}</p><p>Fuentes, identidad, publicación prepartido y versión contrastadas. Incertidumbre de precio: sin ajuste cuantificado.</p></div></details><button type="button" data-register="${esc(c.id)}">Preparar registro manual</button>`:''}<details><summary>Método de precios y limitaciones</summary><p>Cuota justa = 1 / p. Cuota mínima = 1.08 / p, redondeada hacia arriba a dos decimales. El 8% es un objetivo de valor esperado a ese precio, una regla de comparación; no es un edge observado ni una medida de incertidumbre.</p><p>Solo mercados binarios con líneas medias, sin empate o push. No hay cuotas externas, confianza numérica ni stake calculado.</p></details>${quality()}`;
    }else if(tab==='props'){
      const candidates=all().filter(c=>c.player_id!==null);
      content.innerHTML=`<h3>Props de jugadores</h3><p>Probabilidades condicionales a participar. OT incluido, SO excluido. Una ausencia o DNP no es un cero.</p>${candidates.length?candidates.slice(0,limit).map(card).join('')+(candidates.length>limit?'<button type="button" data-more>Mostrar más</button>':''):pending('Tiros, goles, asistencias y puntos')}<p class="dc-muted">Las frecuencias del bloque 5 siguen siendo descriptivas. No se infiere disponibilidad ni cambios de PP1 a partir de ellas.</p>`;
    }else if(tab==='combo'){
      const available=all(),picked=singles.map(id=>available.find(c=>c.id===id));
      const repeated=picked[0]&&picked[1]&&picked[0].game_id===picked[1].game_id;
      const choices=singles.map((id,i)=>`<div><label>Single ${i+1} · elección manual<select data-single="${i}"><option value="">Sin selección</option>${available.map(c=>`<option value="${esc(c.id)}" ${id===c.id?'selected':''}>${esc(teams(getGame(c))+' · '+marketLabel(c,getGame(c))+' · '+names[c.channel])}</option>`).join('')}</select></label>${picked[i]&&!repeated?card(picked[i]):pending('Single '+(i+1))}</div>`).join('');
      content.innerHTML='<h3>Dos singles y una combinada</h3>'+(repeated?'<p class="dc-notice">Las dos selecciones pertenecen al mismo encuentro. Cambia una para separar la exposición; no se afirma independencia estadística.</p>':'')+'<div class="dc-grid">'+choices+'</div><div class="dc-box"><h3>Combinada</h3><span class="dc-tag">Validación pendiente</span><div class="dc-grid">'+stat('Probabilidad conjunta','—')+stat('Cuota justa conjunta','—')+'</div><p>No hay un modelo conjunto publicado. No se multiplican probabilidades marginales, incluso si las selecciones pertenecen a partidos distintos.</p><button type="button" disabled>Combinada no habilitada</button></div><p>Ganador, puck line, totales y props del mismo encuentro pueden compartir señales. Reutilizar singles en una combinada aumenta la exposición repetida. Stake automático: —.</p><button type="button" data-follow>Ver banca y exposición registrada</button>';
    }else renderTracking();
  }
  function quality(){
    return '<details><summary>Estado / Vigencia y alcance</summary><p>'+esc(decisionsDetail(view,schedule))+'</p>'+Object.entries(view?.data?.channels||{}).map(([k,v])=>`<div class="dc-row"><span>${esc(names[k])}</span><span>${esc(v.enabled?'Revisado; comprobar cada encuentro':v.reason)}</span></div>`).join('')+'<ul>'+(view?.data?.limitations||['No se pudieron verificar las fuentes actuales.']).map(s=>'<li>'+esc(s)+'</li>').join('')+'</ul></details>';
  }
  function renderTracking(draft=null){
    if(!journal){content.innerHTML='<h3>Seguimiento manual</h3><p class="dc-error">'+esc(journalError)+'</p><button type="button" data-export>Exportar copia original</button>';return;}
    const m=journalMetrics(journal,caracasDate()),empty=journal.entries.length===0;
    content.innerHTML=`<h3>Banca y exposición</h3><p class="dc-muted">Registro manual de este navegador. Sin sincronización entre dispositivos. No valida ni activa los modelos.</p><form id="dc-bank-form"><div class="dc-grid"><label>Banca inicial · unidades monetarias<input name="bank" type="number" min="0.01" step="0.01" value="${journal.initial_bank??''}" placeholder="Sin configurar"></label><label>Límite diario de exposición (%)<input name="cap" type="number" min="0.01" max="100" step="0.01" value="${journal.daily_cap_pct??''}" placeholder="Sin configurar"></label></div><button type="submit">Guardar configuración manual</button></form><div class="dc-grid">${stat('Saldo contable',number(m.balance))}${stat('Exposición pendiente total',empty?'—':number(m.exposure))}${stat('Pendiente en la jornada',empty?'—':number(m.daily_exposure))}</div><p>${m.daily_cap===null?'Límite diario sin configurar.':`Límite de hoy: ${number(m.daily_cap)} · ${m.daily_exposure>m.daily_cap?'Límite superado; revisar exposición.':'Exposición dentro del límite configurado.'}`} No es una recomendación de stake.</p><details><summary>Exposición compartida por encuentro</summary>${Object.entries(m.game_exposure).map(([id,value])=>`<p>Partido ${esc(id)}: ${number(value)}</p>`).join('')||'<p>Sin exposición identificada por encuentro.</p>'}<p class="dc-muted">Una combinada se cuenta completa en cada encuentro vinculado para señalar exposición compartida. Esas filas no deben sumarse. Las entradas sin ID de partido no permiten comprobar correlaciones.</p></details><h3>Registrar una operación manual</h3><form id="dc-entry-form"><label>Selección o descripción<input name="selection" required maxlength="300" value="${esc(draft?.label||'')}"></label><div class="dc-grid"><label>Fecha de la operación<input name="date" type="date" required value="${caracasDate()}"></label><label>Tipo<select name="kind"><option value="single">Single</option><option value="combo">Combinada manual externa</option></select></label><label>Importe real<input name="amount" type="number" min="0.01" step="0.01" required></label><label>Cuota decimal registrada por ti<input name="odds" type="number" min="1.01" step="0.01" required></label></div><label>IDs NHL de los encuentros (separados por coma)<input name="game_ids" value="${esc(draft?.game_id||'')}" placeholder="Opcional; permite vigilar exposición repetida"></label><input type="hidden" name="model_version" value="${esc(draft?.model_version||'')}"><button type="submit">Guardar operación manual</button></form><h3>Historial y rendimiento</h3><div class="dc-grid">${stat('Operaciones registradas',String(m.entries))}${stat('Ganadas/perdidas liquidadas',String(m.settled))}${stat('Beneficio neto',m.settled?number(m.net):'—')}${stat('Yield sobre importe liquidado',pct(m.yield))}${stat('ROI sobre banca inicial',m.settled?pct(m.roi):'—')}${stat('Drawdown máximo',m.settled?pct(m.max_drawdown):'—')}</div><p class="dc-muted">Métricas del registro manual completo, en orden de liquidación; no son precisión del modelo. Anuladas y DNP devuelven el importe y se excluyen del denominador del yield.</p>${journal.entries.map(e=>{const s=journal.settlements.find(s=>s.entry_id===e.id);return `<article class="dc-box" data-journal-entry="${esc(e.id)}"><h4>${esc(e.selection)}</h4><p>${esc(e.date)} · ${e.kind==='single'?'Single':'Combinada manual'} · Importe ${number(e.amount)} · Cuota ${number(e.odds)}</p><p class="dc-muted">${esc(e.model_version||'Sin versión de modelo vinculada')} · Registro manual${e.game_ids.length?' · NHL '+esc(e.game_ids.join(', ')):''}</p>${s?'<p>Liquidación manual: '+esc({won:'Ganada',lost:'Perdida',void:'Anulada',dnp:'DNP · importe devuelto'}[s.result])+'</p>':`<form data-settle="${esc(e.id)}"><label>Resultado manual<select name="result"><option value="won">Ganada</option><option value="lost">Perdida</option><option value="void">Anulada</option><option value="dnp">DNP · importe devuelto</option></select></label><button type="submit">Confirmar liquidación manual</button></form>`}</article>`;}).join('')||'<p>Todavía no hay operaciones registradas.</p>'}<div class="dc-actions"><button type="button" data-export>Exportar copia</button></div><label>Importar copia en un registro vacío<input id="dc-import" type="file" accept="application/json,.json" ${journal.entries.length?'disabled':''}></label><p class="dc-muted">La importación no combina ni reemplaza un historial existente. Las entradas y liquidaciones originales se conservan.</p>${quality()}`;
  }
  root.addEventListener('click',event=>{
    const b=event.target.closest('button');if(!b)return;
    if(b.dataset.tab)setTab(b.dataset.tab);
    if(b.dataset.open){selected=b.dataset.open;setTab('analysis');nav.querySelector('[data-tab="analysis"]').focus();}
    if(b.hasAttribute('data-more')){limit+=12;render();}
    if(b.hasAttribute('data-follow'))setTab('track');
    if(b.dataset.register){const c=all().find(c=>c.id===b.dataset.register);if(!c){message.textContent='La selección ya no pasa el corte prepartido.';render();return;}setTab('track');renderTracking({label:marketLabel(c,getGame(c)),game_id:c.game_id,model_version:c.model_version});}
    if(b.hasAttribute('data-export')){try{const raw=journal?JSON.stringify(journal,null,2):localStorage.getItem(JOURNAL_KEY);if(raw===null)throw Error();const blob=new Blob([raw],{type:'application/json'}),url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download='seguimiento-nhl-'+caracasDate()+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}catch{message.textContent='No se pudo exportar el registro.';}}
  });
  root.addEventListener('change',async event=>{
    const e=event.target;
    if(e.id==='dc-source'){source=e.value;limit=12;render();}
    if(e.id==='dc-market'){market=e.value;limit=12;render();}
    if(e.id==='dc-priority-filter'){priorityFilter=e.value;limit=12;render();}
    if(e.hasAttribute('data-priority')){
      const c=all().find(c=>c.id===e.dataset.priority);
      if(!c||!prioritiesAvailable||!['',...priorityValues].includes(e.value))return;
      const next={...priorities};if(e.value)next[preferenceKey(c)]=e.value;else delete next[preferenceKey(c)];
      try{localStorage.setItem(priorityKey,JSON.stringify({version:1,values:next}));priorities=next;render();}catch{message.textContent='No se pudo guardar tu prioridad de revisión.';}
    }
    if(e.id==='dc-pick'){selected=e.value;render();}
    if(e.hasAttribute('data-single')){singles[Number(e.dataset.single)]=e.value;render();}
    if(e.id==='dc-import')try{if(!journal||journal.entries.length)throw Error('Solo se importa en un registro vacío.');const f=e.files[0];if(!f||f.size>5000000)throw Error('Copia ausente o mayor de 5 MB.');const imported=validateJournal(JSON.parse(await f.text()));if(!journal||journal.entries.length)throw Error('El registro cambió durante la importación.');if(save(imported))render();}catch(error){message.textContent=error.message;}
  });
  root.addEventListener('submit',event=>{
    event.preventDefault();const form=event.target,values=new FormData(form);
    if(!journal){message.textContent=journalError;return;}
    try{
      if(form.id==='dc-bank-form'){
        if(journal.entries.length&&journal.initial_bank!==null&&Number(values.get('bank'))!==journal.initial_bank)throw Error('La banca inicial queda fija cuando existe historial.');
        const bank=String(values.get('bank')).trim(),cap=String(values.get('cap')).trim();
        if(save({...journal,initial_bank:bank?Number(bank):null,daily_cap_pct:cap?Number(cap):null}))render();
      }else if(form.id==='dc-entry-form'){
        const ids=String(values.get('game_ids')).split(',').map(s=>s.trim()).filter(Boolean);
        const entry={id:crypto.randomUUID(),date:String(values.get('date')),created_at:new Date().toISOString(),selection:String(values.get('selection')).trim(),
          kind:String(values.get('kind')),amount:Number(values.get('amount')),odds:Number(values.get('odds')),game_ids:ids,source:'manual',model_version:values.get('model_version')||null};
        if(save(addEntry(journal,entry)))render();
      }else if(form.dataset.settle){if(save(settleEntry(journal,form.dataset.settle,String(values.get('result')),new Date().toISOString())))render();}
    }catch(error){message.textContent=error.message;}
  });
  nav.addEventListener('keydown',event=>{if(!['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return;event.preventDefault();const current=tabs.findIndex(t=>t[0]===tab),index=event.key==='Home'?0:event.key==='End'?tabs.length-1:(current+(event.key==='ArrowRight'?1:-1)+tabs.length)%tabs.length;setTab(tabs[index][0]);nav.children[index].focus();});
  document.querySelector('.decision-nav')?.addEventListener('keydown',event=>{if(!['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return;event.preventDefault();const b=document.getElementById(event.key==='Home'||event.key==='ArrowLeft'?'nav-jornada':'nav-decisions');b.click();b.focus();});
  function scheduleExpiry(){
    clearTimeout(expiryTimer);
    const now=Date.now(),times=[Date.parse(view?.data?.updated_at)+90*60000,Date.parse(schedule?.updated_at)+3*3600000,
      ...(view?.data?.candidates||[]).map(c=>Date.parse(getGame(c)?.startTimeUTC)-90000),
      ...(todayGames(now)||[]).map(g=>Date.parse(g.startTimeUTC))].filter(v=>Number.isFinite(v)&&v>now);
    if(times.length)expiryTimer=setTimeout(()=>{if(tab==='track')heading();else render();scheduleExpiry();},Math.min(...times)-now+1);
  }
  async function refresh(){if(loading)return;loading=true;try{view=await readDecisionView();schedule=view.schedule||initialSchedule;if(tab==='track')heading();else render();scheduleExpiry();}finally{loading=false;root.setAttribute('aria-busy','false');}}
  window.addEventListener('storage',event=>{if(event.key===JOURNAL_KEY||event.key===null){try{const raw=localStorage.getItem(JOURNAL_KEY);journal=raw===null?emptyJournal():validateJournal(JSON.parse(raw));journalError='';}catch{journal=null;journalError='El registro cambió a un formato no válido. No se sobrescribirá.';}if(tab==='track'&&!root.contains(document.activeElement))render();else message.textContent='El registro cambió en otra pestaña; vuelve a abrir Seguimiento antes de guardar.';}});
  document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh();});
  let timer=setInterval(refresh,60000);window.addEventListener('pagehide',()=>{clearInterval(timer);clearTimeout(expiryTimer);timer=null;});window.addEventListener('pageshow',()=>{if(timer===null){timer=setInterval(refresh,60000);refresh();}});
  hashNavigation();render();root.setAttribute('aria-busy','true');refresh();
}
