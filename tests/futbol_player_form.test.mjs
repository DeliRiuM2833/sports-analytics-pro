import assert from 'node:assert/strict';
import test from 'node:test';
import {playerForm} from '../assets/js/futbol/player-form.mjs';
const game={start:'2026-12-09T20:00Z',home:{id:'1'},away:{id:'2'}};
const group={season:'2026/2027',league_id:'l_X'};
const rec=(day)=>({start:'2026-12-'+day+'T20:00Z',home:'t_A',away:'t_B',status:'verified'});
const ledger={m_0:rec('10'),m_1:rec('08'),m_2:rec('07'),m_3:rec('06')};
const m=(minutes,metrics,keeper=false)=>({name:'A',team:'t_A',minutes,metrics,keeper});
const rows={m_0:{...ledger.m_0,players:{p_A:m(90,{xg:9})}},
 m_1:{...ledger.m_1,players:{p_A:m(45,{xg:0}),p_G:m(90,{saves:3,faced:4,paired_saves:3},true)}},
 m_2:{...ledger.m_2,players:{p_A:m(80,{}),p_G:m(90,{saves:2},true)}},
 m_3:{...ledger.m_3,away:'t_wrong',players:{p_A:m(90,{xg:9})}}};
const history={source:'PitchAPI',competitions:{e:{...group,teams:{1:'t_A',2:'t_B'},events:ledger}}};
const data={source:'PitchAPI',schema_version:1,competitions:{e:{...group,events:rows}}};
test('respeta identidad y tiempo, no confunde cero con métrica ausente',()=>{
 const f=playerForm(history,data,'e',game,5);
 const a=f.home.players.find(p=>p.id==='p_A');
 const g=f.home.players.find(p=>p.id==='p_G');
 assert.equal(f.home.available,2);
 assert.equal(a.minutes,125);
 assert.deepEqual(a.stats.xg,{sum:0,min:45,n:1});
 assert.deepEqual(g.stop,{saves:3,faced:4,n:1});
 assert.equal(g.stats.saves.sum,5);
});
test('ventanas y competiciones separadas',()=>{
 assert.equal(playerForm(history,data,'x',game,5),null);
 assert.equal(playerForm(history,data,'e',game,1).home.available,1);
});
