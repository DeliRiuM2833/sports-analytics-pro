import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
const raw = readFileSync(new URL('../assets/js/goalie-health.js', import.meta.url));
const {inspectDanger} = await import(`data:text/javascript;base64,${raw.toString('base64')}`);
const sample = {
  game_ids: ['2026020001'], totals: {ongoal: 13, goals: 2},
  quality: {shot_denominator_verified: true,
    totals: {lowDangerShots: 8, lowDangerGoals: 0, mediumDangerShots: 4,
      mediumDangerGoals: 1, highDangerShots: 3, highDangerGoals: 1},
    danger: {version: 1, coverage_verified: true, status: 'ok',
      game_ids: ['2026020001'], situation: 'all', tiers: {
        low: {attempts: 8, shots_on_goal: 8, goals_against: 0, saves: 8, sv_pct: 100},
        medium: {attempts: 4, shots_on_goal: 3, goals_against: 1, saves: 2, sv_pct: 66.666667},
        high: {attempts: 3, shots_on_goal: 2, goals_against: 1, saves: 1, sv_pct: 50},
      }}},
};
assert.equal(inspectDanger(sample), null, 'Porcentajes basados en tiros a puerta, con muestra visible');
for (const [label, change] of [
  ['sin verificación de disparos', s => {s.quality.shot_denominator_verified = false;}],
  ['archivo de disparos incompleto', s => {s.quality.danger.coverage_verified = false;}],
  ['otra ventana', s => {s.quality.danger.game_ids = ['2026020002'];}],
  ['ventana duplicada', s => {s.quality.danger.game_ids.push('2026020001');}],
  ['intentos empleados como denominador', s => {s.quality.danger.tiers.high.sv_pct = 2/3*100;}],
  ['goles superiores a tiros', s => {s.quality.danger.tiers.high.goals_against = 3;}],
  ['paradas inconsistentes', s => {s.quality.danger.tiers.high.saves = 2;}],
  ['tiros superiores a intentos', s => {s.quality.danger.tiers.high.shots_on_goal = 4;}],
  ['tiros fraccionarios', s => {s.quality.danger.tiers.high.shots_on_goal = 1.5;}],
  ['porcentaje fuera de rango', s => {s.quality.danger.tiers.high.sv_pct = 120;}],
  ['porcentaje no finito', s => {s.quality.danger.tiers.high.sv_pct = NaN;}],
  ['total de tiros diferente del resumen', s => {s.totals.ongoal = 14;}],
  ['total de goles diferente del resumen', s => {s.totals.goals = 3;}],
  ['otra clasificación de peligro', s => {s.quality.totals.highDangerShots = 4;}],
  ['cero apariciones con disparos', s => {s.quality.danger.status = 'no_appearances';}],
]) {
  const changed = structuredClone(sample); change(changed);
  assert.ok(inspectDanger(changed), label);
}
const zero = structuredClone(sample);
zero.totals = {ongoal: 0, goals: 0}; zero.quality.totals = {};
zero.quality.danger.status = 'no_attempts';
for (const tier of ['low', 'medium', 'high']) {
  zero.quality.danger.tiers[tier] = {attempts: 0, shots_on_goal: 0, goals_against: 0, saves: 0, sv_pct: null};
  zero.quality.totals[`${tier}DangerShots`] = 0; zero.quality.totals[`${tier}DangerGoals`] = 0;
}
assert.equal(inspectDanger(zero), null, 'Sin tiros el porcentaje es nulo');
zero.quality.danger.tiers.high.sv_pct = 0;
assert.ok(inspectDanger(zero), 'Cero tiros no se presenta como SV% de 0');
zero.quality.danger.tiers.high.sv_pct = null;
zero.game_ids = []; zero.quality.danger.game_ids = []; zero.quality.danger.status = 'no_appearances';
assert.equal(inspectDanger(zero), null, 'Sin apariciones es una muestra vacía válida');
console.log('SV% por peligro: 19 comprobaciones sintéticas de Estado de los datos.');
