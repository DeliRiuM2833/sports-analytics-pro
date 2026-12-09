import assert from 'node:assert/strict';
import test from 'node:test';
import {tacticalForm} from '../assets/js/futbol/tactics.mjs';
const g={start:'2026-12-04',home:{id:'1'},away:{id:'2'}};
const finals={m_1:{start:'2026-12-03',home:'t_h',away:'t_a',status:'verified',metrics:{home:{goals:1},away:{goals:2}}},
 m_2:{start:'2026-12-04',home:'t_a',away:'t_h',status:'verified',metrics:{home:{goals:9},away:{goals:9}}},
 m_3:{start:'2026-12-02',home:'t_a',away:'t_h',status:'verified',metrics:{home:{goals:1},away:{goals:0}}}};
const group={season:'2026/2027',league_id:'l_test'};
const h={source:'PitchAPI',competitions:{e:{...group,events:finals,teams:{1:'t_h',2:'t_a'}}}};
const m={...finals.m_1,regulation:true,metrics:{home:{open_xg:0},away:{open_xg:1,yellow_cards:2}}};
const t={source:'PitchAPI',schema_version:1,competitions:{e:{...group,events:{m_1:m,m_2:{...m,...finals.m_2},m_3:{...m,start:'2026-12-02'}}}}};
test('usa orden visitante/local, cero explícito y solo partidos anteriores; rechaza cruces de identidad',()=>{
 const r=tacticalForm(h,t,'e',g,5);
 assert.deepEqual(r.home.stats.open_xg,{for:0,against:1,n:1});
 assert.deepEqual(r.away.stats.open_xg,{for:1,against:0,n:1});
 assert.deepEqual(r.away.stats.yellow_cards,{for:null,against:null,n:0});
 assert.equal(r.meetings.length,2);
});
test('separa competiciones, temporadas y tamaños de muestra',()=>{
 assert.equal(tacticalForm(h,t,'x',g,5),null);
 const r=tacticalForm(h,t,'e',g,1);assert.equal(r.home.sample,1);
 assert.equal(tacticalForm(h,null,'e',g,1).home.stats.open_xg.n,0);
});
