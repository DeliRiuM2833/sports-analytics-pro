import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
const raw = readFileSync(new URL('../assets/js/lineups-health.js', import.meta.url));
const { inspectLineups } = await import(`data:text/javascript;base64,${raw.toString('base64')}`);
const clock = Date.parse('2026-11-13T22:30:00Z');
const gid = '2026020310';
const game = {id:Number(gid),startTimeUTC:'2026-11-14T02:00:00Z',awayTeam:{id:3},homeTeam:{id:23}};
const schedule = {date:'2026-11-13',games:[game]};
const captured = '2026-11-13T22:25:00Z';
function group(key, count) {
  const players=Array.from({length:count},(_,i)=>({player_id:`${key}-${i}`,name:`Jugador ${i}`,identity_status:'matched'}));
  return {group:key,status:'projected',players,support_count:2,versions:['Daily Faceoff','NHL'].map(provider=>({
    provider,can_compare:true,players:structuredClone(players),origin:`https://${provider}.example/report`,explicitly_confirmed:false,game_match_verified:false}))};
}
function document() {
  const pair={game_id:gid,start_time_utc:game.startTimeUTC,status:'pregame_snapshot',observed_at:captured,frozen:false};
  for(const side of ['away','home'])pair[side]={team_id:game[`${side}Team`].id,players:{'1':{name:'Jugador'}},lineup_status:'projected',injuries:[],
    sources:['ESPN','NHL','Daily Faceoff'].map(provider=>({provider,status:'observed',checked_at:captured,reported_at:null})),
    groups:['f1','f2','f3','f4','d1','d2','d3'].map(key=>group(key,key[0]==='f'?3:2)),special_units:['pp1','pp2','pk1','pk2'].map(key=>group(key,key[1]==='p'?5:4))};
  return {schema_version:1,mode:'production',date:schedule.date,games:{[gid]:pair}};
}
assert.equal(inspectLineups(document(),schedule,clock),null);
for(const [reason,change] of [
  ['captura inexistente',p=>{p.status='no_pregame_snapshot';}],
  ['equipo incorrecto',p=>{p.away.team_id=999;}],
  ['fuente duplicada',p=>{p.away.sources[1].provider='ESPN';}],
  ['consulta después del inicio',p=>{p.away.sources[0].checked_at='2026-11-14T02:01:00Z';}],
  ['publicación posterior a consulta',p=>{p.away.sources[0].reported_at='2026-11-13T22:26:00Z';}],
  ['confirmación sin anuncio',p=>{p.away.groups[0].status='confirmed';}],
  ['recuento de fuentes inflado',p=>{p.away.groups[0].support_count=3;}],
  ['pareja defensiva ausente',p=>{p.away.groups.pop();}],
  ['jugador repetido',p=>{p.away.groups[0].players[1].player_id=p.away.groups[0].players[0].player_id;}],
  ['captura vencida pese a archivo reciente',p=>{p.observed_at='2026-11-13T21:00:00Z';}],
]) {
  const data=document();change(data.games[gid]);assert.ok(inspectLineups(data,schedule,clock),reason);
}
const discrepancy=document();discrepancy.games[gid].away.injuries.push({status:'disputed',identity_status:'matched'});
assert.match(inspectLineups(discrepancy,schedule,clock),/por verificar/);
assert.equal(inspectLineups(document(),schedule,Date.parse('2026-11-14T04:00:00Z')),null,'La captura previa sigue siendo válida al congelarse');
assert.ok(inspectLineups({...document(),mode:'candidate_only'},schedule,clock),'No se publica un candidato como producción');
console.log('Alineaciones: vigencia, fuentes, identidades y corte prepartido verificados');
