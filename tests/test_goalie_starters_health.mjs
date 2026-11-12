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
// Contraste nuevo: cada proveedor conserva consulta, identidad y estado.
Date.now = () => Date.parse('2026-11-11T23:35:00Z');
function combined() {
  const data = structuredClone(valid);
  data.source.name = 'ESPN / Daily Faceoff / NHL'; data.verification_version = 2;
  const p = data.games[id]; p.verification_version = 2;
  for (const side of ['away', 'home']) {
    const team = p[side].team_id;
    const source = (provider, status = 'projected') => ({ provider, team_id: team,
      checked_at: queried, available: true, can_vote: true, counted: true, status,
      player_id: p[side].player_id, identity_status: 'matched', reported_at: null,
      reason: null, origin_url: null });
    p[side].sources = [source('ESPN', 'confirmed'), source('Daily Faceoff'),
      { ...source('NHL', 'pending'), can_vote: false, counted: false, player_id: null,
        identity_status: 'not_announced', reason: 'no_starting_goalie_field' }];
    Object.assign(p[side], { verification: 'consensus', support_count: 2,
      confirmation_count: 1, evidence_group_count: 2, independence_verified: false });
  }
  return data;
}
assert.equal(inspectGoalieStarters(combined(), schedule), null);
for (const [label, mutate] of [
  ['fuente vencida bajo una agregación reciente', r => { r.sources[0].checked_at = '2026-11-11T22:00:00Z'; }],
  ['fuente inaccesible', r => { r.sources[0].available = false; }],
  ['publicación posterior a la consulta', r => { r.sources[0].reported_at = '2026-11-11T23:31:00Z'; }],
  ['comparación NHL que intenta votar', r => { r.sources[2].counted = true; }],
  ['votos duplicados del mismo proveedor', r => { r.sources[1].provider = 'ESPN'; }],
  ['recuento de apoyo inflado', r => { r.support_count = 3; }],
  ['confirmación sin evidencia explícita', r => { r.sources[0].status = 'projected'; }],
  ['anuncios en disputa', r => { r.verification = 'disputed'; r.status_reason = 'conflicting_confirmations'; }],
  ['proyección incompatible con confirmación', r => { r.status = 'projected'; }],
  ['mismo anuncio contado dos veces', r => {
    r.sources[0].origin_url = 'https://twitter.com/autor/status/1?x=1';
    r.sources[1].origin_url = 'https://x.com/autor/status/1';
  }],
]) {
  const data = combined(); mutate(data.games[id].away);
  assert.ok(inspectGoalieStarters(data, schedule), label);
}
const projected = combined();
for (const side of ['away', 'home']) {
  const r = projected.games[id][side]; r.status = 'projected'; r.verification = 'consensus_projected';
  r.confirmation_count = 0; r.sources[0].status = 'projected';
}
assert.equal(inspectGoalieStarters(projected, schedule), null, 'Dos proyecciones permanecen previstas');
const shared = combined();
for (const side of ['away', 'home']) {
  const r = shared.games[id][side]; r.verification = 'single_source'; r.evidence_group_count = 1;
  r.sources[0].origin_url = 'https://x.com/autor/status/1'; r.sources[1].origin_url = r.sources[0].origin_url;
}
assert.equal(inspectGoalieStarters(shared, schedule), null, 'El anuncio compartido es una evidencia');
Date.now = () => Date.parse('2026-11-12T02:00:00Z');
const legacy = structuredClone(frozen); legacy.source.name = 'ESPN / Daily Faceoff / NHL'; legacy.verification_version = 2;
assert.equal(inspectGoalieStarters(legacy, schedule), null, 'Compatible con captura DFO congelada antes de migrar');
console.log('Consenso: 15 comprobaciones de fuentes, evidencia y consulta prepartido.');
