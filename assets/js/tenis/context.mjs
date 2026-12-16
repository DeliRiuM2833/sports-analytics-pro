// Jornada y contexto de tenis (fase 1) + forma/superficie y
// saque/resto (fase 2) de la maqueta aprobada.
// Jornada: data/tenis/context.json desde ESPN (superficie por tabla
// propia; torneo desconocido = sin confirmar; foto parcial del top 150
// con iniciales de respaldo).
// Forma/saque/resto: data/tenis/performance.json, agregados derivados
// de TennisMyLife (nunca la base cruda). El cruce entre fuentes es por
// nombre normalizado con respaldo por tokens; sin cruce se declara
// «sin datos guardados». La fecha de cada partido guardado es la de
// INICIO de su torneo: forma, carga y descanso son aproximados y WTA
// puede venir con rezago, siempre con su fecha real visible.
// Cruce de estilos (desde los agregados de temporada) y cara a cara
// histórico (data/tenis/matchup-{atp,wta}.json: archivo Sackmann CC BY-NC-SA
// 4.0 + TennisMyLife reciente): fase 3.
// Elo general y por superficie en evaluación (data/tenis/elo.json:
// semilla Sackmann + TennisMyLife, pronóstico capturado antes del
// partido y evaluado contra moneda y favorito por ranking): fase 4,
// sin recomendaciones hasta ganarle consistentemente a la referencia.
import {
  comparisonRows, findPlayer, formRecord, handLabel, howToRead, pct,
  periodLabel, recordLabel, returnRows, serveRows, surfaceName, winShare,
} from './performance.mjs?v=b54354cc6a72';
import {
  findHeadToHead, styleCross, styleReading,
} from './matchup.mjs?v=b54354cc6a72';
import {
  eloLabel, evaluationLabel, findForecast, findRating,
  forecastReading,
} from './elo.mjs?v=b54354cc6a72';

const zone = 'America/Caracas';
const iso = new Intl.DateTimeFormat('en-CA', {
  timeZone: zone, year: 'numeric', month: '2-digit', day: '2-digit',
});
const dateText = new Intl.DateTimeFormat('es-VE', {
  timeZone: zone, weekday: 'short', day: 'numeric', month: 'short',
});
const clock = new Intl.DateTimeFormat('es-VE', {
  timeZone: zone, hour: 'numeric', minute: '2-digit', hour12: true,
});

export const localDay = (x) => iso.format(new Date(x));
export const dayLabel = (day) => dateText.format(new Date(`${day}T12:00:00Z`));
export const timeLabel = (x) => clock.format(new Date(x));

export function initials(name) {
  return String(name || '?').split(/\s+/).filter(Boolean)
    .slice(0, 2).map((w) => w[0].toUpperCase()).join('') || '?';
}

export function surfaceLabel(tournament) {
  const surface = tournament?.surface;
  if (!surface) return 'Superficie sin confirmar';
  const label = { dura: 'Dura', arcilla: 'Arcilla', grama: 'Grama' }[surface.type]
    || surface.type;
  return surface.indoor ? `${label} indoor` : label;
}

// Frescura por edad, como en fútbol: verde hasta 30 h, ámbar hasta
// 72 h y rojo después. Nunca se presenta dato viejo como fresco.
export function freshness(updatedAt, now = Date.now()) {
  const ageHours = (now - Date.parse(updatedAt)) / 3600000;
  if (!Number.isFinite(ageHours)) return { label: 'Sin fecha', tone: 'old' };
  if (ageHours <= 30) return { label: 'Fresco', tone: '' };
  if (ageHours <= 72) return { label: 'Con rezago', tone: 'warn' };
  return { label: 'Viejo', tone: 'old' };
}

// La forma/saque se actualiza por torneos, no por horas: fresco si el
// último torneo con datos empezó hace una semana o menos. WTA suele
// rezagarse y se declara con su fecha real.
export function performanceFreshness(sourceThrough, today = localDay(new Date())) {
  const ageDays = (Date.parse(`${today}T12:00:00Z`)
    - Date.parse(`${sourceThrough}T12:00:00Z`)) / 86400000;
  if (!Number.isFinite(ageDays)) return { label: 'Sin fecha', tone: 'old' };
  if (ageDays <= 7) return { label: 'Fresco', tone: '' };
  if (ageDays <= 45) return { label: 'Con rezago', tone: 'warn' };
  return { label: 'Viejo', tone: 'old' };
}

export function rankingLabel(player) {
  const parts = [];
  if (player.ranking) parts.push(`Ranking #${player.ranking}`);
  if (player.seed) parts.push(`siembra ${player.seed}`);
  if (!parts.length) parts.push('Sin ranking en la captura (top 150)');
  return parts.join(' · ');
}

export function setsLabel(player) {
  if (!player.sets?.length) return '';
  return player.sets.map((s) => (s.tiebreak != null && s.tiebreak !== undefined
    ? `${s.games}(${s.tiebreak})` : `${s.games}`)).join(' ');
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}

function avatar(player, small = false) {
  const box = el('span', small ? 'avatar sm' : 'avatar');
  box.setAttribute('role', 'img');
  box.setAttribute('aria-label', `Foto de ${player.name}`);
  box.append(el('span', '', initials(player.name)));
  if (player.photo) {
    const img = document.createElement('img');
    img.src = player.photo;
    img.alt = '';
    img.loading = 'lazy';
    img.addEventListener('error', () => img.remove());
    box.append(img);
  }
  return box;
}

