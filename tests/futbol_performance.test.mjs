import test from 'node:test';
import assert from 'node:assert/strict';
import { compareForm } from '../assets/js/futbol/performance.mjs';
const game=(id,day,home='1',away='2',neutral=false)=>({id,start:'2026-12-'+day+'T20:00:00Z',home:{id:home},away:{id:away},complete:true,neutral});
const pre=game('a','07'), previous=game('b','05','3','1'), neutral=game('n','03','1','4',true), target=game('target','08'), later=game('future','09');
function fixture(g,m1,m2){return {status:'ok',start:g.start,home:g.home.id,away:g.away.id,
 season:2026,stats:{[g.home.id]:m1,[g.away.id]:m2}};}
const h={goals:2,shots:10,sot:3,xg:1.1}, a={goals:1,shots:8,sot:null,xg:0.5};
const data={competitions:{'eng.1':{games:[pre,previous,neutral,target,later]}}};
const perf={competitions:{'eng.1':{events:{a:fixture(pre,h,a),b:fixture(previous,a,h),n:fixture(neutral,h,a),target:fixture(target,h,a),future:fixture(later,h,a)}}}};
test('prepartido excluye el encuentro elegido y los posteriores',()=>{
 const x=compareForm(data,perf,'eng.1',target,'home',5,false);
 assert.equal(x.listed,3);assert.equal(x.metrics.goals.for,2);
 assert.equal(x.metrics.goals.n,3);
});
test('local/visitante excluye sede neutral y condiciones opuestas',()=>{
 const x=compareForm(data,perf,'eng.1',target,'home',5,true);
 assert.equal(x.metrics.goals.n,1);assert.ok(Math.abs(x.metrics.quality.for-0.11)<1e-10);
});
test('sin par completo no se rellena con cero',()=>{
 const x=compareForm(data,perf,'eng.1',target,'home',5,false);
 assert.deepEqual(x.metrics.sot,{for:null,against:null,n:0});
 assert.equal(x.metrics.xg.n,3);
});
test('una ficha no coincide si sus equipos o fecha cambiaron',()=>{
 const copy=structuredClone(perf);copy.competitions['eng.1'].events.a.home='x';
 assert.equal(compareForm(data,copy,'eng.1',target,'home',5,true).metrics.goals.n,0);
});
