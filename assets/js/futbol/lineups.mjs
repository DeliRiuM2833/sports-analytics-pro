const clean = value => typeof value==='string' ? value.trim() : '';
const coordsOk = x => Number.isFinite(x) && x>=0 && x<=1;
const sides=['home','away'];
const states={confirmed:'Confirmado',projected:'Proyectado',missing:'Sin datos'};
const crestColors={home:'home',away:'away'};
const dateFormat=new Intl.DateTimeFormat('es-VE',{timeZone:'America/Caracas',day:'numeric',month:'short',hour:'numeric',minute:'2-digit'});
const dom=(tag,text,cls)=>{const node=document.createElement(tag);if(text!==undefined)node.textContent=text;if(cls)node.className=cls;return node;};
export function gameLineup(snapshot,code,game){
 if(snapshot?.schema_version!==1||snapshot.source!=='PitchAPI')return null;
 const row=snapshot.competitions?.[code]?.games?.[game.id];
 if(!row||row.home_id!==game.home.id||row.away_id!==game.away.id||!Number.isFinite(Date.parse(game.start))||Date.parse(row.kickoff)!==Date.parse(game.start))return null;
 return row;
}
export function sideStatus(record){
 if(record?.starters?.length!==11||new Set(record.starters.map(x=>x.id)).size!==11)return 'missing';
 return record.status==='confirmed'||record.status==='projected'?record.status:'missing';
}
export function formationRows(team){
 const digits=clean(team?.formation).split('-').map(Number);
 if(!digits.length||digits.length>5||digits.some(n=>!Number.isInteger(n)||n<=0||n>6)||digits.reduce((n,v)=>n+v,0)!==10||sideStatus(team)==='missing')return [];
 const players=[...team.starters];
 // With a valid grid, the API's starting position IDs order the formation.
 // Do not guess rows when positions are missing or repeated.
 if(players.some(p=>!Number.isInteger(p.slot))||new Set(players.map(p=>p.slot)).size!==11)return [];
 players.sort((a,b)=>a.slot-b.slot);
 return [players.splice(0,1),...digits.map(x=>players.splice(0,x))];
}
export function portraitUrl(map,player){
 const approved=/^https:\/\/cdn\.pitchapi\.dev\/images\/players\/[0-9a-f]{64}\.webp$/;
 if(!player||typeof map?.[player.id]!=='string'||!approved.test(map[player.id]))return null;
 return map[player.id];
}
function dots(team,side,portraits){
 const rows=formationRows(team);
 if(!rows.length)return null;
 const block=dom('div',undefined,'lu-half lu-'+crestColors[side]);
 block.setAttribute('aria-hidden','true');
 const r=side==='away'?[...rows].reverse():rows;
 for(const group of r){
  const line=dom('div',undefined,'lu-line');
  for(const person of group){
   const mark=dom('div',undefined,'lu-mark');
   mark.title=person.name;
   const icon=dom('span',String(person.shirt??'—'),'lu-shirt');
   const url=portraitUrl(portraits,person);
   if(url){
    const image=dom('img',undefined,'lu-portrait');
    image.alt='';image.decoding='async';image.referrerPolicy='no-referrer';
    image.addEventListener('error',()=>image.remove(),{once:true});
    image.src=url;icon.append(image);
   }
   mark.append(icon,dom('small',clean(person.short)||person.name,'lu-name'));
   line.append(mark);
  }
  block.append(line);
 }
 return block;
}
function sideTag(g,side,r){
 const state=sideStatus(r), node=dom('div',undefined,'lu-team');
 const info=dom('div',undefined,'lu-teamname');
 info.append(dom('strong',g[side].name),dom('span',r?.formation||'Formación sin datos','muted'));
 node.append(info,dom('span',states[state],'lu-tag lu-'+state));
 return node;
}
function teamList(g,side,r){
 const box=dom('details',undefined,'lu-list');
 box.append(dom('summary','Ver nombres y suplentes · '+g[side].name));
 if(sideStatus(r)==='missing'){
  box.append(dom('p','No se publicó un once verificable para este equipo.','muted'));
  return box;
 }
 const list=dom('ul');
 for(const p of r.starters)list.append(dom('li',(p.shirt??'—')+' · '+p.name));
 box.append(list);
 if(r.bench?.length){
  const subs=dom('ul');
  for(const p of r.bench)subs.append(dom('li',(p.shirt??'—')+' · '+p.name));
  box.append(dom('strong','Suplentes'),subs);
 }
 return box;
}
export function renderLineups(snap,code,game,{pending=false,failed=false}={}){
 const row=gameLineup(snap,code,game);
 const shell=dom('section',undefined,'lu-block');
 const title=dom('h3','Alineaciones y bajas','lu-heading');
 shell.append(title,dom('p','El once inicial, la formación y las ausencias.', 'muted'));
 if(pending){shell.append(dom('p','Cargando la última captura…','muted'));return shell;}
 if(failed){shell.append(dom('p','No se pudo cargar la captura de alineaciones.', 'muted'));return shell;}
 const grid=dom('div',undefined,'lu-grid'), main=dom('section',undefined,'lu-card'), info=dom('aside',undefined,'lu-card');
 main.append(dom('h4','Once inicial'),sideTag(game,'home',row?.home));
 const pitch=dom('div',undefined,'lu-pitch');
 for(const side of sides){
  const team=row?.[side];
  const diagram=dots(team,side,snap?.portraits);
  if(diagram)pitch.append(diagram);
  else pitch.append(dom('div',sideStatus(team)==='missing'?'Once sin datos':'Posiciones sin datos. Consulta la lista.','lu-empty'));
 }
 main.append(pitch,sideTag(game,'away',row?.away),...sides.map(side=>teamList(game,side,row?.[side])));
 if(sides.some(side=>sideStatus(row?.[side])!=='missing')&&!sides.every(side=>formationRows(row?.[side]).length)){
  main.querySelectorAll('details').forEach((node,i)=>{if(sideStatus(row?.[sides[i]])!=='missing'&&!formationRows(row?.[sides[i]]).length)node.open=true;});
 }
 info.append(dom('h4','Bajas y dudas'));
 for(const side of sides){
  const a=dom('div',undefined,'lu-bajas'), reasons={injury:'Lesión',suspension:'Sanción',doubt:'En duda'};
  a.append(dom('strong',game[side].name));
  if(row?.[side]?.absences?.length){
   const ls=dom('ul');
   for(const p of row[side].absences)if(reasons[p.reason])ls.append(dom('li',p.name+' · '+reasons[p.reason]));
   a.append(ls);
  }else a.append(dom('p','Sin datos de bajas.', 'muted'));
  info.append(a);
 }
 info.append(dom('h4','Árbitro'),dom('p',typeof row?.referee==='string'&&row.referee.trim()?row.referee:'Sin árbitro asignado en la captura.','muted'));
 info.append(dom('h4','Fuente'),dom('p','PitchAPI · única fuente','lu-provider'));
 if(Number.isFinite(Date.parse(row?.observed_at)))info.append(dom('p','Captura: '+dateFormat.format(new Date(row.observed_at))+' (Caracas)','muted'));
 if(row?.phase==='post')info.append(dom('p','Once del partido jugado. No es una captura previa al inicio.','muted'));
 else if(!row)info.append(dom('p','Todavía no hay un once guardado para este partido.','muted'));
 else info.append(dom('p','El estado se indica por separado para cada equipo.','muted'));
 grid.append(main,info);shell.append(grid);
 return shell;
}
