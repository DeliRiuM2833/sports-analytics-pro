// Helpers puros de forma/superficie y saque/resto (fase 2).
// Los datos vienen de data/tenis/performance.json: agregados derivados
// de TennisMyLife generados por scripts/update_tenis_performance.py.
// El cruce con la jornada de ESPN es por nombre normalizado; si no hay
// cruce exacto se intenta por conjunto de tokens único (ESPN «Zhang
// Shuai» vs fuente «Shuai Zhang»). Sin cruce único: sin datos, nunca
// se inventa un jugador parecido.

const EXTRA_FOLD = {
  ø: 'o', æ: 'ae', ß: 'ss', đ: 'd', ł: 'l', þ: 'th', ð: 'd', œ: 'oe',
};

export function normalizeName(name) {
  const plain = String(name || '')
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .replace(/[øæßđłþðœ]/g, (c) => EXTRA_FOLD[c] || c);
  return plain.replace(/[^a-z0-9]+/g, ' ').trim().replace(/\s+/g, ' ');
}

export function findPlayer(players, espnName) {
  if (!players || !espnName) return null;
  const key = normalizeName(espnName);
  if (players[key]) return players[key];
  const tokens = key.split(' ').sort().join(' ');
  const matches = Object.keys(players)
    .filter((k) => k.split(' ').sort().join(' ') === tokens);
  return matches.length === 1 ? players[matches[0]] : null;
}

export const SURFACE_NAMES = { dura: 'Dura', arcilla: 'Arcilla', grama: 'Grama' };
export const surfaceName = (key) => SURFACE_NAMES[key] || 'Sin confirmar';

export function pct(value) {
  return value == null ? '—' : `${Math.round(value * 100)} %`;
}

export function decimal1(value) {
  return value == null ? '—' : value.toFixed(1).replace('.', ',');
}

export function recordLabel(record) {
  return record ? `${record[0]}-${record[1]}` : '—';
}

export function winShare(record) {
  if (!record || record[0] + record[1] === 0) return null;
  return record[0] / (record[0] + record[1]);
}

export function formRecord(player) {
  const form = player?.form || [];
  const wins = form.filter((m) => m.w).length;
  return [wins, form.length - wins];
}

export function handLabel(player) {
  return { R: 'Diestro/a', L: 'Zurdo/a' }[player?.hand] || null;
}

// Cada fila comparativa: valor numérico comparable, texto para mostrar,
// umbral de «parejo», tema para el «Cómo leerlo» y frases de lectura.
function row(def, a, b, aName, bName) {
  const va = def.get(a);
  const vb = def.get(b);
  const out = {
    label: def.label,
    topic: def.topic,
    aText: va ? va.text : '—',
    bText: vb ? vb.text : '—',
    best: null,
    magnitude: 0,
    reading: 'sin datos de uno de los dos',
  };
  if (!va || !vb || va.value == null || vb.value == null) return out;
  const diff = def.lowerBetter ? vb.value - va.value : va.value - vb.value;
  out.magnitude = Math.abs(diff) / (def.scale || 1);
  if (Math.abs(diff) <= def.close) {
    out.reading = def.closePhrase;
    return out;
  }
  out.best = diff > 0 ? 'a' : 'b';
  out.reading = def.phrase(diff > 0 ? aName : bName);
  return out;
}

const pctValue = (value) => (value == null ? null : { value, text: pct(value) });
const recordValue = (record, withPct = false) => {
  const share = winShare(record);
  if (share == null) return null;
  return {
    value: share,
    text: withPct ? `${recordLabel(record)} · ${pct(share)}` : recordLabel(record),
  };
};
const perMatch = (value) => (value == null ? null
  : { value, text: decimal1(value) });

