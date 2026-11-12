import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
const raw = readFileSync(new URL('../assets/js/goalie-starters-health.js', import.meta.url));
const { inspectGoalieStarters } = await import(`data:text/javascript;base64,${raw.toString('base64')}`);
Date.now = () => Date.parse('2026-11-11T23:35:00Z');
const id = '2026020293';
const queried = '2026-11-11T23:30:00Z';
const schedule = { games: [{ id: Number(id), startTimeUTC: '2026-11-12T00:00:00Z',
  awayTeam: { id: 14 }, homeTeam: { id: 7 } }] };
const row = team => ({ team_id: team, status: 'confirmed', goalie_name: 'Portero de prueba',
  player_id: '8476883', identity_status: 'matched', status_reason: null,
  checked_at: queried, reported_at: '2026-11-11T21:00:00Z' });
const valid = { schema_version: 1, source: { name: 'Daily Faceoff' },
  coverage_verified: true, identity_verified: true,
  games: { [id]: { status: 'ok', source_status: 'ok',
    reference_start_time_utc: schedule.games[0].startTimeUTC,
    checked_at: queried, frozen: false, away: row(14), home: row(7) } } };
assert.equal(inspectGoalieStarters(valid, schedule), null);
for (const [label, mutate] of [
  ['identidad sin resolver', p => { p.away.player_id = null; p.away.identity_status = 'unmatched'; }],
  ['equipo incorrecto', p => { p.away.team_id = 99; }],
  ['listado ausente', p => { p.source_status = 'no_listing'; }],
  ['publicación futura', p => { p.away.reported_at = '2026-11-12T00:01:00Z'; }],
  ['consulta antigua', p => { p.checked_at = '2026-11-11T22:00:00Z'; }],
  ['sin captura previa', p => { p.status = 'no_pregame_snapshot'; }],
  ['estado desconocido', p => { p.away.status_reason = 'unrecognized_status'; }],
  ['consulta después del inicio', p => { p.checked_at = '2026-11-12T00:01:00Z'; }],
]) {
  const changed = structuredClone(valid); mutate(changed.games[id]);
  assert.ok(inspectGoalieStarters(changed, schedule), label);
}
const pending = structuredClone(valid);
pending.games[id].away = { ...row(14), status: 'pending', player_id: null,
  goalie_name: null, identity_status: 'not_announced', reported_at: null };
assert.equal(inspectGoalieStarters(pending, schedule), null, 'Un titular pendiente es un estado válido');
Date.now = () => Date.parse('2026-11-12T02:00:00Z');
const frozen = structuredClone(valid); frozen.games[id].frozen = true;
assert.equal(inspectGoalieStarters(frozen, schedule), null, 'La captura prepartido conserva su hora original');
console.log('Titulares: 11 comprobaciones correctas de Estado de los datos');
