import fs from 'node:fs';
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { localDay, teamForm } from '../assets/js/futbol/context.mjs';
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
 const mk=(id,start,complete=true)=>({id,start,complete,home:{id:'1',score:3},away:{id:'2',score:0}});
 const picked=mk('picked','2026-12-09T01:00Z',false);
 const input={competitions:{'eng.1':{games:[mk('first','2026-12-04T20:00Z'),mk('cancel','2026-12-07T19:00Z',false),mk('future','2026-12-11T20:00Z')]},'uefa.champions':{games:[mk('uc','2026-12-06T20:00Z')]}}};
 const f=teamForm(input,picked,'1','home',5,'eng.1');
 assert.deepEqual(f.last,['V']);assert.deepEqual(f.split,['V']);assert.equal(f.rest,1);assert.equal(f.load,3);
});
