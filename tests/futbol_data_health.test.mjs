import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  DATA_BLOCKS, ageLabel, blockState, extractUpdatedAt, formatCaracas,
  freshness, loadDataHealth, renderDataHealth,
} from '../assets/js/futbol/data-health.mjs';

const NOW = Date.parse('2026-12-14T22:39:00-04:00');
const hoursAgo = h => new Date(NOW - h * 3600000).toISOString();

test('Bloques: los seis de la ficha, sin repetir archivos', () => {
  assert.deepEqual(DATA_BLOCKS.map(b => b.label), [
    'Contexto y calendario', 'Rendimiento e historial', 'Alineaciones y bajas',
    'Cruce táctico', 'Jugadores y porteros', 'Pronósticos',
  ]);
  const paths = DATA_BLOCKS.flatMap(b => b.sources.map(s => s.path));
  assert.equal(new Set(paths).size, paths.length);
  for (const block of DATA_BLOCKS) assert.ok(block.maxAgeHours > 0);
});

test('Frescura: dentro del umbral es fresco y pasado el umbral es viejo', () => {
  assert.equal(freshness(hoursAgo(29), 30, NOW).state, 'fresh');
  assert.equal(freshness(hoursAgo(30), 30, NOW).state, 'fresh');
  assert.equal(freshness(hoursAgo(31), 30, NOW).state, 'stale');
  assert.equal(freshness(hoursAgo(5), 4, NOW).label, 'Viejo');
});

test('Sin fecha usable no se inventa: falta, es inválida o es futura', () => {
  for (const value of [null, undefined, '', 'ayer', 12345]) {
    assert.equal(freshness(value, 30, NOW).state, 'unknown');
  }
  const future = new Date(NOW + 3600000).toISOString();
  assert.equal(freshness(future, 30, NOW).state, 'unknown');
  assert.equal(formatCaracas('no-es-fecha'), 'Sin fecha verificable');
  assert.equal(ageLabel(null, NOW), '');
});

test('Formato en hora de Caracas y edad legible', () => {
  // 12:27 UTC = 8:27 a. m. en Caracas (UTC−04:00).
  const text = formatCaracas('2026-12-14T12:27:18.460195+00:00');
  assert.match(text, /14/);
  assert.match(text, /2026/);
  assert.match(text, /8:27/);
  assert.equal(ageLabel(hoursAgo(0.5), NOW), 'hace 30 min');
  assert.equal(ageLabel(hoursAgo(3.5), NOW), 'hace 3 h 30 min');
  assert.equal(ageLabel(hoursAgo(50), NOW), 'hace 2 días y 2 h');
});

test('extractUpdatedAt lee la primera fecha del archivo', () => {
  assert.equal(
    extractUpdatedAt('{"schema_version":1,"source":"ESPN","updated_at":"2026-12-14T12:27:18+00:00","x":{"updated_at":"2020-01-01T00:00:00Z"}}'),
    '2026-12-14T12:27:18+00:00',
  );
  assert.equal(extractUpdatedAt('{"schema_version":1}'), null);
  assert.equal(extractUpdatedAt(null), null);
});

test('El bloque hereda el peor estado de sus archivos', () => {
  const block = DATA_BLOCKS.find(b => b.id === 'performance');
  const ok = updatedAt => ({ok: true, updatedAt});
  const fresh = new Map(block.sources.map(s => [s.path, ok(hoursAgo(2))]));
  assert.equal(blockState(block, fresh, NOW).state, 'fresh');

  const oneStale = new Map(fresh);
  oneStale.set('data/futbol/xg.json', ok(hoursAgo(24 * 5)));
  assert.equal(blockState(block, oneStale, NOW).state, 'stale');

  const oneUnknown = new Map(oneStale);
  oneUnknown.set('data/futbol/history.json', ok(null));
  assert.equal(blockState(block, oneUnknown, NOW).state, 'unknown');

  const oneMissing = new Map(oneUnknown);
  oneMissing.set('data/futbol/performance.json', {ok: false, updatedAt: null});
  const result = blockState(block, oneMissing, NOW);
  assert.equal(result.state, 'error');
  assert.equal(result.label, 'No cargó');
});

// DOM mínimo para probar el render sin navegador.
function fakeDocument() {
  const make = tag => ({
    tag, children: [], className: '', textContent: '',
    append(...nodes) { this.children.push(...nodes); },
    replaceChildren(...nodes) { this.children = nodes; },
  });
  return {
    createElement: make,
    createTextNode: text => ({tag: '#text', textContent: text, children: []}),
  };
}
const textOf = node => [node.textContent, ...node.children.map(textOf)].join(' ');

test('Render: insignia por bloque y aviso si un archivo no cargó', () => {
  globalThis.document = fakeDocument();
  const root = document.createElement('div');
  const results = new Map();
  for (const block of DATA_BLOCKS) {
    for (const source of block.sources) {
      results.set(source.path, {ok: true, updatedAt: hoursAgo(1)});
    }
  }
  results.set('data/futbol/lineups.json', {ok: false, updatedAt: null});
  results.set('data/futbol/tactics.json', {ok: true, updatedAt: hoursAgo(24 * 5)});
  renderDataHealth(root, results, NOW);
  const text = textOf(root);
  assert.match(text, /Contexto y calendario/);
  assert.match(text, /Fresco/);
  assert.match(text, /Alineaciones y bajas/);
  assert.match(text, /No cargó/);
  assert.match(text, /no cargó este archivo/);
  assert.match(text, /Cruce táctico/);
  assert.match(text, /Viejo/);
  assert.match(text, /hora de Caracas/);
});

test('Carga: pide el inicio con Range y respalda si no trae fecha', async () => {
  globalThis.document = fakeDocument();
  const root = document.createElement('div');
  const calls = [];
  const fetchFn = async (path, options) => {
    calls.push([path, options]);
    if (path.endsWith('lineups.json')) return {ok: false, status: 404, text: async () => ''};
    if (options.headers?.Range && path.endsWith('tactics.json')) {
      // Tramo sin fecha: debe descargar el archivo completo.
      return {ok: true, status: 206, text: async () => '{"schema_version":1,'};
    }
    const body = `{"updated_at":"${hoursAgo(1)}"}`;
    return {ok: true, status: options.headers?.Range ? 206 : 200, text: async () => body};
  };
  const results = await loadDataHealth(root, fetchFn, NOW);
  assert.equal(results.get('data/futbol/context.json').ok, true);
  assert.equal(results.get('data/futbol/tactics.json').updatedAt, hoursAgo(1));
  assert.equal(results.get('data/futbol/lineups.json').ok, false);
  assert.ok(calls.some(([path, o]) => path.endsWith('tactics.json') && !o.headers?.Range));
  assert.match(textOf(root), /Estado|Contexto y calendario/);
});