export function comparisonRows(a, b, aName, bName, surface = null) {
  const defs = [
    { label: 'Récord de temporada', topic: 'el récord de temporada',
      get: (p) => recordValue(p?.rec?.season), close: 0.02,
      closePhrase: 'récord parejo', phrase: (n) => `${n} pierde menos` },
    { label: '% de victorias (temporada)', topic: 'el % de victorias',
      get: (p) => pctValue(winShare(p?.rec?.season)), close: 0.02,
      closePhrase: 'ganan parecido', phrase: (n) => `${n} gana más seguido` },
    ...(surface ? [{
      label: `Récord en ${surfaceName(surface).toLowerCase()} (temporada)`,
      topic: `el récord en ${surfaceName(surface).toLowerCase()}`,
      get: (p) => recordValue(p?.rec?.[surface]), close: 0.03,
      closePhrase: 'parejos en esta superficie',
      phrase: (n) => `esta superficie le sienta mejor a ${n}`,
    }] : []),
    { label: 'Forma últimos 10', topic: 'la forma reciente',
      get: (p) => recordValue(formRecord(p)), close: 0.05,
      closePhrase: 'llegan parecido de forma',
      phrase: (n) => `${n} llega más caliente` },
    { label: 'Puntos de saque ganados', topic: 'los puntos de saque ganados',
      get: (p) => pctValue(p?.srv?.season?.sp), close: 0.01,
      closePhrase: 'saque parejo en puntos',
      phrase: (n) => `${n} gana más con su saque` },
    { label: 'Puntos de resto ganados', topic: 'los puntos de resto ganados',
      get: (p) => pctValue(p?.ret?.season?.rp), close: 0.01,
      closePhrase: 'resto parejo',
      phrase: (n) => `${n} resta mejor` },
    { label: 'Juegos de saque ganados', topic: 'los juegos de saque ganados',
      get: (p) => pctValue(p?.srv?.season?.hold), close: 0.015,
      closePhrase: 'sostienen parecido el saque',
      phrase: (n) => `romperle el saque a ${n} cuesta más` },
    { label: 'Juegos de resto ganados', topic: 'los juegos de resto ganados',
      get: (p) => pctValue(p?.ret?.season?.brk), close: 0.015,
      closePhrase: 'quiebran parecido',
      phrase: (n) => `${n} quiebra más seguido` },
    { label: 'Break points salvados', topic: 'los break points salvados',
      get: (p) => pctValue(p?.srv?.season?.bps), close: 0.03,
      closePhrase: 'parejos bajo presión',
      phrase: (n) => `${n} se defiende mejor en break point` },
    { label: 'Break points convertidos', topic: 'los break points convertidos',
      get: (p) => pctValue(p?.ret?.season?.bpc), close: 0.03,
      closePhrase: 'aprovechan parecido la chance',
      phrase: (n) => `${n} aprovecha más la chance de quiebre` },
    { label: 'Ases por partido', topic: 'los ases por partido',
      get: (p) => perMatch(p?.srv?.season?.ace), close: 0.5, scale: 4,
      closePhrase: 'ases parejos',
      phrase: (n) => `${n} saca más puntos gratis` },
    { label: 'Dobles faltas por partido', topic: 'las dobles faltas',
      get: (p) => perMatch(p?.srv?.season?.df), close: 0.4, scale: 3,
      lowerBetter: true, closePhrase: 'regalan parecido',
      phrase: (n) => `${n} regala menos con el segundo saque` },
    { label: 'Tiebreaks (temporada)', topic: 'los tiebreaks',
      get: (p) => recordValue(p?.vs?.tb, true), close: 0.05,
      closePhrase: 'tiebreaks parejos',
      phrase: (n) => `${n} cierra mejor el set parejo` },
    { label: 'Contra top 10 (temporada)', topic: 'el rendimiento contra top 10',
      get: (p) => recordValue(p?.vs?.top10, true), close: 0.05,
      closePhrase: 'parejos contra la élite',
      phrase: (n) => `${n} rinde más contra top 10` },
  ];
  return defs.map((def) => row(def, a, b, aName, bName));
}

export function serveRows(a, b, aName, bName, period) {
  const get = (field) => (p) => pctValue(p?.srv?.[period]?.[field]);
  const defs = [
    { label: 'Primer saque dentro', topic: 'el % de primer saque',
      get: get('fp'), close: 0.015, closePhrase: 'meten parecido el primero',
      phrase: (n) => `${n} mete más primeros` },
    { label: 'Puntos ganados con 1er saque', topic: 'los puntos con el 1er saque',
      get: get('fw'), close: 0.015, closePhrase: 'primer saque parejo',
      phrase: (n) => `el primer saque de ${n} daña más` },
    { label: 'Puntos ganados con 2do saque', topic: 'los puntos con el 2do saque',
      get: get('sw'), close: 0.015, closePhrase: 'segundo saque parejo',
      phrase: (n) => `${n} protege mejor el segundo saque` },
    { label: 'Puntos de saque ganados', topic: 'los puntos de saque ganados',
      get: get('sp'), close: 0.01, closePhrase: 'saque parejo en puntos',
      phrase: (n) => `${n} gana más con su saque` },
    { label: 'Juegos de saque ganados', topic: 'los juegos de saque ganados',
      get: get('hold'), close: 0.015,
      closePhrase: 'sostienen parecido el saque',
      phrase: (n) => `romperle el saque a ${n} cuesta más` },
    { label: 'Break points salvados', topic: 'los break points salvados',
      get: get('bps'), close: 0.03, closePhrase: 'parejos bajo presión',
      phrase: (n) => `${n} se defiende mejor en break point` },
    { label: 'Ases por partido', topic: 'los ases por partido',
      get: (p) => perMatch(p?.srv?.[period]?.ace), close: 0.5, scale: 4,
      closePhrase: 'ases parejos',
      phrase: (n) => `${n} saca más puntos gratis` },
    { label: 'Dobles faltas por partido', topic: 'las dobles faltas',
      get: (p) => perMatch(p?.srv?.[period]?.df), close: 0.4, scale: 3,
      lowerBetter: true, closePhrase: 'regalan parecido',
      phrase: (n) => `${n} regala menos con el segundo saque` },
  ];
  return defs.map((def) => row(def, a, b, aName, bName));
}

