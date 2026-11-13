import { inspectMatchupData } from './matchup-health.js?v=matchup-data-v1';

const WINDOWS={season:'Temporada',last10:'Últimos 10',last5:'Últimos 5'};
const name=t=>typeof t?.commonName==='string'?t.commonName:t?.commonName?.default||t?.abbrev||'Equipo';
const finite=Number.isFinite;
const fmt=(v,d=2)=>finite(v)?v.toLocaleString('es-VE',{minimumFractionDigits:d,maximumFractionDigits:d}):'—';
const clock=v=>finite(Date.parse(v))?new Intl.DateTimeFormat('es-VE',{timeZone:'America/Caracas',dateStyle:'short',timeStyle:'short'}).format(new Date(v)):'No disponible';
const metric=(sample,key)=>sample?.coverage_verified===true&&finite(sample.metrics?.[key])?sample.metrics[key]:null;

function node(tag,cls,text){
  const el=document.createElement(tag);
  if(cls) el.className=cls;
  if(text!==undefined) el.textContent=text;
  return el;
}

function validateSource(data,schedule,game,special=false){
  if(!data||data.schema_version!==1||data.date!==schedule.date||data.time_unit!=='seconds')
    return 'Archivo ausente, formato incompatible o datos de otra jornada.';
  if(special?data.scope!=='special_teams':data.situation!=='5on5'||data.source?.name!=='MoneyPuck')
    return 'Situación o fuente inesperada.';
  const pair=data.games?.[String(game.id)];
  if(!pair||pair.cutoff_exclusive!==true)return 'Sin captura prepartido disponible.';
  if(special&&Date.parse(pair.cutoff_start_time_utc)!==Date.parse(game.startTimeUTC))
    return 'El horario de corte no coincide con el encuentro.';
  for(const side of ['away','home']){
    if(pair[side]?.team_id!==game[side+'Team'].id||pair[side]?.abbrev!==game[side+'Team'].abbrev)
      return 'Los equipos del archivo no coinciden con el encuentro.';
  }
  return '';
}

function validSample(sample,gid){
  return sample?.coverage_verified===true&&sample.totals&&
    Array.isArray(sample.game_ids)&&Array.isArray(sample.expected_game_ids)&&
    sample.game_ids.length===sample.sample_games&&sample.game_ids.length===sample.expected_games&&
    new Set(sample.game_ids).size===sample.game_ids.length&&
    !sample.game_ids.includes(gid)&&sample.game_ids.every((id,i)=>id===sample.expected_game_ids[i]);
}

function getSample(doc,game,side,period){
  const sample=doc?.games?.[String(game.id)]?.[side]?.periods?.[period];
  return validSample(sample,String(game.id))?sample:null;
}

function rows(items,direction){
  const box=node('div','mt-rows');
  for(const item of items){
    const [key,title,a,b,options={}]=item;
    const row=node('div','mt-metric');row.dataset.metric=key;
    const values=node('div','mt-values');
    const suffix=options.percent?'%':'';
    const left=node('span','mt-left',fmt(a,options.digits??2)+(finite(a)?suffix:''));
    const right=node('span','mt-right',fmt(b,options.digits??2)+(finite(b)?suffix:''));
    values.append(left,node('span','mt-label',title),right);row.append(values);
    if(options.bars!==false&&finite(a)&&finite(b)&&a>=0&&b>=0){
      const total=a+b;
      const track=node('div','mt-track');track.setAttribute('aria-hidden','true');
      const first=node('span',direction==='away'?'mt-blue':'mt-orange');
      const second=node('span',direction==='away'?'mt-orange':'mt-blue');
      first.style.width=`${total?a/total*100:50}%`;second.style.flex='1';
      track.append(first,second);row.append(track);
    }
    box.append(row);
  }
  return box;
}

