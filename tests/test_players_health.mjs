import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
const raw=readFileSync(new URL('../assets/js/players-health.js',import.meta.url));
const {inspectPlayers,inspectPlayerPair}=await import(`data:text/javascript;base64,${raw.toString('base64')}`);
const f=JSON.parse(readFileSync(new URL('./fixtures/players-ui.json',import.meta.url)));
const clock=Date.parse(f.clock), gid=String(f.schedule.games[0].id);
assert.match(inspectPlayers(f.data,f.schedule,clock),/Cobertura parcial: 1 ventanas/);
const baseline=structuredClone(f.data);delete baseline.games['2026020311'].home.players['8479353'];
assert.equal(inspectPlayers(baseline,f.schedule,clock),null,'Sin apariciones y cero minutos no son datos ausentes');
assert.equal(inspectPlayers(baseline,f.schedule,clock+24*3600000),null,'Se conserva la captura prepartido tras el inicio');
for(const [title,mutate] of [
  ['versión antigua',d=>{d.calculation_version=1;}],
  ['descarga global limitada',d=>{Object.values(d.sources)[0].nhl_summary.scope='global';}],
  ['otra identidad',d=>{d.games[gid].away.team_id=999;}],
  ['captura posterior',d=>{d.games[gid].observed_at=f.schedule.games[0].startTimeUTC;}],
  ['falsa renovación',d=>{d.games[gid].observed_at='2026-11-12T12:00:00Z';}],
  ['falta de muestra con ceros',d=>{d.games[gid].away.players['8483669'].periods.season.situations.general.totals.shots=0;}],
  ['porcentaje de prop alterado',d=>{const p=Object.values(d.games[gid].away.players).find(p=>p.periods.last5.sample_appearances);p.periods.last5.frequencies.shots[0].historical_frequency=.123;}],
  ['promedio alterado',d=>{const p=Object.values(d.games[gid].away.players).find(p=>p.periods.last5.sample_appearances);p.periods.last5.situations.general.metrics.shots_per_appearance=999;}],
  ['cero inventado en campo incompleto',d=>{const p=d.games['2026020311'].home.players['8479353'];p.periods.season.situations.general.totals.ixg=0;}],
]) {const d=structuredClone(f.data);mutate(d);const result=inspectPlayers(d,f.schedule,clock);assert.ok(result,title);assert.doesNotMatch(result,/^Cobertura parcial:/,title);}
const missing=structuredClone(f.data);missing.games[gid].status='no_pregame_snapshot';
assert.match(inspectPlayers(missing,f.schedule,clock),/Sin captura/);
assert.equal(inspectPlayerPair(f.data.games[gid],f.schedule.games[0],clock),null);
console.log('Rendimiento individual: corte, muestras, valores ausentes, cobertura y frecuencias comprobados');
