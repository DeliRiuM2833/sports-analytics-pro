// Panel «Estado de los datos · Fútbol», equivalente al de NBA
// (assets/js/nba/shared.js renderHealth). Lee el updated_at real de cada
// JSON guardado en data/futbol/ y marca cada bloque como fresco o viejo
// según su umbral. Si un archivo no carga o no trae fecha usable, lo dice:
// nunca se inventa una fecha.
const ZONE = 'America/Caracas';
const HOUR = 3600000;
// Tolerancia para relojes ligeramente adelantados; más allá, la fecha no
// es verificable.
const FUTURE_TOLERANCE_MS = 5 * 60000;

// Umbrales por bloque, según su cadencia de actualización:
// - Bloques diarios (contexto 6:17, historial ~7:07, táctica y jugadores
//   en la mañana): fresco hasta 30 h, como el aviso que ya usa la página
//   para el contexto. Pasado eso, una corrida diaria se perdió o atrasó.
// - Alineaciones: se refrescan cada hora en ventana de partidos, así que
//   4 h sin captura ya es viejo (fuera de ventana se verá viejo, y es verdad:
//   no hay captura reciente).
// - Pronósticos: captura previa al partido, dos veces al día cuando está
//   activo; fresco hasta 24 h.
export const DATA_BLOCKS = [
  {id: 'context', label: 'Contexto y calendario', maxAgeHours: 30,
   note: 'Diario · fresco hasta 30 h',
   sources: [{label: 'Calendario y tabla', path: 'data/futbol/context.json'}]},
  {id: 'performance', label: 'Rendimiento e historial', maxAgeHours: 30,
   note: 'Diario · fresco hasta 30 h',
   sources: [
     {label: 'Rendimiento', path: 'data/futbol/performance.json'},
     {label: 'Historial', path: 'data/futbol/history.json'},
     {label: 'xG', path: 'data/futbol/xg.json'},
   ]},
  {id: 'lineups', label: 'Alineaciones y bajas', maxAgeHours: 4,
   note: 'Cada hora en ventana de partidos · fresco hasta 4 h',
   sources: [{label: 'Alineaciones', path: 'data/futbol/lineups.json'}]},
  {id: 'tactics', label: 'Cruce táctico', maxAgeHours: 30,
   note: 'Diario · fresco hasta 30 h',
   sources: [{label: 'Cruce táctico', path: 'data/futbol/tactics.json'}]},
  {id: 'players', label: 'Jugadores y porteros', maxAgeHours: 30,
   note: 'Diario · fresco hasta 30 h',
   sources: [{label: 'Forma de jugadores', path: 'data/futbol/player-form.json'}]},
  {id: 'forecasts', label: 'Pronósticos', maxAgeHours: 24,
   note: 'Antes del partido · fresco hasta 24 h',
   sources: [{label: 'Pronósticos', path: 'data/futbol/forecasts.json'}]},
];

const STATE_LABELS = {
  fresh: 'Fresco',
  stale: 'Viejo',
  unknown: 'Sin fecha verificable',
  error: 'No cargó',
};
// El estado del bloque es el peor de sus archivos.
const STATE_RANK = {fresh: 0, stale: 1, unknown: 2, error: 3};

export function freshness(updatedAt, maxAgeHours, now = Date.now()) {
  const time = typeof updatedAt === 'string' ? Date.parse(updatedAt) : NaN;
  if (!Number.isFinite(time) || time > now + FUTURE_TOLERANCE_MS) {
    return {state: 'unknown', label: STATE_LABELS.unknown};
  }
  const state = now - time <= maxAgeHours * HOUR ? 'fresh' : 'stale';
  return {state, label: STATE_LABELS[state]};
}

const caracasFormat = new Intl.DateTimeFormat('es-VE', {
  timeZone: ZONE, day: 'numeric', month: 'short', year: 'numeric',
  hour: 'numeric', minute: '2-digit', hour12: true,
});
export function formatCaracas(updatedAt) {
  const time = typeof updatedAt === 'string' ? Date.parse(updatedAt) : NaN;
  return Number.isFinite(time) ? caracasFormat.format(new Date(time)) : STATE_LABELS.unknown;
}

export function ageLabel(updatedAt, now = Date.now()) {
  const time = typeof updatedAt === 'string' ? Date.parse(updatedAt) : NaN;
  if (!Number.isFinite(time) || time > now + FUTURE_TOLERANCE_MS) return '';
  const minutes = Math.max(0, Math.floor((now - time) / 60000));
  if (minutes < 1) return 'hace menos de 1 min';
  if (minutes < 60) return `hace ${minutes} min`;
  const hours = Math.floor(minutes / 60);
  if (hours < 48) {
    const rest = minutes % 60;
    return rest ? `hace ${hours} h ${rest} min` : `hace ${hours} h`;
  }
  const days = Math.floor(hours / 24);
  const restHours = hours % 24;
  const dayText = days === 1 ? '1 día' : `${days} días`;
  return restHours ? `hace ${dayText} y ${restHours} h` : `hace ${dayText}`;
}

