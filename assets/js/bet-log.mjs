import {KEY,SPORTS,MARKETS,STATES,empty,validate,metrics,net,decimalUnits,mergeBackup} from './bet-log-model.mjs?v=7a61f4b20a98';
const $=id=>document.getElementById(id);
const el=(tag,txt,cls)=>{const e=document.createElement(tag);if(txt!=null)e.textContent=txt;if(cls)e.className=cls;return e;};
const usd=v=>v===null?'—':new Intl.NumberFormat('es-VE',{style:'currency',currency:'USD'}).format(v/100);
const pc=v=>v===null?'—':new Intl.NumberFormat('es-VE',{style:'percent',maximumFractionDigits:1}).format(v);
const today=()=>{const parts=new Intl.DateTimeFormat('en',{timeZone:'America/Caracas',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date());const find=k=>parts.find(x=>x.type===k).value;return [find('year'),find('month'),find('day')].join('-');};
const fd=(n,div)=>String(n/div).replace('.',',');
let data=empty(),book='real',editing=null,readOK=true;
function note(t,error=false){$('notice').textContent=t;$('notice').classList.toggle('error',error);}
try{const saved=localStorage.getItem(KEY);if(saved)data=validate(JSON.parse(saved));}
catch{readOK=false;note('No se pudo leer lo que está guardado. No se sobrescribirá el registro.',true);}
function write(d){
 if(!readOK)throw Error('No se puede escribir sin recuperar el registro anterior.');
 validate(d);
 try{localStorage.setItem(KEY,JSON.stringify(d));}catch{throw Error('No se pudo guardar en este navegador. No se cambió el registro.');}
 data=d;
}
function bankField(){const v=data.banks[book];$('bank').value=v===null?'':fd(v,100);}
function controls(){
 const state=$('outcome').value,pending=state==='pending',adj=state==='adjusted';
 $('settled-label').hidden=pending;$('returned-label').hidden=!adj;
 $('settled').required=!pending;$('returned').required=adj;
 $('settled').min=$('placed').value;
 if(!pending&&!$('settled').value)$('settled').value=today();
}
function clear(){
 editing=null;$('ticket').reset();$('placed').value=today();
 $('form-title').textContent='Agregar apuesta';$('save').textContent='Guardar apuesta';$('cancel').hidden=true;controls();
}
function edit(e,settle=false){
 editing=e.id;
 const pair={selection:e.selection,placed:e.placed,sport:e.sport,market:e.market,kind:e.kind,stake:fd(e.stake,100),odds:fd(e.odds,10000),
   outcome:e.outcome,settled:e.settled??'',returned:e.returned===null?'':fd(e.returned,100)};
 for(const [id,v] of Object.entries(pair))$(id).value=v;
 $('form-title').textContent=settle?'Liquidar apuesta':'Editar apuesta';$('save').textContent='Guardar cambios';$('cancel').hidden=false;controls();
 $(settle?'outcome':'selection').focus();
}
function card(label,value,neg=false){
 const box=el('div',null,'metric'+(neg?' negative':''));box.append(el('small',label),el('strong',value));return box;
}
function btn(text,fn){
 const b=el('button',text,'secondary');b.type='button';b.addEventListener('click',fn);return b;
}
function render(){
 const f=$('filter').value,m=metrics(data,book,f);
 $('real').setAttribute('aria-pressed',String(book==='real'));$('sim').setAttribute('aria-pressed',String(book==='sim'));
 $('scope').textContent=(book==='real'?'Apuestas reales':'Apuestas simuladas')+' · '+(f==='all'?'Todos los deportes':SPORTS[f]);
 $('metrics').replaceChildren(card('Ganancia neta',usd(m.gain),m.gain<0),card('ROI sobre lo apostado',pc(m.roi),m.roi<0),
  card('Monto liquidado',usd(m.stake)),card('Dinero pendiente',usd(m.pending)),card('Acierto (ganadas / decididas)',pc(m.hit)),
  card('Ganadas / perdidas',m.made+' / '+m.missed),card('Apuestas liquidadas',String(m.closed)),card('Anuladas',String(m.voids)));
 $('bank-stats').textContent=f!=='all'?'Vuelve a Todos para ver la banca de este registro.':m.bank===null?'Ingresa una banca inicial para ver el saldo teórico y su mayor caída.':
  'Banca teórica: '+usd(m.bank)+' · Retorno sobre banca: '+pc(m.bankReturn)+' · Mayor caída al cierre del día: '+pc(m.drawdown)+'.';
 const rows=data.entries.filter(e=>e.book===book&&(f==='all'||e.sport===f)).slice().reverse().sort((a,b)=>b.placed.localeCompare(a.placed));
 const ledger=$('ledger');ledger.replaceChildren();
 if(!rows.length){ledger.append(el('p','Todavía no hay apuestas para este filtro.','muted'));return;}
 for(const e of rows){
   const line=el('article',null,'ticket-row'),body=el('div',null,'ticket-main'),tools=el('div',null,'actions');
   body.append(el('h3',e.selection),el('p',e.placed+' · '+SPORTS[e.sport]+' · '+MARKETS[e.market]+' · '+(e.kind==='single'?'Simple':'Combinada'),'muted'),
    el('p',STATES[e.outcome]+' · '+usd(e.stake)+' a '+fd(e.odds,10000)+(e.outcome==='pending'?'':' · Neto: '+usd(net(e))),'pill'));
   if(e.outcome==='pending')tools.append(btn('Liquidar',()=>edit(e,true)));
   tools.append(btn('Editar',()=>edit(e)),btn('Eliminar',()=>{
     if(!confirm('¿Eliminar esta apuesta del registro?'))return;
     try{write({...data,entries:data.entries.filter(x=>x.id!==e.id)});if(editing===e.id)clear();render();note('Apuesta eliminada.');}catch(err){note(err.message,true);}
   }));line.append(body,tools);ledger.append(line);
 }
}
for(const id of ['real','sim'])$(id).addEventListener('click',()=>{
 if(book===id)return;book=id;clear();bankField();render();if(readOK)note('Se guarda en este navegador. Descarga un respaldo si cambias de dispositivo.');
});
$('filter').addEventListener('change',render);
$('placed').addEventListener('change',controls);$('outcome').addEventListener('change',controls);
$('cancel').addEventListener('click',clear);
$('ticket').addEventListener('submit',ev=>{
 ev.preventDefault();
 try{
   const outcome=$('outcome').value;
   const id=editing??(globalThis.crypto?.randomUUID?.()??Date.now().toString(36)+'_'+Math.random().toString(36).slice(2));
   const e={id,book,selection:$('selection').value.trim(),placed:$('placed').value,sport:$('sport').value,
    market:$('market').value,kind:$('kind').value,stake:decimalUnits($('stake').value,2),odds:decimalUnits($('odds').value,4),
    outcome,settled:outcome==='pending'?null:$('settled').value,returned:outcome==='adjusted'?decimalUnits($('returned').value,2):null};
   write({...data,entries:editing?data.entries.map(x=>x.id===e.id?e:x):[...data.entries,e]});
   clear();render();note('Apuesta guardada en '+(book==='real'?'Reales.':'Simuladas.'));
 }catch(err){note(err.message,true);}
});
$('bank-form').addEventListener('submit',ev=>{
 ev.preventDefault();try{
   const raw=$('bank').value.trim(),amount=raw?decimalUnits(raw,2):null;
   write({...data,banks:{...data.banks,[book]:amount}});bankField();render();note('Banca inicial actualizada.');
 }catch(err){note(err.message,true);}
});
$('backup').addEventListener('click',()=>{
 if(!readOK)return note('No se puede exportar un registro que no se pudo leer.',true);
 const blob=new Blob([JSON.stringify(data,null,2)],{type:'application/json'}),url=URL.createObjectURL(blob);
 const a=el('a');a.download='Sports-Analytics-Apuestas-'+today()+'.json';a.href=url;a.click();setTimeout(()=>URL.revokeObjectURL(url),1500);
});
$('restore').addEventListener('change',async ev=>{
 const file=ev.target.files?.[0];if(!file)return;
 try{
   if(file.size>5*1024**2)throw Error('El respaldo supera 5 MB.');
   const r=mergeBackup(data,JSON.parse(await file.text()));
   if(!confirm('¿Importar '+r.added+' apuestas nuevas? Se conservan tus registros existentes.'))return;
   write(r.data);bankField();render();note('Respaldo importado: '+r.added+' nuevas y '+r.kept+' ya existentes.');
 }catch(err){note(err instanceof SyntaxError?'El archivo no es un respaldo JSON válido.':err.message,true);}
 finally{ev.target.value='';}
});
clear();bankField();render();
