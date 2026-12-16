import assert from 'node:assert/strict';
import test from 'node:test';
import {
  comparisonRows, findPlayer, formRecord, howToRead, normalizeName,
  pct, recordLabel, returnRows, serveRows,
} from '../assets/js/tenis/performance.mjs';
import { performanceFreshness } from '../assets/js/tenis/context.mjs';

const player = (overrides = {}) => ({
  n: 'Ana Uno', hand: 'R', rank: 5, last: '2026-05-01',
  form: [{ w: 1 }, { w: 1 }, { w: 0 }],
  rec: { season: [40, 10], dura: [18, 3], arcilla: [15, 4] },
  srv: {
    season: { m: 50, fp: 0.61, fw: 0.74, sw: 0.56, sp: 0.67, hold: 0.87, ace: 5.1, df: 2.4, bps: 0.66 },
    l10: { m: 10, fp: 0.63, fw: 0.76, sw: 0.57, sp: 0.69, hold: 0.89, ace: 5.6, df: 2.1, bps: 0.68 },
    dura: { m: 21, fp: 0.62, fw: 0.75, sw: 0.56, sp: 0.68, hold: 0.88, ace: 5.3, df: 2.3, bps: 0.67 },
  },
  ret: {
    season: { m: 50, rp: 0.42, r1: 0.34, r2: 0.56, brk: 0.31, bpc: 0.44 },
    l10: { m: 10, rp: 0.44, r1: 0.36, r2: 0.58, brk: 0.33, bpc: 0.46 },
    dura: { m: 21, rp: 0.42, r1: 0.34, r2: 0.55, brk: 0.31, bpc: 0.44 },
  },
  vs: { top10: [9, 4], zurdos: [7, 1], tb: [13, 6], decisivo: [8, 3], remonta: [5, 6], cierra: [35, 4] },
  load: { dias: 2, m14: 3, min14: 320 },
  ...overrides,
});

const rival = () => player({
  n: 'Bea Dos',
  form: [{ w: 1 }, { w: 1 }, { w: 1 }],
  rec: { season: [45, 5], dura: [22, 2], arcilla: [13, 2] },
  srv: { season: { m: 50, fp: 0.64, fw: 0.77, sw: 0.53, sp: 0.69, hold: 0.90, ace: 6.8, df: 1.6, bps: 0.71 } },
  ret: { season: { m: 50, rp: 0.40, r1: 0.35, r2: 0.51, brk: 0.28, bpc: 0.40 } },
  vs: { top10: [12, 3], zurdos: [6, 1], tb: [10, 6], decisivo: [6, 4], remonta: [4, 7], cierra: [40, 2] },
});

test('normalización de nombre para el cruce', () => {
  assert.equal(normalizeName('Félix Auger-Aliassime'), 'felix auger aliassime');
  assert.equal(normalizeName('Iga Świątek'), 'iga swiatek');
  assert.equal(normalizeName('  Zhang   Shuai '), 'zhang shuai');
});

test('búsqueda exacta y respaldo por conjunto de tokens único', () => {
  const players = {
    'shuai zhang': { n: 'Shuai Zhang' },
    'carlos alcaraz': { n: 'Carlos Alcaraz' },
  };
  assert.equal(findPlayer(players, 'Carlos Alcaraz').n, 'Carlos Alcaraz');
  // ESPN ordena apellido primero en algunos nombres chinos.
  assert.equal(findPlayer(players, 'Zhang Shuai').n, 'Shuai Zhang');
  assert.equal(findPlayer(players, 'Jugadora Menor'), null);
  // Tokens ambiguos: no se adivina.
  const ambiguous = { 'ana maria': { n: 'Ana Maria' }, 'maria ana': { n: 'Maria Ana' } };
  assert.equal(findPlayer(ambiguous, 'Maria Ana').n, 'Maria Ana');
  assert.equal(findPlayer({ 'a b c': {}, 'c b a': {} }, 'B A C'), null);
});

test('etiquetas de lectura por diferencia', () => {
  const rows = comparisonRows(player(), rival(), 'Ana Uno', 'Bea Dos', 'dura');
  const byLabel = Object.fromEntries(rows.map((r) => [r.label, r]));
  assert.equal(byLabel['Récord de temporada'].best, 'b');
  assert.match(byLabel['Récord de temporada'].reading, /Bea Dos pierde menos/);
  assert.equal(byLabel['Puntos de resto ganados'].best, 'a');
  assert.match(byLabel['Puntos de resto ganados'].reading, /Ana Uno resta mejor/);
  assert.equal(byLabel['Dobles faltas por partido'].best, 'b');
  assert.ok(byLabel['Récord en dura (temporada)']);
  // Sin superficie confirmada no se inventa la fila.
  const noSurface = comparisonRows(player(), rival(), 'Ana Uno', 'Bea Dos', null);
  assert.ok(!noSurface.some((r) => r.label.includes('Récord en')));
  // Jugador no encontrado: sin datos, no parejo.
  const missing = comparisonRows(player(), null, 'Ana Uno', 'Bea Dos', null);
  assert.equal(missing[0].bText, '—');
  assert.match(missing[0].reading, /sin datos/);
});

test('saque y resto por periodo', () => {
  const serve = serveRows(player(), rival(), 'Ana Uno', 'Bea Dos', 'season');
  assert.match(serve.find((r) => r.label === 'Ases por partido').reading,
    /Bea Dos saca más puntos gratis/);
  const last10 = serveRows(player(), player(), 'Ana Uno', 'Ana Uno', 'l10');
  assert.equal(last10[0].aText, '63 %');
  assert.equal(last10[0].best, null);
  const returning = returnRows(player(), rival(), 'Ana Uno', 'Bea Dos', 'season');
  assert.equal(
    returning.find((r) => r.label === 'Contra 2do saque rival').best, 'a');
  // Periodo sin partidos: guiones, no ceros inventados.
  const empty = serveRows(player(), rival(), 'Ana Uno', 'Bea Dos', 'grama');
  assert.equal(empty[0].aText, '—');
});

test('cómo leerlo sale de las mayores ventajas de cada lado', () => {
  const rows = comparisonRows(player(), rival(), 'Ana Uno', 'Bea Dos', 'dura');
  const text = howToRead(rows, 'Ana Uno', 'Bea Dos');
  assert.match(text, /Ana Uno se apoya en/);
  assert.match(text, /Bea Dos responde con/);
  const even = comparisonRows(player(), player(), 'Ana Uno', 'Bea Dos', null);
  assert.match(howToRead(even, 'Ana Uno', 'Bea Dos'), /muy pareja/);
});

test('formato de porcentajes, récord y forma', () => {
  assert.equal(pct(0.642), '64 %');
  assert.equal(pct(null), '—');
  assert.equal(recordLabel([48, 7]), '48-7');
  assert.deepEqual(formRecord(player()), [2, 1]);
});

test('frescura de forma/saque declara el rezago WTA', () => {
  assert.equal(performanceFreshness('2026-12-13', '2026-12-15').label, 'Fresco');
  assert.equal(performanceFreshness('2026-11-22', '2026-12-15').label, 'Con rezago');
  assert.equal(performanceFreshness('2026-09-01', '2026-12-15').label, 'Viejo');
});