// Primer updated_at del texto. En estos JSON es una clave de primer nivel
// al inicio del archivo, así que basta leer el comienzo (ver fetchUpdatedAt).
export function extractUpdatedAt(text) {
  const match = typeof text === 'string'
    ? text.match(/"updated_at"\s*:\s*"([^"]+)"/)
    : null;
  return match ? match[1] : null;
}

// results: Map u objeto path -> {ok, updatedAt}
export function blockState(block, results, now = Date.now()) {
  const get = path => (results instanceof Map ? results.get(path) : results?.[path]);
  const sources = block.sources.map(source => {
    const result = get(source.path);
    if (!result?.ok) return {...source, state: 'error', label: STATE_LABELS.error, updatedAt: null};
    const {state, label} = freshness(result.updatedAt, block.maxAgeHours, now);
    return {...source, state, label, updatedAt: result.updatedAt ?? null};
  });
  const worst = sources.reduce(
    (acc, source) => (STATE_RANK[source.state] > STATE_RANK[acc] ? source.state : acc),
    'fresh',
  );
  return {state: worst, label: STATE_LABELS[worst], sources};
}

const el = (tag, text, cls) => {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (cls) node.className = cls;
  return node;
};

export function renderDataHealth(root, results, now = Date.now()) {
  const grid = el('div', undefined, 'fdh-grid');
  for (const block of DATA_BLOCKS) {
    const {state, label, sources} = blockState(block, results, now);
    const entry = el('article', undefined, 'fdh-entry');
    const head = el('div', undefined, 'fdh-head');
    head.append(el('h3', block.label), el('span', label, `fdh-badge fdh-${state}`));
    entry.append(head, el('p', block.note, 'muted'));
    const list = el('ul', undefined, 'fdh-sources');
    for (const source of sources) {
      const item = el('li');
      item.append(el('strong', `${source.label}: `));
      if (source.state === 'error') {
        item.append(document.createTextNode('no cargó este archivo.'));
      } else if (source.state === 'unknown') {
        item.append(document.createTextNode('sin fecha verificable en el archivo.'));
      } else {
        const age = ageLabel(source.updatedAt, now);
        item.append(document.createTextNode(
          `${formatCaracas(source.updatedAt)} (Caracas)${age ? ` · ${age}` : ''} · ${source.label}`,
        ));
      }
      list.append(item);
    }
    entry.append(list);
    grid.append(entry);
  }
  const note = el('p',
    'Fechas en hora de Caracas, leídas del updated_at de cada archivo guardado. ' +
    '«Viejo» significa que el bloque pasó su umbral; la ficha sigue mostrando la última captura disponible.',
    'muted fdh-note');
  root.replaceChildren(grid, note);
}

// Solo hace falta el updated_at, que va al inicio del JSON: se pide el
// primer tramo con Range para no descargar archivos grandes (player-form
// pesa varios MB) solo para ver su fecha. Si el servidor ignora Range y
// devuelve el archivo completo, se lee igual; si el tramo no trae la
// fecha, se descarga completo como respaldo.
async function fetchUpdatedAt(path, fetchFn) {
  try {
    const head = await fetchFn(path, {cache: 'no-store', headers: {Range: 'bytes=0-4095'}});
    if (head.status === 206) {
      const updatedAt = extractUpdatedAt(await head.text());
      if (updatedAt) return {ok: true, updatedAt};
    } else if (head.ok) {
      return {ok: true, updatedAt: extractUpdatedAt(await head.text())};
    } else {
      return {ok: false, updatedAt: null};
    }
    const full = await fetchFn(path, {cache: 'no-store'});
    if (!full.ok) return {ok: false, updatedAt: null};
    return {ok: true, updatedAt: extractUpdatedAt(await full.text())};
  } catch {
    return {ok: false, updatedAt: null};
  }
}

export async function loadDataHealth(root, fetchFn = fetch, now = Date.now()) {
  const paths = [...new Set(DATA_BLOCKS.flatMap(block => block.sources.map(s => s.path)))];
  const results = new Map(await Promise.all(
    paths.map(async path => [path, await fetchUpdatedAt(path, fetchFn)]),
  ));
  renderDataHealth(root, results, now);
  return results;
}

// Carga diferida: el panel va debajo de la ficha, así que no se descarga
// nada hasta que se acerca a la pantalla. Nunca debe romper la página.
export function initDataHealth(root) {
  if (!root) return;
  const load = () => { loadDataHealth(root).catch(() => {}); };
  if (typeof IntersectionObserver === 'undefined') { load(); return; }
  const observer = new IntersectionObserver(entries => {
    if (entries.some(entry => entry.isIntersecting)) {
      observer.disconnect();
      load();
    }
  }, {rootMargin: '200px'});
  observer.observe(root);
}
