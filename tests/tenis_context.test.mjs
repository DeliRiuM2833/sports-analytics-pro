import assert from 'node:assert/strict';
import test from 'node:test';
import {
  freshness, initials, localDay, rankingLabel, setsLabel, surfaceLabel,
} from '../assets/js/tenis/context.mjs';

test('superficie desconocida se declara sin confirmar', () => {
  assert.equal(surfaceLabel({ surface: null }), 'Superficie sin confirmar');
  assert.equal(surfaceLabel({ surface: { type: 'dura', indoor: true } }),
    'Dura indoor');
  assert.equal(surfaceLabel({ surface: { type: 'arcilla', indoor: false } }),
    'Arcilla');
});

test('frescura por edad', () => {
  const now = Date.parse('2026-12-15T12:00:00Z');
  assert.equal(freshness('2026-12-15T08:00:00Z', now).label, 'Fresco');
  assert.equal(freshness('2026-12-13T12:00:00Z', now).label, 'Con rezago');
  assert.equal(freshness('2026-12-01T12:00:00Z', now).label, 'Viejo');
});

test('iniciales de respaldo sin foto', () => {
  assert.equal(initials('Carlos Alcaraz'), 'CA');
  assert.equal(initials('Iga Swiatek'), 'IS');
});

test('ranking y siembra no se confunden', () => {
  assert.equal(rankingLabel({ ranking: 2, seed: 1 }), 'Ranking #2 · siembra 1');
  assert.match(rankingLabel({ ranking: null, seed: null }), /top 150/);
});

test('marcador por sets con tiebreak', () => {
  assert.equal(setsLabel({ sets: [
    { games: 7, tiebreak: 5 }, { games: 6, tiebreak: null },
  ] }), '7(5) 6');
});

test('día local Caracas', () => {
  assert.equal(localDay('2026-12-16T02:00:00Z'), '2026-12-15');
});
