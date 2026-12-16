import assert from 'node:assert/strict';
import test from 'node:test';
import {
  eloLabel, evaluationLabel, findForecast, findRating,
  forecastReading,
} from '../assets/js/tenis/elo.mjs';

const players = {
  'ana uno': {
    name: 'Ana Uno', elo: 1900.4, matches: 120,
    surfaces: { dura: { elo: 1950.2, matches: 60 } },
  },
  'bea dos': { name: 'Bea Dos', elo: 1750.1, matches: 90, surfaces: {} },
  'cora tres': { name: 'Cora Tres', elo: 1520, matches: 5, surfaces: {} },
};

test('cruce de rating y etiquetas honestas', () => {
  assert.equal(findRating(players, 'Ana Uno').elo, 1900.4);
  assert.equal(findRating(players, 'Desconocida'), null);
  assert.match(eloLabel(players['ana uno'], 'dura'), /Elo 1900/);
  assert.match(eloLabel(players['ana uno'], 'dura'), /1950/);
  assert.match(eloLabel(players['cora tres'], 'dura'), /insuficiente/);
  assert.equal(eloLabel(null, 'dura'), 'sin datos guardados');
});

test('pronóstico solo desde la captura guardada', () => {
  const match = { id: '42', start: '2026-01-11T15:00:00+00:00' };
  const key = `wta:42:${Math.floor(Date.parse(match.start) / 1000)}`;
  const elo = { forecasts: { [key]: { p: [0.62, 0.38] } } };
  assert.deepEqual(findForecast(elo, 'wta', match).p, [0.62, 0.38]);
  assert.equal(findForecast(elo, 'atp', match), null);
  assert.equal(findForecast(null, 'wta', match), null);
  assert.match(
    forecastReading({ p: [0.62, 0.38] }, 'Ana Uno', 'Bea Dos'),
    /Ana Uno/);
  assert.match(
    forecastReading({ p: [0.51, 0.49] }, 'Ana Uno', 'Bea Dos'),
    /parejo/);
});

test('evaluación en lenguaje simple', () => {
  assert.match(evaluationLabel({ overall: { n: 0, days: 0 } }),
    /sin partidos evaluados/);
  const label = evaluationLabel({
    overall: {
      n: 60, days: 12, first_review: true,
      model_brier: 0.21, coin_brier: 0.25,
      ranking: { n: 40, model_brier: 0.2, reference_brier: 0.22 },
    },
  });
  assert.match(label, /60 partidos evaluados/);
  assert.match(label, /0\.2100 contra 0\.2500 de la moneda/);
  assert.match(label, /primer corte de revisión/);
});
