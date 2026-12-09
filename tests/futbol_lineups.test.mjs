import {test} from 'node:test';
import assert from 'node:assert/strict';
import {gameLineup, formationRows, sideStatus,renderLineups} from '../assets/js/futbol/lineups.mjs';
const now='2026-12-09T20:00:00Z';
const game={id:'1',start:now,home:{id:'h',name:'Local'},away:{id:'a',name:'Visita'}};
const xi=Array.from({length:11},(_,i)=>({id:'p'+i,name:'Persona '+i,short:'P'+i,slot:i,shirt:i+1}));
const home={status:'confirmed',formation:'4-3-3',starters:xi,absences:null};
const away={...home,status:'projected'};
const row={kickoff:now,home_id:'h',away_id:'a',phase:'pre',home,away};
const rec={source:'PitchAPI',schema_version:1,competitions:{code:{games:{'1':row}}}};
test('respeta orden de equipos y la hora de la ficha',()=>{
 assert.equal(gameLineup(rec,'code',game),row);
 assert.equal(gameLineup(rec,'code',{...game,start:'2026-12-09T21:00:00Z'}),null);
 assert.equal(gameLineup(rec,'code',{...game,away:game.home}),null);
});
test('once proyectado y confirmado son estados distintos',()=>{
 assert.equal(sideStatus(home),'confirmed');assert.equal(sideStatus(away),'projected');
 assert.equal(sideStatus({...home,starters:xi.slice(1)}),'missing');
 assert.deepEqual(formationRows(home).map(x=>x.length),[1,4,3,3]);
 assert.deepEqual(formationRows({...home,formation:'4-8-3'}),[]);
 assert.deepEqual(formationRows({...home,starters:xi.map(p=>({...p,slot:1}))}),[]);
});
class FakeElement{
 constructor(tag){this.tagName=tag;this.elements=[];this.textContent=''}
 append(...els){this.elements.push(...els)}
 setAttribute(){}
 querySelectorAll(tag){return this.elements.flatMap(e=>[...(e.tagName===tag?[e]:[]),...e.querySelectorAll(tag)])}
 get text(){return this.textContent+this.elements.map(e=>e.text).join(' ')}
}
test('muestra datos faltantes sin convertirlos en ausencia cero',()=>{
 global.document={createElement:tag=>new FakeElement(tag)};
 const out=renderLineups(rec,'code',game);
 assert.match(out.text,/Confirmado/);assert.match(out.text,/Proyectado/);assert.match(out.text,/Sin datos de bajas/);
 assert.doesNotMatch(out.text,/Sin bajas|Lesión/);
 assert.match(renderLineups(null,'code',game).text,/Todavía no hay un once guardado/);
 delete global.document;
});
