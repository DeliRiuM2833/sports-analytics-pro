// Jornada y contexto de tenis (fase 1 de la maqueta aprobada).
// Datos guardados en data/tenis/context.json por
// scripts/update_tenis_context.py desde ESPN. La superficie sale de una
// tabla propia; torneo desconocido se declara sin confirmar. La foto
// solo viene para parte del top 150: sin foto van las iniciales.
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

const PENDING_TABS = {
  saque: 'Saque por periodo y superficie: próximo bloque (TennisMyLife). Todavía sin datos guardados.',
  resto: 'Resto por periodo y superficie: próximo bloque (TennisMyLife). Todavía sin datos guardados.',
  forma: 'Forma, superficie, carga y descanso: próximo bloque. Todavía sin datos guardados.',
};

function init() {
  const state = { tour: 'atp', day: null, matchId: null, tab: 'resumen', data: null };
  const gamesBox = document.getElementById('games');
  const matchBox = document.getElementById('match');
  const dayBox = document.getElementById('date');
  const notice = document.getElementById('data-state');
  const healthBox = document.getElementById('tenis-health');
  const updatedBox = document.getElementById('updated');

  const block = () => state.data.tours[state.tour];
  const tournamentOf = (match) => block().tournaments
    .find((t) => t.id === match.tournament_id);
  const days = () => [...new Set(block().matches.map((m) => localDay(m.start)))].sort();

  function renderHealth() {
    const fresh = freshness(state.data.updated_at);
    const when = `${dayLabel(localDay(state.data.updated_at))} ${timeLabel(state.data.updated_at)} Caracas`;
    healthBox.replaceChildren();
    const rows = [
      ['Jornada y ranking (ESPN)', fresh, `capturado ${when}`],
      ['Superficie', { label: 'Tabla propia', tone: 'warn' },
        'torneo desconocido = sin confirmar'],
      ['Ranking', { label: 'Top 150', tone: 'warn' },
        'sin fecha en la fuente; se declara la captura'],
      ['Foto del jugador', { label: 'Parcial', tone: 'warn' },
        'solo parte del top 150; sin foto van iniciales'],
      ['Saque/resto y forma', { label: 'Próximo bloque', tone: 'warn' },
        'TennisMyLife, con rezago WTA declarado'],
      ['Pronóstico Elo', { label: 'En evaluación', tone: 'warn' },
        'próximo bloque, sin recomendaciones'],
    ];
    for (const [name, badge, note] of rows) {
      const row = el('div');
      row.append(el('span', '', name));
      const right = el('span');
      right.append(el('span', `badge ${badge.tone}`.trim(), badge.label),
        document.createTextNode(note));
      row.append(right);
      healthBox.append(row);
    }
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

  function playerCard(player) {
    const card = el('div', 'player');
    card.append(avatar(player),
      el('div', 'name', player.name),
      el('div', 'rank',
        [rankingLabel(player), player.country,
          player.age ? `${player.age} años` : null].filter(Boolean).join(' · ')));
    const sets = setsLabel(player);
    if (sets) card.append(el('div', 'sets', sets));
    return card;
  }

  function renderMatch() {
    const match = block().matches.find((m) => m.id === state.matchId);
    matchBox.replaceChildren();
    if (!match) return;
    const tournament = tournamentOf(match);
    const hero = el('div', 'hero');
    const middle = el('div');
    middle.append(el('div', 'vs', 'VS'),
      el('div', 'rank',
        `${tournament?.name || ''}\n${surfaceLabel(tournament)} · ${match.round}`
        + `\n${match.time_valid ? `${timeLabel(match.start)} Caracas` : 'Hora por confirmar'}`
        + (match.court ? `\n${match.court}` : '')));
    middle.querySelector('.rank').style.whiteSpace = 'pre-line';
    hero.append(playerCard(match.players[0]), middle, playerCard(match.players[1]));
    matchBox.append(hero);
    const badges = el('p');
    const stateLabel = { pre: 'Por jugar', in: 'En juego en la captura', post: 'Finalizado' }[match.state];
    badges.append(el('span', 'badge', match.retired ? 'Retiro / walkover' : stateLabel));
    if (match.best_of) badges.append(el('span', 'badge warn', `Al mejor de ${match.best_of} sets`));
    if (!tournament?.surface) {
      badges.append(el('span', 'badge warn', 'Superficie sin confirmar'));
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

    if (state.tab === 'resumen') {
      matchBox.append(el('h3', '', 'Contexto del partido'));
      const [a, b] = match.players;
      matchBox.append(el('p', 'muted',
        `${a.name} (${rankingLabel(a).toLowerCase()}) contra ${b.name} `
        + `(${rankingLabel(b).toLowerCase()}) en ${tournament?.name || 'el torneo'}, `
        + `${surfaceLabel(tournament).toLowerCase()}, ${match.round.toLowerCase()}. `
        + 'La comparativa completa con columna de lectura y «Cómo leerlo» '
        + 'llega con los bloques de forma y saque/resto; todavía sin datos '
        + 'guardados para inventar una lectura.'));
    } else if (state.tab === 'datos') {
      matchBox.append(el('h3', '', 'Estado de los datos · Tenis'));
      const note = el('p', 'muted',
        'El panel completo está bajo la jornada. Fuentes: ESPN para '
        + 'jornada y ranking; superficie por tabla propia; foto parcial '
        + 'del top 150 con iniciales de respaldo.');
      matchBox.append(note);
    } else {
      matchBox.append(el('p', 'muted', PENDING_TABS[state.tab]));
    }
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

  fetch('data/tenis/context.json', { cache: 'no-store' })
    .then((response) => {
      if (!response.ok) throw new Error(response.status);
      return response.json();
    })
    .then((data) => {
      state.data = data;
      // Si ATP no tiene partidos definidos y WTA sí, abrir en WTA.
      if (!data.tours.atp.matches.length && data.tours.wta.matches.length) {
        state.tour = 'wta';
        document.getElementById('btn-atp').setAttribute('aria-pressed', 'false');
        document.getElementById('btn-wta').setAttribute('aria-pressed', 'true');
      }
      notice.textContent = 'Jornada de singles desde ESPN. Horas en Caracas. '
        + 'Superficie por tabla propia; sin confirmar cuando el torneo no está en la tabla.';
      renderHealth();
      renderGames();
      renderMatch();
    })
    .catch(() => {
      notice.textContent = 'No se pudieron cargar los datos guardados de tenis.';
      healthBox.replaceChildren(el('p', 'muted', 'Sin datos guardados.'));
    });
}

if (typeof document !== 'undefined') init();