function init() {
  const state = {
    tour: 'atp', day: null, matchId: null, tab: 'resumen',
    period: 'season', data: null, perf: null, perfError: false,
    h2h: null, h2hError: false, elo: null, eloError: false,
  };
  const gamesBox = document.getElementById('games');
  const matchBox = document.getElementById('match');
  const dayBox = document.getElementById('date');
  const notice = document.getElementById('data-state');
  const healthBox = document.getElementById('tenis-health');
  const updatedBox = document.getElementById('updated');

  const block = () => state.data.tours[state.tour];
  const perfBlock = () => state.perf?.tours?.[state.tour] || null;
  const tournamentOf = (match) => block().tournaments
    .find((t) => t.id === match.tournament_id);
  const days = () => [...new Set(block().matches.map((m) => localDay(m.start)))].sort();
  const perfPlayers = (match) => {
    const players = perfBlock()?.players;
    return match.players.map((p) => findPlayer(players, p.name));
  };

  function healthRows() {
    const fresh = freshness(state.data.updated_at);
    const when = `${dayLabel(localDay(state.data.updated_at))} ${timeLabel(state.data.updated_at)} Caracas`;
    const rows = [
      ['Jornada y ranking (ESPN)', fresh, `capturado ${when}`],
      ['Superficie', { label: 'Tabla propia', tone: 'warn' },
        'torneo desconocido = sin confirmar'],
      ['Ranking', { label: 'Top 150', tone: 'warn' },
        'sin fecha en la fuente; se declara la captura'],
      ['Foto del jugador', { label: 'Parcial', tone: 'warn' },
        'solo parte del top 150; sin foto van iniciales'],
    ];
    for (const tour of ['atp', 'wta']) {
      const name = `Forma y saque/resto ${tour.toUpperCase()} (TennisMyLife)`;
      const perf = state.perf?.tours?.[tour];
      if (perf) {
        rows.push([name, performanceFreshness(perf.source_through),
          `datos hasta el ${dayLabel(perf.source_through)} `
          + '(inicio del último torneo con partidos)'
          + (tour === 'wta' ? '; rezago WTA declarado, no es fresco' : '')]);
      } else if (state.perfError) {
        rows.push([name, { label: 'Sin datos guardados', tone: 'old' },
          'no se pudo cargar performance.json']);
      } else {
        rows.push([name, { label: 'Cargando', tone: 'warn' },
          'cargando los agregados guardados…']);
      }
    }
    for (const tour of ['atp', 'wta']) {
      const name = `Cara a cara ${tour.toUpperCase()} (Sackmann + TennisMyLife)`;
      const block = state.h2h?.tours?.[tour];
      if (block) {
        rows.push([name, performanceFreshness(block.source_through),
          `archivo Sackmann hasta el ${dayLabel(block.archive_through)}, `
          + `con lo reciente hasta el ${dayLabel(block.source_through)} `
          + '(inicio del último torneo con cruces)'
          + (tour === 'wta' ? '; rezago WTA declarado' : '')]);
      } else if (state.h2hError) {
        rows.push([name, { label: 'Sin datos guardados', tone: 'old' },
          'no se pudo cargar matchup-atp/wta.json']);
      } else {
        rows.push([name, { label: 'Cargando', tone: 'warn' },
          'cargando el cara a cara guardado…']);
      }
    }
    rows.push(
      ['Cruce de estilos', { label: 'Calculado', tone: '' },
        'desde los agregados de temporada de forma y saque/resto'],
    );
    for (const tour of ['atp', 'wta']) {
      const name = `Elo ${tour.toUpperCase()} (Sackmann + TennisMyLife)`;
      const block = state.elo?.tours?.[tour];
      if (block) {
        rows.push([name, performanceFreshness(block.source_through),
          `datos hasta el ${dayLabel(block.source_through)} `
          + '(inicio del último torneo con partidos)'
          + (tour === 'wta' ? '; rezago WTA declarado' : '')]);
      } else if (state.eloError) {
        rows.push([name, { label: 'Sin datos guardados', tone: 'old' },
          'no se pudo cargar elo.json']);
      } else {
        rows.push([name, { label: 'Cargando', tone: 'warn' },
          'cargando los ratings guardados…']);
      }
    }
    rows.push(
      ['Pronóstico Elo', { label: 'En evaluación', tone: 'warn' },
        state.elo
          ? evaluationLabel(state.elo.evaluation)
            + ' Sin recomendaciones.'
          : 'captura prepartido contra moneda y ranking, '
            + 'sin recomendaciones'],
    );
    return rows;
  }

  function renderHealthInto(box) {
    box.replaceChildren();
    for (const [name, badge, note] of healthRows()) {
      const row = el('div');
      row.append(el('span', '', name));
      const right = el('span');
      right.append(el('span', `badge ${badge.tone}`.trim(), badge.label),
        document.createTextNode(note));
      row.append(right);
      box.append(row);
    }
  }

  function renderHealth() {
    renderHealthInto(healthBox);
    const when = `${dayLabel(localDay(state.data.updated_at))} ${timeLabel(state.data.updated_at)} Caracas`;
    updatedBox.textContent = `Datos guardados · captura ${when}`;
  }

  function renderGames() {
    const available = days();
    if (!available.includes(state.day)) {
      const today = localDay(new Date());
      state.day = available.find((d) => d >= today) || available.at(-1) || null;
    }
    dayBox.textContent = state.day ? dayLabel(state.day) : 'Sin partidos';
    document.getElementById('prev').disabled =
      !state.day || available.indexOf(state.day) <= 0;
    document.getElementById('next').disabled =
      !state.day || available.indexOf(state.day) >= available.length - 1;
    gamesBox.replaceChildren();
    const matches = block().matches.filter((m) => localDay(m.start) === state.day);
    if (!matches.length) {
      const upcoming = block().tournaments.map((t) => t.name).join(' · ');
      gamesBox.append(el('p', 'muted',
        `Sin partidos de singles con jugadores definidos en la captura. `
        + (upcoming ? `Próximos torneos en la fuente: ${upcoming}.` : '')));
      matchBox.replaceChildren(el('p', 'muted',
        'Sin ficha: todavía no hay partidos definidos en esta rama. '
        + 'En temporada baja la jornada puede quedar vacía sin estar rota.'));
      return;
    }
    if (!matches.some((m) => m.id === state.matchId)) state.matchId = matches[0].id;
    for (const match of matches) {
      const [a, b] = match.players;
      const tournament = tournamentOf(match);
      const button = el('button', `game${match.id === state.matchId ? ' sel' : ''}`);
      button.type = 'button';
      const row = el('span', 'row');
      const avatars = el('span', 'avatars');
      avatars.append(avatar(a, true), avatar(b, true));
      row.append(avatars, el('strong', '',
        `${a.name}${a.ranking ? ` #${a.ranking}` : ''} vs `
        + `${b.name}${b.ranking ? ` #${b.ranking}` : ''}`));
      const score = [setsLabel(a), setsLabel(b)].filter(Boolean).join(' · ');
      button.append(row, el('small', '',
        `${tournament?.name || ''} · ${surfaceLabel(tournament)} · ${match.round}`
        + ` · ${match.time_valid ? `${timeLabel(match.start)} Caracas` : 'hora por confirmar'}`
        + (score ? ` · ${score}` : '')));
      button.addEventListener('click', () => {
        state.matchId = match.id;
        renderGames();
        renderMatch();
      });
      gamesBox.append(button);
    }
  }

  function playerCard(player, perf) {
    const card = el('div', 'player');
    const extra = [handLabel(perf),
      perf ? `últimos 10: ${recordLabel(formRecord(perf))}` : null]
      .filter(Boolean).join(' · ');
    card.append(avatar(player),
      el('div', 'name', player.name),
      el('div', 'rank',
        [rankingLabel(player), player.country,
          player.age ? `${player.age} años` : null, extra || null]
          .filter(Boolean).join(' · ')));
    const sets = setsLabel(player);
    if (sets) card.append(el('div', 'sets', sets));
    return card;
  }

  // Tabla comparativa lado a lado con columna de lectura, como la
  // ficha NBA/NHL: ningún número se quita por la etiqueta.
  function comparisonTable(rows, aName, bName, firstHeader = 'Estadística') {
    const wrap = el('div', 'scroll');
    const table = el('table', 'compare');
    const head = el('tr');
    for (const text of [firstHeader, aName, bName, 'Lectura']) {
      head.append(el('th', '', text));
    }
    table.append(head);
    for (const row of rows) {
      const tr = el('tr');
      tr.append(el('td', '', row.label),
        el('td', row.best === 'a' ? 'best' : '', row.aText),
        el('td', row.best === 'b' ? 'best' : '', row.bText),
        el('td', 'read', row.reading));
      table.append(tr);
    }
    wrap.append(table);
    return wrap;
  }

  function readingBox(title, rows, aName, bName) {
    const box = el('div', 'reading');
    box.append(el('h3', '', title),
      el('p', '', howToRead(rows, aName, bName)));
    return box;
  }

  function manualRow(label, aText, bText, reading, best = null) {
    return { label, aText, bText, reading, best, topic: label, magnitude: 0 };
  }

  function loadRows(pa, pb, aName, bName) {
    const value = (p, field) => (p?.load ? String(p.load[field]) : '—');
    const fewer = (field, phrase, closePhrase) => {
      if (!pa?.load || !pb?.load) return ['sin datos de uno de los dos', null];
      const diff = pa.load[field] - pb.load[field];
      if (diff === 0) return [closePhrase, null];
      return [phrase(diff < 0 ? aName : bName), diff < 0 ? 'a' : 'b'];
    };
    const [diasRead, diasBest] = fewer('dias',
      (n) => `${n} jugó hace menos días según la fuente`,
      'mismo descanso según la fuente');
    const [m14Read, m14Best] = fewer('m14',
      (n) => `${n} trae menos partidos recientes`,
      'carga parecida en partidos');
    const [minRead, minBest] = fewer('min14',
      (n) => `${n} gastó menos minutos recientes`,
      'minutos recientes parecidos');
    return [
      manualRow('Días desde el último torneo registrado',
        value(pa, 'dias'), value(pb, 'dias'), diasRead, diasBest),
      manualRow('Partidos últimos 14 días',
        value(pa, 'm14'), value(pb, 'm14'), m14Read, m14Best),
      manualRow('Minutos últimos 14 días',
        value(pa, 'min14'), value(pb, 'min14'), minRead, minBest),
      manualRow('Último torneo en la fuente',
        pa ? `${pa.form[0]?.t || '—'} · ${dayLabel(pa.last)}` : '—',
        pb ? `${pb.form[0]?.t || '—'} · ${dayLabel(pb.last)}` : '—',
        'fecha de inicio del torneo, aproximada'),
    ];
  }

  function perfNote() {
    const perf = perfBlock();
    if (!perf) return null;
    return el('p', 'muted',
      `Agregados derivados de TennisMyLife (uso personal no comercial; `
      + `no se publica la base cruda). Datos ${state.tour.toUpperCase()} `
      + `hasta el ${dayLabel(perf.source_through)} (inicio del último `
      + `torneo con partidos)`
      + (state.tour === 'wta' ? '; la rama WTA viene con rezago declarado' : '')
      + '. La fecha de cada partido guardado es la de inicio de su '
      + 'torneo, así que forma, carga y descanso son aproximados.');
  }

  // Devuelve [pa, pb] o null si hay que declarar el bloque sin datos.
  function perfOrNote(match, container) {
    if (state.perfError) {
      container.append(el('p', 'muted',
        'Sin datos guardados de forma y saque/resto: no se pudo cargar '
        + 'performance.json. La jornada y el contexto siguen arriba.'));
      return null;
    }
    if (!state.perf) {
      container.append(el('p', 'muted',
        'Cargando forma y saque/resto guardados…'));
      return null;
    }
    const [pa, pb] = perfPlayers(match);
    const missing = match.players.filter((_, i) => ![pa, pb][i]);
    if (missing.length) {
      container.append(el('p', 'muted',
        `Sin datos guardados para ${missing.map((p) => p.name).join(' ni ')}: `
        + 'el cruce con TennisMyLife es por nombre y los torneos menores '
        + 'pueden no estar en la fuente. No se inventa una lectura.'));
    }
    return [pa, pb];
  }


  // Cruce de estilos + cara a cara (fase 3), tras el «Cómo leerlo»
  // general y antes de carga/descanso, como en la maqueta aprobada.
  function renderMatchup(match, tournament, pa, pb) {
    const [a, b] = match.players;
    const surface = tournament?.surface?.type || null;
    matchBox.append(el('h3', '',
      'Cruce de estilos: dónde puede hacer daño cada jugador'));
    matchBox.append(el('p', 'muted',
      'Como el matchup táctico de NBA/NHL: no quién es mejor en '
      + 'general, sino qué arma de cada uno choca contra qué debilidad '
      + 'del otro. El cara a cara de abajo suma contexto a este cruce. '
      + `Números de la temporada ${state.perf?.season || ''}.`));
    const cross = styleCross(pa, pb, a.name, b.name);
    if (!cross) {
      matchBox.append(el('p', 'muted',
        'Sin datos guardados para el cruce de estilos: faltan los '
        + 'agregados de temporada de uno de los dos y no se inventa '
        + 'una lectura.'));
    } else {
      const grid = el('div', 'grid2');
      for (const [name, bullets] of [[a.name, cross.damageA],
        [b.name, cross.damageB]]) {
        const card = el('div', 'card');
        card.append(el('h4', '', `Dónde puede dañar ${name}`));
        const list = el('ul');
        for (const bullet of bullets) {
          const item = el('li');
          item.append(el('strong', '', `${bullet.title}: `),
            document.createTextNode(`${bullet.text}.`));
          list.append(item);
        }
        card.append(list);
        grid.append(card);
      }
      matchBox.append(grid);
      const wrap = el('div', 'scroll');
      const table = el('table');
      const head = el('tr');
      for (const text of ['Cruce', 'Arma', 'Debilidad que ataca', 'Lectura']) {
        head.append(el('th', '', text));
      }
      table.append(head);
      for (const row of cross.rows) {
        const tr = el('tr');
        tr.append(el('td', '', row.label), el('td', '', row.weapon),
          el('td', '', row.weakness), el('td', 'read', row.reading));
        table.append(tr);
      }
      wrap.append(table);
      matchBox.append(wrap);
    }

    matchBox.append(el('h3', '', 'Enfrentamiento directo'));
    let h2h = null;
    if (!state.h2h?.tours?.[state.tour] && state.h2hError) {
      matchBox.append(el('p', 'muted',
        'Sin datos guardados de cara a cara: no se pudo cargar '
        + `matchup-${state.tour}.json.`));
    } else if (!state.h2h?.tours?.[state.tour]) {
      matchBox.append(el('p', 'muted', 'Cargando el cara a cara guardado…'));
    } else {
      h2h = findHeadToHead(state.h2h.tours[state.tour], a.name, b.name);
      if (h2h.status === 'unknown') {
        matchBox.append(el('p', 'muted',
          `Sin datos guardados para ${h2h.missing.join(' ni ')}: el `
          + 'cruce con el historial es por nombre y solo se guardan '
          + 'jugadores de la temporada en curso o la anterior. No se '
          + 'inventa un historial.'));
      } else if (h2h.status === 'never') {
        matchBox.append(el('p', 'muted',
          'Sin cruces guardados entre ambos desde '
          + `${state.h2h.tours[state.tour].archive_from}: sería su `
          + 'primer enfrentamiento en el historial guardado.'));
      } else {
        const [wa, wb] = h2h.wins;
        const bySurface = ['dura', 'arcilla', 'grama']
          .map((key) => {
            const rec = h2h.surfaces[key] || [0, 0];
            return `En ${surfaceName(key).toLowerCase()}: ${rec[0]}-${rec[1]}`;
          }).join(' · ');
        const summary = el('p');
        summary.append(document.createTextNode('Serie total: '),
          el('strong', '', `${a.name} ${wa} – ${wb} ${b.name}`),
          document.createTextNode(` · ${bySurface}`
            + (h2h.last.length
              ? ` · Último cruce: ${h2h.last[0].t}, ganó `
                + `${h2h.last[0].winner} ${h2h.last[0].sc}`
              : '')));
        matchBox.append(summary);
        const wrap = el('div', 'scroll');
        const table = el('table');
        const head = el('tr');
        for (const text of ['Fecha*', 'Torneo', 'Superficie', 'Ronda',
          'Marcador', 'Ganador']) {
          head.append(el('th', '', text));
        }
        table.append(head);
        for (const meeting of h2h.last) {
          const tr = el('tr');
          tr.append(el('td', '', dayLabel(meeting.d)),
            el('td', '', meeting.t),
            el('td', '', meeting.s ? surfaceName(meeting.s) : 'Sin confirmar'),
            el('td', '', meeting.r || '—'),
            el('td', '', meeting.sc || '—'),
            el('td', 'best', meeting.winner));
          table.append(tr);
        }
        wrap.append(table);
        matchBox.append(wrap, el('p', 'muted',
          '* Fecha de inicio del torneo, no del partido. Marcador desde '
          + 'la perspectiva del ganador. Serie desde '
          + `${state.h2h.tours[state.tour].archive_from}; un cruce `
          + 'anterior no aparece.'));
      }
    }
    const reading = styleReading(pa, pb, a.name, b.name, h2h, surface);
    if (reading) {
      const box = el('div', 'reading');
      box.append(el('h3', '', 'Cómo leerlo · cruce de estilos'),
        el('p', '', reading));
      matchBox.append(box);
    }
    if (state.h2h) {
      matchBox.append(el('p', 'muted',
        'Cara a cara derivado del archivo de Jeff Sackmann (espejo '
        + 'Aneeshers/tennis-sackmann-archive), licencia CC BY-NC-SA 4.0, '
        + 'más lo reciente de TennisMyLife (uso personal no comercial); '
        + 'solo agregados derivados, no se publica la base cruda.'));
    }
  }

  // Pronóstico Elo en evaluación (fase 4): probabilidad solo desde la
  // captura prepartido guardada; sin captura se muestran los ratings
  // y se declara, nunca se calcula una probabilidad al vuelo.
  function renderElo(match, tournament) {
    const [a, b] = match.players;
    const surface = tournament?.surface?.type || null;
    matchBox.append(el('h3', '', 'Pronóstico Elo · en evaluación'));
    matchBox.append(el('p', 'muted',
      'Modelo en evaluación, sin recomendaciones: probabilidad '
      + 'capturada antes del partido y comparada contra la moneda y '
      + 'el favorito por ranking. No se activa ninguna decisión '
      + 'hasta que le gane consistentemente a la referencia.'));
    if (state.eloError) {
      matchBox.append(el('p', 'muted',
        'Sin datos guardados de Elo: no se pudo cargar elo.json.'));
      return;
    }
    if (!state.elo) {
      matchBox.append(el('p', 'muted', 'Cargando el Elo guardado…'));
      return;
    }
    const block = state.elo.tours[state.tour];
    const ratings = match.players.map(
      (p) => findRating(block?.players, p.name));
    const forecast = findForecast(state.elo, state.tour, match);
    if (forecast) {
      const summary = el('p');
      summary.append(
        el('strong', '',
          `${a.name} ${pct(forecast.p[0])} – ${pct(forecast.p[1])} `
          + `${b.name}`),
        document.createTextNode(
          ` · capturado el ${dayLabel(localDay(forecast.captured_at))} `
          + `a las ${timeLabel(forecast.captured_at)} Caracas, antes `
          + 'del partido'
          + (forecast.surface
            ? `, con Elo de ${surfaceName(forecast.surface).toLowerCase()}`
            : ', solo con Elo general porque la superficie está sin '
              + 'confirmar')
          + '.'));
      matchBox.append(summary);
      const box = el('div', 'reading');
      box.append(el('h3', '', 'Cómo leerlo · Elo'),
        el('p', '', forecastReading(forecast, a.name, b.name)));
      matchBox.append(box);
    } else if (match.state === 'pre') {
      matchBox.append(el('p', 'muted',
        'Este partido todavía no tiene captura prepartido del modelo '
        + '(se captura con al menos 15 minutos de margen y hasta 3 '
        + 'días antes, solo si ambos tienen Elo suficiente). No se '
        + 'muestra una probabilidad calculada al vuelo.'));
    } else {
      matchBox.append(el('p', 'muted',
        'Este partido no quedó capturado antes de jugarse, así que '
        + 'no tiene pronóstico del modelo ni entra en la evaluación.'));
    }
    const rows = match.players.map((player, i) => manualRow(
      player.name,
      eloLabel(ratings[i], surface),
      forecast
        ? `captura: Elo efectivo `
          + `${Math.round(forecast.players[i].elo_effective)}`
        : 'sin captura',
      ratings[i] ? 'historial desde 2015' : 'sin cruce por nombre',
    ));
    matchBox.append(comparisonTable(rows, 'Elo guardado',
      'En la captura', 'Jugador'));
    matchBox.append(el('p', 'muted',
      `${evaluationLabel(state.elo.evaluation)} Elo derivado del `
      + 'archivo de Jeff Sackmann (licencia CC BY-NC-SA 4.0) más lo '
      + 'reciente de TennisMyLife; solo agregados derivados, no se '
      + 'publica la base cruda. Datos '
      + `${state.tour.toUpperCase()} hasta el `
      + `${dayLabel(block.source_through)} (inicio del último torneo `
      + 'con partidos)'
      + (state.tour === 'wta' ? '; rezago WTA declarado' : '') + '.'));
  }

  function renderResumen(match, tournament) {
    const [a, b] = match.players;
    const found = perfOrNote(match, matchBox);
    if (!found) {
      matchBox.append(el('h3', '', 'Contexto del partido'),
        el('p', 'muted',
          `${a.name} (${rankingLabel(a).toLowerCase()}) contra ${b.name} `
          + `(${rankingLabel(b).toLowerCase()}) en ${tournament?.name || 'el torneo'}, `
          + `${surfaceLabel(tournament).toLowerCase()}, ${match.round.toLowerCase()}.`));
      renderElo(match, tournament);
      return;
    }
    const [pa, pb] = found;
    const surface = tournament?.surface?.type || null;
    matchBox.append(el('h3', '',
      `Comparativa general · temporada ${state.perf.season}`
      + (surface ? ` · ${surfaceLabel(tournament)}` : '')));
    const rows = comparisonRows(pa, pb, a.name, b.name, surface);
    matchBox.append(comparisonTable(rows, a.name, b.name));
    if (pa && pb) matchBox.append(readingBox('Cómo leerlo', rows, a.name, b.name));
    renderMatchup(match, tournament, pa, pb);
    matchBox.append(el('h3', '', 'Carga y descanso (aproximado)'));
    matchBox.append(comparisonTable(
      loadRows(pa, pb, a.name, b.name), a.name, b.name, 'Contexto'));
    const note = perfNote();
    if (note) matchBox.append(note);
    renderElo(match, tournament);
  }

  function renderServeReturn(match, tournament, kind) {
    const [a, b] = match.players;
    const surface = tournament?.surface?.type || null;
    const title = kind === 'saque' ? 'Saque' : 'Resto';
    matchBox.append(el('h3', '', `${title} por periodo y superficie`));
    const selector = el('nav', 'selects');
    selector.setAttribute('aria-label', `Periodo de ${title.toLowerCase()}`);
    const options = [
      ['season', `Temporada ${state.perf?.season || ''}`.trim()],
      ['l10', 'Últimos 10'],
      ['surface', surface
        ? `En ${surfaceName(surface).toLowerCase()} (temporada)`
        : 'Superficie sin confirmar'],
    ];
    for (const [id, label] of options) {
      const button = el('button', '', label);
      button.type = 'button';
      button.disabled = id === 'surface' && !surface;
      button.setAttribute('aria-pressed', String(state.period === id));
      button.addEventListener('click', () => {
        state.period = id;
        renderMatch();
      });
      selector.append(button);
    }
    matchBox.append(selector);
    if (!surface) {
      matchBox.append(el('p', 'muted',
        'El periodo por superficie no está disponible: la superficie de '
        + 'este torneo está sin confirmar y no se adivina.'));
      if (state.period === 'surface') state.period = 'season';
    }
    const found = perfOrNote(match, matchBox);
    if (!found) return;
    const [pa, pb] = found;
    const period = state.period === 'surface' ? surface : state.period;
    const rows = kind === 'saque'
      ? serveRows(pa, pb, a.name, b.name, period)
      : returnRows(pa, pb, a.name, b.name, period);
    const group = kind === 'saque' ? 'srv' : 'ret';
    const sample = (p) => p?.[group]?.[period]?.m;
    rows.push(manualRow('Muestra (partidos con estadística)',
      sample(pa) != null ? String(sample(pa)) : '—',
      sample(pb) != null ? String(sample(pb)) : '—',
      sample(pa) && sample(pb)
        ? 'muestra del periodo elegido'
        : 'sin partidos con estadística en este periodo'));
    matchBox.append(el('p', 'muted',
      `Periodo: ${periodLabel(period, surface).toLowerCase()}`
      + (period === 'season' ? ` ${state.perf.season}` : '') + '.'));
    matchBox.append(comparisonTable(rows, a.name, b.name,
      `Estadística de ${title.toLowerCase()}`));
    if (pa && pb && sample(pa) && sample(pb)) {
      matchBox.append(readingBox(`Cómo leerlo · ${title.toLowerCase()}`,
        rows, a.name, b.name));
    }
    const note = perfNote();
    if (note) matchBox.append(note);
  }

  function formCard(player, perf) {
    const card = el('div', 'card');
    if (!perf) {
      card.append(el('h4', '', player.name),
        el('p', 'muted', 'Sin datos guardados para este jugador.'));
      return card;
    }
    card.append(el('h4', '',
      `${player.name} — ${recordLabel(formRecord(perf))} en sus últimos `
      + `${perf.form.length}`));
    const tokens = el('div', 'tokens');
    for (const m of perf.form) {
      tokens.append(el('b', m.w ? 'V' : 'D', m.w ? 'V' : 'D'));
    }
    card.append(tokens);
    const wrap = el('div', 'scroll');
    const table = el('table');
    const head = el('tr');
    for (const text of ['Resultado', 'Rival', 'Torneo · superficie',
      'Ronda', 'Marcador', 'Min']) {
      head.append(el('th', '', text));
    }
    table.append(head);
    for (const m of perf.form) {
      const tr = el('tr');
      tr.append(el('td', m.w ? 'best' : '', m.w ? 'V' : 'D'),
        el('td', '', m.o),
        el('td', '', `${m.t} · ${surfaceName(m.s)} · ${dayLabel(m.d)}`),
        el('td', '', m.r || '—'),
        el('td', '', m.sc || '—'),
        el('td', '', m.min != null ? String(m.min) : '—'));
      table.append(tr);
    }
    wrap.append(table);
    card.append(wrap,
      el('p', 'muted', 'Fecha = inicio del torneo, no del partido. '
        + 'Marcador desde la perspectiva del jugador.'));
    return card;
  }

  function recordRows(pa, pb, aName, bName, defs) {
    return defs.map(([label, get, phrases]) => {
      const ra = pa ? get(pa) : null;
      const rb = pb ? get(pb) : null;
      const text = (r) => (winShare(r) == null ? '—'
        : `${recordLabel(r)} · ${pct(winShare(r))}`);
      let reading = 'sin datos de uno de los dos';
      let best = null;
      if (winShare(ra) != null && winShare(rb) != null) {
        const diff = winShare(ra) - winShare(rb);
        if (Math.abs(diff) <= 0.03) reading = phrases.close;
        else {
          best = diff > 0 ? 'a' : 'b';
          reading = phrases.win(diff > 0 ? aName : bName);
        }
      }
      return manualRow(label, text(ra), text(rb), reading, best);
    });
  }

  function renderForma(match) {
    const [a, b] = match.players;
    matchBox.append(el('h3', '',
      'Forma últimos 10 · marcador, rival y superficie'));
    const found = perfOrNote(match, matchBox);
    if (!found) return;
    const [pa, pb] = found;
    const grid = el('div', 'grid2');
    grid.append(formCard(a, pa), formCard(b, pb));
    matchBox.append(grid);

    matchBox.append(el('h3', '',
      `Récord de temporada ${state.perf.season} y por superficie`));
    matchBox.append(comparisonTable(recordRows(pa, pb, a.name, b.name, [
      ['Temporada total', (p) => p.rec?.season,
        { close: 'récord parejo', win: (n) => `${n} pierde menos` }],
      ['En dura', (p) => p.rec?.dura,
        { close: 'parejos en dura', win: (n) => `la dura le sienta mejor a ${n}` }],
      ['En arcilla', (p) => p.rec?.arcilla,
        { close: 'parejos en arcilla', win: (n) => `la arcilla le sienta mejor a ${n}` }],
      ['En grama', (p) => p.rec?.grama,
        { close: 'parejos en grama', win: (n) => `la grama le sienta mejor a ${n}` }],
    ]), a.name, b.name, 'Récord'));

    matchBox.append(el('h3', '',
      `Rendimiento contra tipos de rival (temporada ${state.perf.season})`));
    matchBox.append(comparisonTable(recordRows(pa, pb, a.name, b.name, [
      ['Contra top 10', (p) => p.vs?.top10,
        { close: 'parejos contra la élite', win: (n) => `${n} rinde más contra top 10` }],
      ['Contra zurdos', (p) => p.vs?.zurdos,
        { close: 'ninguno sufre más con zurdos', win: (n) => `${n} sufre menos con zurdos` }],
      ['Tiebreaks', (p) => p.vs?.tb,
        { close: 'tiebreaks parejos', win: (n) => `${n} cierra mejor el set parejo` }],
      ['Set decisivo', (p) => p.vs?.decisivo,
        { close: 'parejos si se alarga', win: (n) => `si se alarga, ${n} respira mejor` }],
      ['Tras perder el primer set', (p) => p.vs?.remonta,
        { close: 'remontan parecido', win: (n) => `${n} remonta más seguido` }],
      ['Tras ganar el primer set', (p) => p.vs?.cierra,
        { close: 'cierran parecido', win: (n) => `${n} casi no suelta la ventaja` }],
    ]), a.name, b.name, 'Contra'));

    matchBox.append(el('h3', '', 'Carga y descanso (aproximado)'));
    matchBox.append(comparisonTable(
      loadRows(pa, pb, a.name, b.name), a.name, b.name, 'Contexto'));
    const note = perfNote();
    if (note) matchBox.append(note);
  }

  function renderDatos() {
    matchBox.append(el('h3', '', 'Estado de los datos · Tenis'));
    const health = el('div', 'health');
    renderHealthInto(health);
    matchBox.append(health);
    if (state.perf) {
      for (const tour of ['atp', 'wta']) {
        const perf = state.perf.tours[tour];
        const cov = perf.coverage;
        matchBox.append(el('p', 'muted',
          `${tour.toUpperCase()}: ${cov.players} jugadores con agregados, `
          + `${cov.matches} partidos de ${state.perf.season - 1} y `
          + `${state.perf.season} (${cov.season_matches} de la temporada), `
          + `saque poblado en ${pct(cov.serve_pct)} de los partidos, `
          + `datos hasta el ${dayLabel(perf.source_through)} (inicio del `
          + `último torneo con partidos)`
          + (tour === 'wta' ? '. Rezago WTA declarado: no se presenta como fresco' : '')
          + '.'));
      }
      matchBox.append(el('p', 'muted',
        'Fuente de forma y saque/resto: TennisMyLife '
        + '(stats.tennismylife.org), uso personal no comercial con '
        + 'atribución visible; aquí solo se publican agregados '
        + 'derivados, nunca la base cruda. El cruce con la jornada de '
        + 'ESPN es por nombre: sin cruce único, «sin datos guardados». '
        + 'La fecha de cada partido guardado es la de inicio de su '
        + 'torneo, así que forma, carga y descanso son aproximados.'));
    } else if (state.perfError) {
      matchBox.append(el('p', 'muted',
        'Sin datos guardados de forma y saque/resto: no se pudo cargar '
        + 'performance.json.'));
    }
    if (state.h2h) {
      for (const tour of ['atp', 'wta']) {
        const block = state.h2h.tours[tour];
        if (!block) continue;
        const cov = block.coverage;
        matchBox.append(el('p', 'muted',
          `Cara a cara ${tour.toUpperCase()}: ${cov.pairs} parejas y `
          + `${cov.meetings} cruces entre ${cov.players} jugadores `
          + `actuales, desde ${block.archive_from}; archivo Sackmann `
          + `hasta el ${dayLabel(block.archive_through)} y lo reciente `
          + `de TennisMyLife hasta el ${dayLabel(block.source_through)} `
          + '(inicio del último torneo con cruces)'
          + (tour === 'wta' ? '. Rezago WTA declarado' : '') + '.'));
      }
      matchBox.append(el('p', 'muted',
        'Fuente del cara a cara: archivo de Jeff Sackmann (espejo '
        + 'Aneeshers/tennis-sackmann-archive), licencia CC BY-NC-SA 4.0 '
        + '(atribución, no comercial, derivados con la misma licencia), '
        + 'más lo reciente de TennisMyLife. Solo agregados derivados; '
        + 'no se publica la base cruda. El cruce de estilos se calcula '
        + 'desde los agregados de temporada de forma y saque/resto.'));
    } else if (state.h2hError) {
      matchBox.append(el('p', 'muted',
        'Sin datos guardados de cara a cara: no se pudo cargar '
        + 'matchup-atp/wta.json.'));
    }
    if (state.elo) {
      for (const tour of ['atp', 'wta']) {
        const block = state.elo.tours[tour];
        const cov = block.coverage;
        matchBox.append(el('p', 'muted',
          `Elo ${tour.toUpperCase()}: ${cov.players} jugadores `
          + `actuales con rating (${cov.with_min_matches} con muestra `
          + `suficiente), calculado sobre ${cov.meetings} partidos `
          + `desde ${block.archive_from}; archivo Sackmann hasta el `
          + `${dayLabel(block.archive_through)} y lo reciente de `
          + `TennisMyLife hasta el ${dayLabel(block.source_through)} `
          + '(inicio del último torneo con partidos)'
          + (tour === 'wta' ? '. Rezago WTA declarado' : '') + '.'));
      }
      matchBox.append(el('p', 'muted',
        'Modelo Elo en evaluación: cada pronóstico se captura antes '
        + 'del partido (margen de 15 minutos, hasta 3 días antes) y '
        + 'queda inmutable en el registro publicado en Git, que es '
        + 'su prueba de fecha. Se evalúa con Brier contra la moneda '
        + 'y el favorito por ranking. '
        + `${evaluationLabel(state.elo.evaluation)} Sin `
        + 'recomendaciones ni centro de decisiones activo hasta que '
        + 'le gane consistentemente a la referencia. Fuente del '
        + 'Elo: archivo de Jeff Sackmann (espejo '
        + 'Aneeshers/tennis-sackmann-archive), licencia CC BY-NC-SA '
        + '4.0, más lo reciente de TennisMyLife; solo agregados '
        + 'derivados, no se publica la base cruda. Sin cruce por '
        + 'nombre o con menos de 20 partidos en el historial, no se '
        + 'captura pronóstico y se declara sin Elo suficiente.'));
    } else if (state.eloError) {
      matchBox.append(el('p', 'muted',
        'Sin datos guardados de Elo: no se pudo cargar elo.json.'));
    }
    matchBox.append(el('p', 'muted',
      'Jornada, ranking y foto: ESPN (ranking top 150 sin fecha en la '
      + 'fuente, foto parcial con iniciales de respaldo). Superficie '
      + 'por tabla propia; desconocida = sin confirmar.'));
  }

  function renderMatch() {
    const match = block().matches.find((m) => m.id === state.matchId);
    matchBox.replaceChildren();
    if (!match) return;
    const tournament = tournamentOf(match);
    const [pa, pb] = state.perf ? perfPlayers(match) : [null, null];
    const hero = el('div', 'hero');
    const middle = el('div', 'hero-meta');
    middle.append(el('div', 'vs', 'VS'),
      el('div', 'rank',
        `${tournament?.name || ''}\n${surfaceLabel(tournament)} · ${match.round}`
        + `\n${match.time_valid ? `${timeLabel(match.start)} Caracas` : 'Hora por confirmar'}`
        + (match.court ? `\n${match.court}` : '')));
    middle.querySelector('.rank').style.whiteSpace = 'pre-line';
    hero.append(playerCard(match.players[0], pa), middle,
      playerCard(match.players[1], pb));
    matchBox.append(hero);
    const badges = el('p');
    const stateLabel = { pre: 'Por jugar', in: 'En juego en la captura', post: 'Finalizado' }[match.state];
    badges.append(el('span', 'badge', match.retired ? 'Retiro / walkover' : stateLabel));
    if (match.best_of) badges.append(el('span', 'badge warn', `Al mejor de ${match.best_of} sets`));
    if (!tournament?.surface) {
      badges.append(el('span', 'badge warn', 'Superficie sin confirmar'));
    }
    if (pa && pb) {
      badges.append(el('span', 'badge',
        `Forma: ${recordLabel(formRecord(pa))} vs ${recordLabel(formRecord(pb))} (últimos 10)`));
    }
    matchBox.append(badges);

    const tabs = el('nav', 'tabs');
    tabs.setAttribute('aria-label', 'Bloques de la ficha');
    for (const [id, label] of [['resumen', 'Resumen'], ['saque', 'Saque'],
      ['resto', 'Resto'], ['forma', 'Forma'], ['datos', 'Datos']]) {
      const button = el('button', '', label);
      button.type = 'button';
      button.setAttribute('aria-pressed', String(state.tab === id));
      button.addEventListener('click', () => { state.tab = id; renderMatch(); });
      tabs.append(button);
    }
    matchBox.append(tabs);

    if (state.tab === 'resumen') renderResumen(match, tournament);
    else if (state.tab === 'saque') renderServeReturn(match, tournament, 'saque');
    else if (state.tab === 'resto') renderServeReturn(match, tournament, 'resto');
    else if (state.tab === 'forma') renderForma(match);
    else renderDatos();
  }

  for (const tour of ['atp', 'wta']) {
    document.getElementById(`btn-${tour}`).addEventListener('click', () => {
      state.tour = tour;
      state.day = null;
      state.matchId = null;
      for (const other of ['atp', 'wta']) {
        document.getElementById(`btn-${other}`)
          .setAttribute('aria-pressed', String(other === tour));
      }
      renderGames();
      renderMatch();
    });
  }
  document.getElementById('prev').addEventListener('click', () => {
    const available = days();
    state.day = available[available.indexOf(state.day) - 1];
    state.matchId = null;
    renderGames();
    renderMatch();
  });
  document.getElementById('next').addEventListener('click', () => {
    const available = days();
    state.day = available[available.indexOf(state.day) + 1];
    state.matchId = null;
    renderGames();
    renderMatch();
  });

  const load = (path) => fetch(path, { cache: 'no-store' })
    .then((response) => {
      if (!response.ok) throw new Error(response.status);
      return response.json();
    });

  load('data/tenis/context.json')
    .then((data) => {
      state.data = data;
      // Si ATP no tiene partidos definidos y WTA sí, abrir en WTA.
      if (!data.tours.atp.matches.length && data.tours.wta.matches.length) {
        state.tour = 'wta';
        document.getElementById('btn-atp').setAttribute('aria-pressed', 'false');
        document.getElementById('btn-wta').setAttribute('aria-pressed', 'true');
      }
      notice.textContent = 'Jornada de singles desde ESPN; forma y '
        + 'saque/resto desde TennisMyLife con su fecha real. Horas en '
        + 'Caracas. Superficie por tabla propia; sin confirmar cuando el '
        + 'torneo no está en la tabla.';
      renderHealth();
      renderGames();
      renderMatch();
    })
    .catch(() => {
      notice.textContent = 'No se pudieron cargar los datos guardados de tenis.';
      healthBox.replaceChildren(el('p', 'muted', 'Sin datos guardados.'));
    });

  // Forma/saque/resto degrada honesto: si no carga, la jornada sigue y
  // los bloques declaran «sin datos guardados».
  Promise.allSettled(['atp', 'wta'].map((tour) =>
    load(`data/tenis/matchup-${tour}.json`)))
    .then((results) => {
      const tours = {};
      results.forEach((result, i) => {
        if (result.status === 'fulfilled') {
          tours[['atp', 'wta'][i]] = result.value;
        }
      });
      if (Object.keys(tours).length) state.h2h = { tours };
      if (Object.keys(tours).length < 2) state.h2hError = true;
    })
    .finally(() => {
      if (!state.data) return;
      renderHealth();
      renderMatch();
    });

  load('data/tenis/performance.json')
    .then((data) => { state.perf = data; })
    .catch(() => { state.perfError = true; })
    .finally(() => {
      if (!state.data) return;
      renderHealth();
      renderMatch();
    });

  // Elo en evaluación degrada honesto igual que los demás bloques.
  load('data/tenis/elo.json')
    .then((data) => { state.elo = data; })
    .catch(() => { state.eloError = true; })
    .finally(() => {
      if (!state.data) return;
      renderHealth();
      renderMatch();
    });
}

if (typeof document !== 'undefined') init();
