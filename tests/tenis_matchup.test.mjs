import assert from 'node:assert/strict';
import test from 'node:test';
import {
  findHeadToHead, pairKey, resolveKey, styleCross, styleReading,
} from '../assets/js/tenis/matchup.mjs';

const block = {
  archive_from: 2005,
  players: {
    'ana uno': 'Ana Uno', 'bea dos': 'Bea Dos',
    'shuai zhang': 'Shuai Zhang', 'cora tres': 'Cora Tres',
  },
  pairs: {
    'ana uno|bea dos': {
      a: 'ana uno', b: 'bea dos', w: [3, 2],
      s: { dura: [2, 2], arcilla: [1, 0] },
      last: [{ d: '2026-01-05', t: 'Torneo', s: 'dura', r: 'Final', w: 1, sc: '6-4 6-4' }],
    },
  },
};

const player = (overrides = {}) => ({
  srv: { season: { m: 50, fp: 0.61, fw: 0.74, sw: 0.56, sp: 0.67, hold: 0.87, ace: 5.1, df: 2.4, bps: 0.66 } },
  ret: { season: { m: 50, rp: 0.42, r1: 0.34, r2: 0.56, brk: 0.31, bpc: 0.44 } },
  vs: { tb: [13, 6], decisivo: [8, 3], remonta: [5, 6], cierra: [35, 4] },
  ...overrides,
});
const rival = () => player({
  srv: { season: { m: 50, fp: 0.64, fw: 0.77, sw: 0.53, sp: 0.69, hold: 0.90, ace: 6.8, df: 1.6, bps: 0.71 } },
  ret: { season: { m: 50, rp: 0.40, r1: 0.35, r2: 0.51, brk: 0.28, bpc: 0.40 } },
  vs: { tb: [10, 6], decisivo: [6, 4], remonta: [4, 7], cierra: [40, 2] },
});

test('cara a cara orientado y estados honestos', () => {
  assert.equal(pairKey('bea dos', 'ana uno'), 'ana uno|bea dos');
  const h2h = findHeadToHead(block, 'Bea Dos', 'Ana Uno');
  assert.equal(h2h.status, 'ok');
  assert.deepEqual(h2h.wins, [2, 3]);
  assert.deepEqual(h2h.surfaces.dura, [2, 2]);
  assert.equal(h2h.last[0].winner, 'Bea Dos');
  assert.equal(findHeadToHead(block, 'Ana Uno', 'Cora Tres').status, 'never');
  const unknown = findHeadToHead(block, 'Ana Uno', 'Jugadora Menor');
  assert.equal(unknown.status, 'unknown');
  assert.deepEqual(unknown.missing, ['Jugadora Menor']);
  // Respaldo por tokens único (orden apellido-nombre de ESPN).
  assert.equal(resolveKey(block.players, 'Zhang Shuai'), 'shuai zhang');
});

test('cruce de estilos arma vs debilidad con lectura', () => {
  const cross = styleCross(player(), rival(), 'Ana Uno', 'Bea Dos');
  assert.equal(cross.rows.length, 6);
  assert.match(cross.rows[0].label, /Resto de Ana Uno vs 2do saque de Bea Dos/);
  assert.match(cross.rows[0].weapon, /56 % contra 2do saque/);
  assert.match(cross.rows[0].reading, /grieta principal de Bea Dos/);
  assert.ok(cross.damageA.length >= 2 && cross.damageB.length >= 2);
  assert.match(cross.damageA[0].title, /Resto contra el segundo saque/);
  // Sin agregados de uno: no se inventa.
  assert.equal(styleCross(player(), null, 'Ana Uno', 'Bea Dos'), null);
});

test('cómo leerlo incorpora el cara a cara sin que mande', () => {
  const h2h = findHeadToHead(block, 'Ana Uno', 'Bea Dos');
  const text = styleReading(player(), rival(), 'Ana Uno', 'Bea Dos', h2h, 'dura');
  assert.match(text, /serie 3-2 para Ana Uno/);
  assert.match(text, /2-2 en dura/);
  assert.match(text, /no manda sobre el cruce de estilos/);
  const never = styleReading(player(), rival(), 'Ana Uno', 'Bea Dos',
    { status: 'never' }, 'dura');
  assert.match(never, /Sin cruces guardados/);
});
