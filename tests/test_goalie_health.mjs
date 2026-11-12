// Casos sintéticos. No descarga ni usa datos de producción.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
const source = readFileSync(new URL('../assets/js/goalie-health.js', import.meta.url));
const { inspectGoalies } = await import(`data:text/javascript;base64,${source.toString('base64')}`);
Date.now = () => Date.parse('2026-11-11T15:00:00Z');
const gid = '2026020011';
const ids = ['2026020001'];
const sample = {
  coverage_verified: true, status: 'ok', game_ids: ids,
  totals: { icetime: 3600, ongoal: 20, goals: 1, xGoals: 0 },
  metrics: { gsax: -1, gsax_per60: -1, sv_pct: 95, gaa: 1, xga_per60: 0 },
};
const window = {
  coverage_verified: true, sample_games: 1, starts: 0, relief_appearances: 1,
  game_ids: ids, expected_game_ids: ids, source_game_ids: ids,
  counter_mismatches: {}, unexpected_game_ids: [],
  situations: { all: sample, '5on5': sample, '4on5': sample },
};
const goalie = { id: '7', periods: { season: window, last10: window, last5: window } };
const schedule = { games: [{ id: Number(gid), startTimeUTC: '2026-11-12T00:00:00Z',
  awayTeam: { id: 14 }, homeTeam: { id: 7 } }] };
const valid = {
  schema_version: 1, time_unit: 'seconds', coverage_verified: true,
  games: { [gid]: {
    reference_start_time_utc: '2026-11-12T00:00:00Z', cutoff_exclusive: true,
    cutoff_date: '2026-11-11', observed_at: '2026-11-11T10:00:00Z', frozen: false, status: 'ok',
    away: { team_id: 14, goalies: { '7': goalie } }, home: { team_id: 7, goalies: { '7': goalie } },
  } },
};
assert.equal(inspectGoalies(valid, schedule), null, 'GSAx negativo es válido');
for (const [label, change] of [
  ['otra identidad', d => { d.games[gid].away.goalies['7'].id = '8'; }],
  ['corte incorrecto', d => { d.games[gid].cutoff_date = '2026-11-12'; }],
  ['consulta posterior al inicio', d => { d.games[gid].observed_at = '2026-11-12T01:00:00Z'; }],
  ['plantilla ausente', d => { d.games[gid].away.goalies = {}; }],
  ['cobertura incompleta', d => { d.games[gid].away.goalies['7'].periods.last5.coverage_verified = false; }],
  ['situación ausente', d => { delete d.games[gid].away.goalies['7'].periods.last5.situations['4on5']; }],
  ['IDs duplicados', d => { d.games[gid].away.goalies['7'].periods.last5.game_ids = [ids[0], ids[0]]; }],
  ['SV fuera de rango', d => { d.games[gid].away.goalies['7'].periods.last5.situations.all.metrics.sv_pct = 120; }],
]) {
  const changed = structuredClone(valid); change(changed);
  assert.ok(inspectGoalies(changed, schedule), label);
}
const noShots = structuredClone(valid);
const zero = noShots.games[gid].away.goalies['7'].periods.last5.situations.all;
zero.totals.ongoal = 0; zero.totals.goals = 0;
zero.metrics = { gsax: 0, gsax_per60: 0, sv_pct: null, gaa: 0, xga_per60: 0 };
assert.equal(inspectGoalies(noShots, schedule), null, 'SV% ausente sin tiros no es un error');
const noMinutes = structuredClone(valid);
const missing = noMinutes.games[gid].away.goalies['7'].periods.last5.situations['4on5'];
missing.status = 'no_participation';
missing.totals = { icetime: 0, ongoal: 0, goals: 0, xGoals: 0 };
missing.metrics = Object.fromEntries(Object.keys(missing.metrics).map(k => [k, null]));
assert.equal(inspectGoalies(noMinutes, schedule), null, '0 minutos no equivale a datos ausentes');
missing.metrics.gsax = 0;
assert.ok(inspectGoalies(noMinutes, schedule), 'Sin minutos no se publica rendimiento cero');
const discrepancy = structuredClone(valid);
const affected = discrepancy.games[gid].away.goalies['7'].periods.last5;
affected.metric_source = 'MoneyPuck';
affected.counter_mismatches = { '2026020001': ['ongoal'] };
affected.counter_differences = { '2026020001': {
  ongoal: { moneypuck: 21, nhl: 20, difference: 1, unit: 'tiros' },
} };
assert.match(inspectGoalies(discrepancy, schedule), /Cobertura completa; diferencias NHL\/MoneyPuck/,
  'Una diferencia documentada conserva el aviso amarillo');
const unexplained = structuredClone(discrepancy);
delete unexplained.games[gid].away.goalies['7'].periods.last5.counter_differences;
assert.match(inspectGoalies(unexplained, schedule), /sin trazabilidad/);
const badDate = structuredClone(discrepancy);
badDate.games[gid].away.goalies['7'].periods.last5.counter_mismatches = { '2026020001': ['date'] };
assert.match(inspectGoalies(badDate, schedule), /sin verificar/);
const badDelta = structuredClone(discrepancy);
badDelta.games[gid].away.goalies['7'].periods.last5.counter_differences['2026020001'].ongoal.difference = 99;
assert.match(inspectGoalies(badDelta, schedule), /incompleta/);
console.log('Estado de los datos: 16 comprobaciones correctas');
