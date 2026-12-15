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

import {keyPlayers,probableKeeper,renderPlayerForm} from '../assets/js/futbol/player-form.mjs';
const stat=(sum,min)=>({sum,min,n:2});
const outfield=(id,name,minutes,xg,xag,extra={})=>({id,name,minutes,keeper:false,
 stats:{xg:stat(xg,minutes),...(xag===null?{}:{xag:stat(xag,minutes)}),...extra}});
test('jugadores clave: orden por xG + xG asistido por 90 con muestra mínima',()=>{
 const players=[
  outfield('p_1','Creador',180,0.2,1.0,{goals:stat(0,180),assists:stat(2,180)}),
  outfield('p_2','Goleador',180,1.4,0.2,{goals:stat(2,180),assists:stat(0,180)}),
  outfield('p_3','Revulsivo',45,1.0,1.0),
  outfield('p_4','Sin xG asistido',270,3.0,null),
  {id:'p_5',name:'Portero',minutes:270,keeper:true,stats:{xg:stat(0,270),xag:stat(0,270)}},
  outfield('p_6','Empate con gol',180,0.6,0.6,{goals:stat(1,180),assists:stat(0,180)}),
  outfield('p_7','Empate sin gol',270,0.9,0.9,{goals:stat(0,270),assists:stat(0,270)}),
 ];
 const key=keyPlayers(players);
 assert.deepEqual(key.map(k=>k.player.id),['p_2','p_1','p_6','p_7']);
 assert.ok(Math.abs(key[0].involvement90-0.8)<1e-9);
 assert.equal(keyPlayers(players,2).length,2);
 assert.deepEqual(keyPlayers([]),[]);
});
const xiWith=(keeperId,status='confirmed')=>({status,formation:'4-3-3',
 starters:Array.from({length:11},(_,i)=>({id:i===0?keeperId:'p_x'+i,name:i===0?'Titular Once':'Persona '+i,slot:i===0?11:30+i}))});
const keeperSample=(id,name,minutes)=>({id,name,minutes,keeper:true,stats:{},stop:{saves:0,faced:0,n:0}});
test('portero: titular según alineación cargada, con su estado',()=>{
 const sample=[keeperSample('p_viejo','De Más Minutos',270),keeperSample('p_once','Titular Once',90)];
 const confirmed=probableKeeper(sample,xiWith('p_once'));
 assert.equal(confirmed.kind,'lineup');assert.equal(confirmed.status,'confirmed');
 assert.equal(confirmed.player.id,'p_once');
 const projected=probableKeeper(sample,xiWith('p_once','projected'));
 assert.equal(projected.kind,'lineup');assert.equal(projected.status,'projected');
 const sinMuestra=probableKeeper(sample,xiWith('p_nuevo'));
 assert.equal(sinMuestra.kind,'lineup');assert.equal(sinMuestra.player,null);
 assert.equal(sinMuestra.starter.name,'Titular Once');
});
test('portero: sin once verificable es probable por minutos, no confirmado',()=>{
 const sample=[keeperSample('p_viejo','De Más Minutos',270),keeperSample('p_otro','Suplente',90)];
 assert.deepEqual(probableKeeper(sample,null),{kind:'minutes',player:sample[0]});
 assert.equal(probableKeeper(sample,{status:'confirmed',formation:'4-3-3',starters:[]}).kind,'minutes');
 const sinPosiciones=xiWith('p_once');sinPosiciones.starters=sinPosiciones.starters.map(p=>({...p,slot:1}));
 const unusable=probableKeeper(sample,sinPosiciones);
 assert.equal(unusable.kind,'minutes');assert.equal(unusable.lineupUnusable,true);
 assert.deepEqual(probableKeeper([],null),{kind:'none',player:null});
});
class FakeElement{
 constructor(tag){this.tagName=tag;this.elements=[];this.textContent='';this.className=''}
 append(...els){this.elements.push(...els)}
 setAttribute(){}
 get text(){return this.textContent+' '+this.elements.map(e=>e.text).join(' ')}
}
test('vista: jugadores clave lado a lado y etiqueta honesta del portero',()=>{
 global.document={createElement:tag=>new FakeElement(tag)};
 const day='2026-12-08T20:00Z';
 const hist={source:'PitchAPI',competitions:{e:{...group,teams:{1:'t_A',2:'t_B'},
  events:{m_1:{start:day,home:'t_A',away:'t_B',status:'verified'}}}}};
 const row=(name,team,metrics,keeper=false)=>({name,team,minutes:90,metrics,keeper});
 const snap={source:'PitchAPI',schema_version:1,competitions:{e:{...group,events:{m_1:{start:day,home:'t_A',away:'t_B',players:{
  p_A:row('Estrella Local','t_A',{xg:0.8,xag:0.4,on_target:3,passes:4,goals:1,assists:1}),
  p_G:row('Portero Local','t_A',{saves:3,faced:4,paired_saves:3},true),
  p_B:row('Estrella Visita','t_B',{xg:0.5,xag:0.5,on_target:2,passes:2,goals:0,assists:1}),
  p_H:row('Portero Visita','t_B',{saves:2,faced:3,paired_saves:2},true)}}}}}};
 const match={id:'g1',start:game.start,home:{id:'1',name:'Local FC'},away:{id:'2',name:'Visita FC'}};
 const lineups={source:'PitchAPI',schema_version:1,competitions:{e:{games:{g1:{
  kickoff:game.start,home_id:'1',away_id:'2',phase:'pre',home:xiWith('p_G'),away:null}}}}};
 const out=renderPlayerForm(hist,snap,'e',match,{size:5,side:'both',selected:'',pending:false,
  setSize(){},setSide(){},setSelected(){},lineups});
 assert.match(out.text,/Jugadores clave/);
 assert.match(out.text,/participación en gol esperada por 90/);
 assert.match(out.text,/Estrella Local/);assert.match(out.text,/Estrella Visita/);
 assert.match(out.text,/Titular según alineación cargada · Confirmado/);
 assert.match(out.text,/Probable por minutos recientes, no confirmado/);
 delete global.document;
});