export function returnRows(a, b, aName, bName, period) {
  const get = (field) => (p) => pctValue(p?.ret?.[period]?.[field]);
  const defs = [
    { label: 'Puntos de resto ganados', topic: 'los puntos de resto ganados',
      get: get('rp'), close: 0.01, closePhrase: 'resto parejo',
      phrase: (n) => `${n} resta mejor` },
    { label: 'Contra 1er saque rival', topic: 'el resto contra el 1er saque',
      get: get('r1'), close: 0.015,
      closePhrase: 'parejos contra el primer saque',
      phrase: (n) => `${n} devuelve mejor el primer saque` },
    { label: 'Contra 2do saque rival', topic: 'el resto contra el 2do saque',
      get: get('r2'), close: 0.015,
      closePhrase: 'parejos contra el segundo saque',
      phrase: (n) => `${n} castiga más el segundo saque rival` },
    { label: 'Juegos de resto ganados', topic: 'los juegos de resto ganados',
      get: get('brk'), close: 0.015, closePhrase: 'quiebran parecido',
      phrase: (n) => `${n} quiebra más seguido` },
    { label: 'Break points convertidos', topic: 'los break points convertidos',
      get: get('bpc'), close: 0.03,
      closePhrase: 'aprovechan parecido la chance',
      phrase: (n) => `${n} aprovecha más la chance de quiebre` },
  ];
  return defs.map((def) => row(def, a, b, aName, bName));
}

function joinTopics(items) {
  const texts = items.map((r) => `${r.topic} (${r.aText} vs ${r.bText})`);
  if (texts.length <= 1) return texts.join('');
  return `${texts.slice(0, -1).join(', ')} y ${texts.at(-1)}`;
}

// Párrafo «Cómo leerlo» generado de las mayores ventajas de cada lado.
// Solo describe la tabla: no recomienda apuestas ni declara favorito.
export function howToRead(rows, aName, bName) {
  const usable = rows.filter((r) => r.best);
  if (!usable.length) {
    return 'La tabla viene muy pareja: ningún bloque marca una ventaja '
      + 'clara de un lado, así que el partido se va a decidir en los '
      + 'momentos puntuales (break points y sets parejos) más que en '
      + 'una superioridad sostenida.';
  }
  const top = (side) => usable.filter((r) => r.best === side)
    .sort((x, y) => y.magnitude - x.magnitude).slice(0, 3);
  const aTop = top('a');
  const bTop = top('b');
  const parts = [];
  if (aTop.length) {
    parts.push(`${aName} se apoya en ${joinTopics(aTop)}.`);
  }
  if (bTop.length) {
    parts.push(`${aTop.length ? 'Enfrente, ' : ''}${bName} `
      + `${aTop.length ? 'responde' : 'se apoya'} con ${joinTopics(bTop)}.`);
  }
  const closeCount = rows.filter((r) => !r.best
    && r.reading !== 'sin datos de uno de los dos').length;
  if (closeCount >= 3) {
    parts.push('El resto de la tabla viene parejo: pesa más quién imponga '
      + 'su bloque fuerte que una ventaja general.');
  }
  return parts.join(' ');
}

export function periodLabel(period, surface = null) {
  if (period === 'season') return 'Temporada';
  if (period === 'l10') return 'Últimos 10';
  return `En ${surfaceName(period).toLowerCase()} (temporada)`;
}
