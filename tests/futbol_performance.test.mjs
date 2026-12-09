import test from 'node:test';
import assert from 'node:assert/strict';
import { compareForm } from '../assets/js/futbol/performance.mjs';
const game=(id,day,home='1',away='2',neutral=false)=>({id,start:'2026-12-'+day+'T20:00:00Z',home:{id:home,score:2},away:{id:away,score:1},complete:true,neutral});
const pre=game('a','07'), previous=game('b','05','3','1'), neutral=game('n','03','1','4',true), target=game('target','08'), later=game('future','09');
function fixture(g,m1,m2){return {status:'ok',start:g.start,home:g.home.id,away:g.away.id,
 season:2026,stats:{[g.home.id]:m1,[g.away.id]:m2}};}
const h={goals:2,shots:10,sot:3,xg:1.1}, a={goals:1,shots:8,sot:null,xg:0.5};
const data={competitions:{'eng.1':{games:[pre,previous,neutral,target,later]}}};
const perf={competitions:{'eng.1':{events:{a:fixture(pre,h,a),b:fixture(previous,a,h),n:fixture(neutral,h,a),target:fixture(target,h,a),future:fixture(later,h,a)}}}};
const xg=(g)=>({start:g.start,home_id:g.home.id,away_id:g.away.id,home_score:g.home.score,away_score:g.away.score,
  home:{xg:1.1,shots:12},away:{xg:0.5,shots:7}});
perf.xg={source:'PitchAPI',competitions:{'eng.1':{events:Object.fromEntries([pre,previous,neutral,target,later].map(g=>[g.id,xg(g)]))}}};

test('prepartido excluye el encuentro elegido y los posteriores',()=>{
 const x=compareForm(data,perf,'eng.1',target,'home',5,false);
 assert.equal(x.listed,3);assert.equal(x.metrics.goals.for,2);
 assert.equal(x.metrics.goals.n,3);
});
test('local/visitante excluye sede neutral y condiciones opuestas',()=>{
 const x=compareForm(data,perf,'eng.1',target,'home',5,true);
 assert.equal(x.metrics.goals.n,1);assert.ok(Math.abs(x.metrics.quality.for-1.1/12)<1e-10);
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

test('xG se oculta si cambió el marcador o el proveedor no es PitchAPI',()=>{
 const c=structuredClone(perf);
 c.xg.competitions['eng.1'].events.a.home_score=5;
 assert.equal(compareForm(data,c,'eng.1',target,'home',5,true).metrics.xg.n,0);
 c.xg=structuredClone(perf.xg);c.xg.source='Otro';
 assert.equal(compareForm(data,c,'eng.1',target,'home',5,true).metrics.xg.n,0);
});

test('histórico no usa partidos futuros y solo usa sedes verificadas para el filtro local',async()=>{
 const {compareHistory}=await import('../assets/js/futbol/performance.mjs');
 const home={goals:2,shots:11,sot:4,xg:1.5},away={goals:1,shots:9,sot:3,xg:0.9};
 const row=(g,neutral)=>({start:g.start,home:'t_1',away:'t_2',neutral,status:'verified',metrics:{home,away}});
 const season={source:'PitchAPI',competitions:{'eng.1':{season:'2026/2027',teams:{'1':'t_1','2':'t_2'},events:{
   m1:row(pre,false),m2:row(previous,null),m3:row(later,false)}}}};
 assert.equal(compareHistory({history:season},'eng.1',target,'home',0,false).verified,2);
 assert.equal(compareHistory({history:season},'eng.1',target,'home',0,true).verified,1);
 assert.equal(compareHistory({history:season},'eng.1',target,'home',0,true).metrics.xg.for,1.5);
});