function team(team,side){
  const box=node('div','mt-team');
  try{
    const url=new URL(team.logo);
    if(url.protocol==='https:'&&url.hostname==='assets.nhle.com'){
      const image=node('img');image.src=url.href;image.alt='';image.width=58;image.height=58;
      image.addEventListener('error',()=>image.remove(),{once:true});box.append(image);
    }
  }catch{}
  box.append(node('h3','',name(team)),node('p','mt-sub',side));return box;
}

function panel(title,open=false){
  const el=node('details','mt-panel');el.open=open;
  el.append(node('summary','',title));
  const body=node('div','mt-body');el.append(body);return {el,body};
}

function labels(a,b){const el=node('div','mt-teamlabels');el.append(node('span','',a),node('span','',b));return el;}
function note(text,warning=false){return node('p',warning?'mt-warning':'mt-note',text);}

function differenceText(v,verb){
  if(!finite(v))return `${verb}: dato no disponible.`;
  if(v===0)return `${verb}: goles reales y xG coinciden en esta muestra.`;
  return `${verb}: ${fmt(Math.abs(v))} goles ${v>0?'por encima':'por debajo'} del xG de esta muestra.`;
}

function reading(a,b,an,bn){
  const x=metric(a,'xgf_per60'),y=metric(b,'xga_per60');
  return finite(x)&&finite(y)?`${an} genera ${fmt(x)} xGF/60 y ${bn} permite ${fmt(y)} xGA/60 a 5v5. Son los perfiles previos que se enfrentan; no se promedian como una proyección de goles.`:
    'No hay muestras completas para describir este cruce a 5v5.';
}

