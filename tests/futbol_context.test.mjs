import fs from 'node:fs';
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { localDay, teamForm, table, card } from '../assets/js/futbol/context.mjs';
const data=JSON.parse(fs.readFileSync(new URL('../data/futbol/context.json',import.meta.url)));
test('La captura contiene partidos y tablas de las nueve competiciones',()=>{
 for(const code of ['eng.1','esp.1','ita.1','ger.1','fra.1','uefa.champions','uefa.europa','uefa.europa.conf','usa.1']){
  const group=data.competitions[code];assert.ok(group?.games.length);assert.ok(group.standings.length);
  const ids=new Set();for(const g of group.games){assert.ok(!ids.has(g.id));ids.add(g.id);assert.notEqual(g.home.id,g.away.id);assert.ok(Number.isFinite(Date.parse(g.start)));}
 }
});
test('Hora de Caracas: un partido al inicio del día UTC pertenece al día anterior',()=>{
 assert.equal(localDay('2026-12-09T02:45:00Z'),'2026-12-08');
});
test('Forma excluye datos posteriores, aplazados y de otras competiciones',()=>{
 const mk=(id,start,complete=true)=>({id,start,complete,home:{id:'1',name:'Uno',score:3},away:{id:'2',name:'Dos',score:0}});
 const picked=mk('picked','2026-12-09T01:00Z',false);
 const input={competitions:{'eng.1':{games:[mk('first','2026-12-04T20:00Z'),mk('cancel','2026-12-07T19:00Z',false),mk('future','2026-12-11T20:00Z')]},'uefa.champions':{games:[mk('uc','2026-12-06T20:00Z')]}}};
 const f=teamForm(input,picked,'1','home',5,'eng.1');
 assert.deepEqual(f.last,['V']);assert.deepEqual(f.split,['V']);assert.equal(f.rest,1);assert.equal(f.load,3);
 assert.deepEqual(f.recent,[{result:'V',opponent:'Dos',scoreFor:3,scoreAgainst:0,venue:'local',start:'2026-12-04T20:00Z'}]);
});
test('Forma de visitante lleva marcador con los goles del equipo primero',()=>{
 const prev={id:'p',start:'2026-12-05T20:00Z',complete:true,neutral:false,
   home:{id:'9',name:'Rival',score:2},away:{id:'1',name:'Uno',score:1}};
 const picked={id:'x',start:'2026-12-09T20:00Z',complete:false,home:{id:'1',name:'Uno'},away:{id:'9',name:'Rival'}};
 const f=teamForm({competitions:{'eng.1':{games:[prev]}}},picked,'1','home',5,'eng.1');
 assert.deepEqual(f.recent,[{result:'D',opponent:'Rival',scoreFor:1,scoreAgainst:2,venue:'visitante',start:'2026-12-05T20:00Z'}]);
});
class FakeElement{
 constructor(tag){this.tagName=tag;this.elements=[];this.textContent='';this.className=''}
 append(...els){this.elements.push(...els)}
 setAttribute(){}
 get text(){return this.textContent+this.elements.map(e=>e.text).join(' ')}
}
function fakeDocument(){
 global.document={createElement:tag=>new FakeElement(tag),
   createTextNode:t=>({textContent:t,elements:[],get text(){return t}})};
}
test('Tabla completa muestra PJ, G, E, P, GF, GC, DG y Pts, con — si falta un campo',()=>{
 fakeDocument();
 try{
  const out=table([{name:'Liga',rows:[
    {id:'x1',name:'Uno',abbr:'UNO',crest:null,rank:1,played:15,won:10,drawn:3,lost:2,gf:30,ga:12,gd:18,points:33},
    {id:'x2',name:'Dos',abbr:'DOS',crest:null,rank:2,played:15,gd:-4,points:20},
  ]}]);
  for(const head of ['Equipo','PJ','G','E','P','GF','GC','DG','Pts'])assert.match(out.text,new RegExp(head));
  assert.match(out.text,/15 10 3 2 30 12 \+18 33/);
  assert.match(out.text,/15 — — — — — -4 20/);
 }finally{delete global.document;}
});
test('Tarjeta de forma lista marcador y rival de cada partido',()=>{
 fakeDocument();
 try{
  const prev={id:'p',start:'2026-12-05T20:00Z',complete:true,neutral:false,
    home:{id:'1',name:'Uno',score:2},away:{id:'9',name:'Rival',score:1}};
  const game={id:'x',start:'2026-12-09T20:00Z',complete:false,
    home:{id:'1',name:'Uno'},away:{id:'9',name:'Rival'}};
  const out=card({competitions:{'eng.1':{games:[prev]}}},game,'home','eng.1',5);
  assert.match(out.text,/2–1 vs\. Rival · local/);
 }finally{delete global.document;}
});