export async function enhanceMatchup(schedule,game,container){
  const root=node('article','mt-root');root.id='sap-matchup';root.setAttribute('aria-busy','true');
  root.append(node('p','mt-eyebrow','SPORTS ANALYTICS PRO · NHL'),node('h2','','Matchup táctico'));
  const content=node('div','','Cargando matchup…');root.append(content);container.append(root);
  const paths=['advanced','special_teams'];
  const loaded=await Promise.allSettled(paths.map(async file=>{
    const response=await fetch(`data/nhl/${file}.json`,{cache:'no-store'});
    if(!response.ok)throw new Error(`No se pudo leer ${file}.json (HTTP ${response.status}).`);
    return response.json();
  }));
  let advanced=loaded[0].status==='fulfilled'?loaded[0].value:null;
  let special=loaded[1].status==='fulfilled'?loaded[1].value:null;
  const ai=validateSource(advanced,schedule,game),si=validateSource(special,schedule,game,true);
  const sourceMessages=[];
  if(ai){advanced=null;sourceMessages.push('5v5: '+ai);}
  if(si){special=null;sourceMessages.push('PP/PK: '+si);}
  let period='last5',direction='home';
  const teams=node('div','mt-teams');
  teams.append(team(game.homeTeam,'Local'),node('span','mt-pill','Cruce táctico'),team(game.awayTeam,'Visitante'));
  const controls=node('div','mt-controls');controls.setAttribute('role','group');controls.setAttribute('aria-label','Periodo del matchup');
  const buttons=new Map();
  for(const [value,title] of Object.entries(WINDOWS)){
    const button=node('button','',title);button.type='button';button.dataset.period=value;
    button.addEventListener('click',()=>{period=value;render();});controls.append(button);buttons.set(value,button);
  }
  const crosses=node('div','mt-crosses');crosses.setAttribute('role','group');crosses.setAttribute('aria-label','Dirección del cruce');
  const directions=new Map();
  for(const side of ['home','away']){
    const opposite=side==='home'?'away':'home';
    const button=node('button','',`Ataque ${name(game[side+'Team'])} vs. defensa ${name(game[opposite+'Team'])}`);
    button.type='button';button.dataset.direction=side;
    button.addEventListener('click',()=>{direction=side;render();});crosses.append(button);directions.set(side,button);
  }
  const attack=node('section','mt-panel mt-primary');
  attack.append(node('h3','','Ataque contra defensa · 5v5'));
  const attackBody=node('div');attack.append(attackBody);
  const selectedReading=node('section','mt-reading');selectedReading.append(node('h3','','Lectura del cruce seleccionado'));
  const text=node('p');text.dataset.reading='';text.setAttribute('aria-live','polite');selectedReading.append(text);
  const pp=panel('Power Play vs. Penalty Kill',true);
  const danger=panel('Calidad de ocasiones y zonas de peligro');
  const rebounds=panel('Rebotes y secuencias');
  const deltas=panel('Goles reales frente a esperados');
  const pace=panel('Ritmo y control del juego');
  const profile=panel('Perfil de juego y puntos de fricción');
  const history=panel('Historial de enfrentamientos · H2H');
  history.body.append(note('Estos archivos no incluyen un historial directo contrastado. No se deducen enfrentamientos a partir de los totales de cada equipo.'));
  const summary=panel('Resumen de ventajas y límites',true);
  const keys=panel('Cinco variables que seguir');
  keys.body.append(node('ol'));
  for(const label of ['Ataque 5v5 frente a defensa rival','Peligro alto generado y permitido','Producción del PP frente al PK','Disciplina y oportunidades','Ritmo, minutos y tamaño de muestra'])keys.body.firstChild.append(node('li','',label));
  keys.body.append(note('xG, peligro alto y volumen comparten información: no se suman como ventajas independientes. Contexto y porteros se consultan en sus apartados.'));
  const quality=panel('Fuentes, muestra y fiabilidad');
  const alerts=node('div');alerts.setAttribute('role','status');
  const footer=node('footer','mt-footer');
  footer.append(note('Probabilidades y cuota mínima para jugar: apartados posteriores.'));
  content.replaceChildren(teams,node('p','mt-sub','Periodo del análisis'),controls,crosses,alerts,attack,selectedReading,
    pp.el,danger.el,rebounds.el,deltas.el,pace.el,profile.el,history.el,summary.el,keys.el,quality.el,footer);

  function render(){
    for(const [value,button] of buttons)button.setAttribute('aria-pressed',String(value===period));
    for(const [value,button] of directions)button.setAttribute('aria-pressed',String(value===direction));
    root.dataset.period=period;root.dataset.direction=direction;
    const other=direction==='home'?'away':'home';
    const an=name(game[direction+'Team']),bn=name(game[other+'Team']);
    const a=getSample(advanced,game,direction,period),b=getSample(advanced,game,other,period);
    let ap=getSample(special,game,direction,period),bp=getSample(special,game,other,period);
    const alignment=[];
    for(const [label,x,y] of [[an,a,ap],[bn,b,bp]]){
      if(x&&y&&(x.game_ids.length!==y.game_ids.length||x.game_ids.some((id,i)=>id!==y.game_ids[i])))alignment.push(label);
    }
    if(alignment.length){ap=null;bp=null;}
    alerts.replaceChildren();
    for(const message of sourceMessages)alerts.append(note(message,true));
    if(!a||!b)alerts.append(note('Cruce 5v5 con cobertura incompleta: las cifras que faltan se muestran como —.',true));
    if(!ap||!bp)alerts.append(note('PP/PK con cobertura incompleta o ventanas incompatibles. Revisa Fuentes, muestra y fiabilidad.',true));
    const A=key=>metric(a,key),B=key=>metric(b,key),P=key=>metric(ap,key),K=key=>metric(bp,key);
    const options={bars:false};
    const legend=node('p','mt-note');
    const dotA=node('span',direction==='away'?'mt-dot mt-blue':'mt-dot mt-orange');
    const dotB=node('span',direction==='away'?'mt-dot mt-orange':'mt-dot mt-blue');
    legend.append(dotA,an+' · ',dotB,bn);
    attackBody.replaceChildren(note(WINDOWS[period]),labels(an+' genera',bn+' permite'),rows([
      ['xg','xG /60',A('xgf_per60'),B('xga_per60')],
      ['sog','Tiros a puerta /60',A('sog_for_per60'),B('sog_against_per60')],
      ['attempts','Intentos /60',A('attempts_for_per60'),B('attempts_against_per60')],
      ['high','Peligro alto /60',A('hd_for_per60'),B('hd_against_per60')],
      ['shot-quality','xG por intento',A('xg_per_attempt_for'),B('xg_per_attempt_against'),{digits:3}],
    ],direction),legend,note('Las barras comparan magnitudes, no probabilidades. Generar más y permitir más describen roles distintos.'));
    text.textContent=reading(a,b,an,bn);
    const pk=K('pk_pct');
    pp.body.replaceChildren(labels('PP de '+an,'PK de '+bn),rows([
      ['pp-conversion','PP% / % que concede PK',P('pp_pct'),finite(pk)?100-pk:null,{percent:true,digits:1}],
      ['pp-xg','xG /60 · 5v4 vs. 4v5',P('xgf_5on4_per60'),K('xga_4on5_per60')],
      ['pp-real','Goles reales /60',P('gf_5on4_per60'),K('ga_4on5_per60')],
      ['pp-sog','Tiros a puerta /60',P('sog_for_5on4_per60'),K('sog_against_4on5_per60')],
      ['pp-high','Peligro alto /60',P('hd_for_5on4_per60'),K('hd_against_4on5_per60')],
    ],direction),note('PP% y PK% oficiales incluyen todas las superioridades e inferioridades. Las tasas MoneyPuck usan solo los minutos 5v4 o 4v5 indicados.'),
    node('h4','','Disciplina y frecuencia de oportunidades'),labels(an,bn),rows([
      ['opportunities','PP recibidos / PP concedidos por partido',P('pp_opportunities_per_game'),K('pk_opportunities_per_game')],
      ['penalties-taken','Sanciones cometidas / partido',P('penalties_taken_per_game'),K('penalties_taken_per_game')],
      ['penalties-drawn','Sanciones provocadas / partido',P('penalties_drawn_per_game'),K('penalties_drawn_per_game')],
      ['penalty-difference','Provocadas − cometidas / partido',P('penalty_differential_per_game'),K('penalty_differential_per_game'),options],
    ],direction),note('Las sanciones no equivalen a oportunidades de PP. Eficacia y frecuencia se analizan por separado.'));
    danger.body.replaceChildren(labels(an+' genera · 5v5',bn+' permite · 5v5'),rows([
      ['danger-high','Peligro alto /60',A('hd_for_per60'),B('hd_against_per60')],
      ['danger-medium','Peligro medio /60',A('medium_danger_for_per60'),B('medium_danger_against_per60')],
      ['danger-low','Peligro bajo /60',A('low_danger_for_per60'),B('low_danger_against_per60')],
    ],direction),note('Peligro alto MoneyPuck: intentos no bloqueados con xG ≥20%. Estos recuentos incluyen disparos fallados y no son tiros a puerta por peligro. Mapas, slot y transiciones requieren datos adicionales.'));
    rebounds.body.replaceChildren(labels(an+' genera',bn+' permite'),rows([
      ['flurry-raw','xG normal /60 · 5v5',A('xgf_per60'),B('xga_per60')],
      ['flurry-adjusted','xG ajustado por secuencias /60',A('flurry_xgf_per60'),B('flurry_xga_per60')],
      ['rebounds','Rebotes /60 · 5v5',A('rebounds_for_per60'),B('rebounds_against_per60')],
      ['flurry-pp','xG ajustado /60 · 5v4 vs. 4v5',P('flurry_xgf_5on4_per60'),K('flurry_xga_4on5_per60')],
      ['rebounds-pp','Rebotes /60 · 5v4 vs. 4v5',P('rebounds_for_5on4_per60'),K('rebounds_against_4on5_per60')],
    ],direction),note('El ajuste reduce el peso de ocasiones sucesivas de una misma secuencia, pues un gol anterior la habría detenido. La diferencia con el xG normal no es un recuento de rebotes. Aquí no se combina con ajustes por marcador o sede.'));
    deltas.body.replaceChildren(labels(an+' · goles a favor',bn+' · goles en contra'),rows([
      ['delta-five','GF−xGF / GA−xGA · 5v5',A('gf_minus_xgf'),B('ga_minus_xga'),options],
      ['delta-special','GF−xGF · 5v4 / GA−xGA · 4v5',P('gf_minus_xgf_5on4'),K('ga_minus_xga_4on5'),options],
    ],direction),note(differenceText(A('gf_minus_xgf'),an+' anotó')),note(differenceText(B('ga_minus_xga'),bn+' encajó')),
    note('Son diferencias acumuladas de la ventana, no tasas /60. Describen lo ocurrido; no garantizan una regresión futura. La diferencia defensiva también depende del portero.'));
    pace.body.replaceChildren(labels(an,bn),rows([
      ['pace-attempts','Intentos totales /60',A('attempts_total_per60'),B('attempts_total_per60')],
      ['pace-sog','Tiros a puerta totales /60',A('sog_total_per60'),B('sog_total_per60')],
      ['pace-xg','xG totales /60',A('xg_total_per60'),B('xg_total_per60')],
      ['pace-corsi','Corsi%',A('corsi_pct'),B('corsi_pct'),{percent:true,digits:1}],
      ['pace-fenwick','Fenwick%',A('fenwick_pct'),B('fenwick_pct'),{percent:true,digits:1}],
    ],direction),note('Totales = generado + permitido por cada equipo a 5v5. Corsi y Fenwick no equivalen a tiempo real de posesión. El ritmo previo no determina el total de goles del duelo.'));
    profile.body.replaceChildren(note(reading(a,b,an,bn)),note('Se describen volumen, calidad y concesión. No se clasifican forecheck, sistema defensivo, entradas ni transición a partir de estos totales.'));
    summary.body.replaceChildren();
    const add=(title,description)=>{const row=node('div','mt-summaryrow');row.append(node('strong','',title),node('p','',description));summary.body.append(row);};
    const summaries=[];
    for(const [side,opposite] of [[direction,other],[other,direction]]){
      const own=getSample(advanced,game,side,period),opp=getSample(advanced,game,opposite,period);
      const ownX=metric(own,'xgf_per60'),oppX=metric(opp,'xgf_per60'),ownGA=metric(own,'xga_per60'),oppGA=metric(opp,'xga_per60');
      let desc='Muestra insuficiente para valorar el encaje.';
      if([ownX,oppX,ownGA,oppGA].every(finite))desc=ownX>oppX&&oppGA>ownGA?
        'Genera más xG que su rival y se enfrenta a la defensa que más xG permite de las dos. Señal descriptiva favorable.':
        ownX<oppX&&oppGA<ownGA?'Genera menos xG y se enfrenta a la defensa que menos xG permite de las dos. Mayor resistencia en este cruce.':
        'Señales mixtas entre producción propia y concesión rival.';
      summaries.push(desc);add(name(game[side+'Team'])+' ataca',desc);
    }
    add('PP / PK',`PP de ${an}: ${fmt(P('pp_pct'),1)}%. PK de ${bn}: ${fmt(pk,1)}%. Valorar también los goles/xG y las oportunidades; no se enfrentan esos porcentajes directamente.`);
    const n=Math.min(a?.sample_games??0,b?.sample_games??0);
    add('Límites',`${n<10?'Muestra pequeña. ':''}Rivales previos, porteros y unidades disponibles pueden cambiar el encaje. No hay ajuste por fuerza de rivales ni referencia de liga calibrada.`);
    quality.body.replaceChildren();
    for(const message of sourceMessages)quality.body.append(note(message,true));
    if(alignment.length)quality.body.append(note('Ventanas incompatibles entre fuentes: '+alignment.join(', ')+'. Se oculta el cruce PP/PK para evitar mezclarlas.',true));
    for(const [label,x,y,side] of [[an,a,ap,direction],[bn,b,bp,other]]){
      quality.body.append(node('h4','',label));
      quality.body.append(note(`${WINDOWS[period]} · ${x?.sample_games??'—'} PJ · ${fmt(x?.sample_minutes,1)} min 5v5.`));
      quality.body.append(note(`${fmt(finite(y?.totals?.['5on4_seconds'])?y.totals['5on4_seconds']/60:null,1)} min 5v4 · ${fmt(finite(y?.totals?.['4on5_seconds'])?y.totals['4on5_seconds']/60:null,1)} min 4v5 · ${fmt(y?.totals?.pp_opportunities,0)} oportunidades PP · ${fmt(y?.totals?.times_shorthanded,0)} inferioridades.`));
      const shownWarnings=new Set();
      for(const [doc,sample] of [[advanced,x],[special,y]]){
        const frozen=doc?.coverage_retry_preserved?.[String(game.id)];
        if(frozen)quality.body.append(note('Captura conservada tras el inicio. Observada: '+clock(frozen.observed_at)+' · Caracas.'));
        const raw=doc?.games?.[String(game.id)]?.[side]?.periods?.[period];
        for(const warning of raw?.warnings||[])if(!shownWarnings.has(warning)){shownWarnings.add(warning);quality.body.append(note(warning,true));}
        if(!sample)quality.body.append(note('Falta una muestra completa de esta fuente para la ventana seleccionada.',true));
      }
    }
    if(advanced&&special){const issue=inspectMatchupData(advanced,special,{...schedule,games:[game]});if(issue)quality.body.append(note(issue,true));}
    const links=node('p','mt-note');links.append('Fuentes y definiciones: ');
    for(const [i,[title,url]] of [['MoneyPuck','https://moneypuck.com/about.htm'],['NHL','https://www.nhl.com/stats/teams']].entries()){
      if(i)links.append(' · ');const link=node('a','',title);link.href=url;link.target='_blank';link.rel='noopener noreferrer';links.append(link);
    }
    quality.body.append(links,note('Corte exclusivo: antes del '+clock(game.startTimeUTC)+' · Caracas.'),note('5v5 actualizado: '+clock(advanced?.updated_at)+' · PP/PK actualizado: '+clock(special?.updated_at)+' · Caracas.'));
    for(const [label,doc] of [['5v5',advanced],['PP/PK',special]])if(doc&&(!finite(Date.parse(doc.updated_at))||Date.parse(doc.updated_at)>Date.now()+300000||Date.now()-Date.parse(doc.updated_at)>26*3600000))quality.body.append(note(label+': revisar vigencia; fecha inválida, futura o más de 26 horas sin renovar.',true));
    quality.body.append(note('— significa dato ausente, cobertura incompleta o denominador inexistente; un cero con muestra es un cero real.'));
    footer.replaceChildren(note('Archivos actualizados: 5v5 '+clock(advanced?.updated_at)+' · PP/PK '+clock(special?.updated_at)+' · Caracas.'),
      note('Probabilidades y cuota mínima para jugar: apartados posteriores.'));
    const frozen=advanced?.coverage_retry_preserved?.[String(game.id)]||special?.coverage_retry_preserved?.[String(game.id)];
    if(frozen)footer.prepend(note('Captura conservada tras el inicio: '+clock(frozen.observed_at)+' · Caracas.'));
  }
  try{render();}catch(error){content.replaceChildren(note('No se pudo preparar el matchup: '+error.message,true));console.error('Matchup táctico:',error);}
  finally{root.setAttribute('aria-busy','false');}
}
