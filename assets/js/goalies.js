import { inspectGoalies, inspectDanger } from "./goalie-health.js?v=goalies-danger-v1";
import { inspectGoalieStarters } from "./goalie-starters-health.js?v=goalie-consensus-v2";

const PERIODS = { season: "Temporada", last10: "Últimos 10", last5: "Últimos 5" };
const SITUATIONS = { all: "General", "5on5": "5v5", "4on5": "4v5" };
const STATUS = { confirmed: "Confirmado", projected: "Proyectado", pending: "Pendiente" };
function statusLabel(row) {
  if (row?.verification === "disputed") return "En disputa";
  if (row?.verification === "consensus") return `Confirmado · respaldo ${row.support_count}/3`;
  if (row?.verification === "consensus_projected") return `Previsto · consenso ${row.support_count}/3`;
  if (row?.verification === "single_source") return "Confirmado · un anuncio";
  if (row?.verification === "projected_single") return "Proyectado · un anuncio";
  return STATUS[row?.status] || "Pendiente";
}
const SIDES = ["away", "home"];
const number = (value, digits = 2) => Number.isFinite(value)
  ? value.toLocaleString("es-VE", { minimumFractionDigits: digits, maximumFractionDigits: digits }) : "—";
const text = value => typeof value === "string" ? value : value?.default || "";
const teamName = team => [text(team.placeName), text(team.commonName)].filter(Boolean).join(" ") || team.abbrev;
function node(tag, cls, value) {
  const item = document.createElement(tag);
  if (cls) item.className = cls;
  if (value !== undefined) item.textContent = value;
  return item;
}
function dateLabel(value) {
  if (!value) return "No disponible";
  const date = new Date(value);
  return Number.isFinite(date.getTime()) ? new Intl.DateTimeFormat("es-VE", {
    timeZone: "America/Caracas", dateStyle: "short", timeStyle: "short",
  }).format(date) : "No disponible";
}
function dayLabel(value) {
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return "Sin fecha";
  return new Intl.DateTimeFormat("es-VE", { timeZone: "America/Caracas", day: "2-digit", month: "short" })
    .format(new Date(`${value}T12:00:00Z`));
}
function clock(seconds) {
  if (!Number.isFinite(seconds) || seconds < 0) return "—";
  const total = Math.round(seconds);
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, "0")}`;
}
function https(value, image = false) {
  try {
    const url = new URL(value);
    return url.protocol === "https:" && !url.username && !url.password &&
      (!image || url.hostname === "assets.nhle.com") ? url.href : null;
  } catch { return null; }
}
function linked(label, url) {
  const safe = https(url);
  if (!safe) return node("span", "", label);
  const item = node("a", "", label);
  item.href = safe; item.target = "_blank"; item.rel = "noopener noreferrer";
  return item;
}
async function read(name) {
  const response = await fetch(`data/nhl/${name}.json`, { cache: "no-store" });
  if (!response.ok) throw new Error(`No se pudo cargar ${name}.json`);
  return response.json();
}
function matchingPair(data, schedule, game) {
  const pair = data?.games?.[String(game.id)];
  return data?.schema_version === 1 && data.date === schedule.date &&
    pair?.reference_start_time_utc === game.startTimeUTC &&
    SIDES.every(side => pair[side]?.team_id === game[`${side}Team`].id) ? pair : null;
}
function detail(title, key, open = false) {
  const box = node("details"); box.open = open; box.dataset.detail = key;
  const body = node("div", "inside");
  box.append(node("summary", "", title), body);
  return { box, body };
}
function comparisonRow(title, left, right, key) {
  const row = node("div", "row");
  if (key) row.dataset.row = key;
  row.append(node("span", "", title), node("span", "", left), node("span", "", right));
  return row;
}

export async function enhanceGoalies(schedule, game, container) {
  if (document.getElementById("sap-goalies")) return;
  const root = node("article"); root.id = "sap-goalies"; root.setAttribute("aria-busy", "true");
  root.append(node("p", "eyebrow", "SPORTS ANALYTICS PRO · NHL"), node("h2", "", "Análisis de porteros"));
  const content = node("div", "", "Cargando porteros…"); root.append(content); container.append(root);
  try {
    const results = await Promise.allSettled([read("goalies"), read("goalie_starters")]);
    const stats = results[0].status === "fulfilled" ? results[0].value : null;
    const starters = results[1].status === "fulfilled" ? results[1].value : null;
    let pair = matchingPair(stats, schedule, game);
    if (stats?.time_unit !== "seconds" || stats.metric_source !== "MoneyPuck") pair = null;
    let announcements = matchingPair(starters, schedule, game);
    if (!["Daily Faceoff", "ESPN / Daily Faceoff / NHL"].includes(starters?.source?.name)) announcements = null;
    const start = Date.parse(game.startTimeUTC);
    const cutoffParts = new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York",
      year: "numeric", month: "2-digit", day: "2-digit" }).formatToParts(new Date(game.startTimeUTC));
    const cutoffPart = type => cutoffParts.find(item => item.type === type)?.value;
    const cutoff = `${cutoffPart("year")}-${cutoffPart("month")}-${cutoffPart("day")}`;
    if (pair?.cutoff_exclusive !== true || pair?.cutoff_date !== cutoff) pair = null;
    const observed = Date.parse(pair?.observed_at);
    if (pair?.status === "ok" && (!Number.isFinite(observed) || observed >= start || observed > Date.now() + 300000)) pair = null;
    const queried = Date.parse(announcements?.checked_at);
    if (announcements?.status === "ok" && (!Number.isFinite(queried) || queried >= start || queried > Date.now() + 300000)) announcements = null;
    const key = `sap:goalies:v1:${game.id}`;
    let saved = {};
    try { saved = JSON.parse(sessionStorage.getItem(key) || "{}"); } catch {}
    const state = {
      period: Object.hasOwn(PERIODS, saved?.period) ? saved.period : "season",
      situation: Object.hasOwn(SITUATIONS, saved?.situation) ? saved.situation : "all",
    };
    const cards = {};
    const currentAnnouncement = side => announcements?.status === "ok" ? announcements[side] : null;
    const registry = side => pair?.status === "ok" ? pair[side]?.goalies || {} : {};
    for (const side of SIDES) {
      const options = Object.values(registry(side)).sort((a, b) =>
        (b.periods?.season?.sample_games || 0) - (a.periods?.season?.sample_games || 0) || a.name.localeCompare(b.name));
      const announcement = currentAnnouncement(side);
      const announced = announcement?.status !== "pending" ? announcement?.player_id : null;
      const manualKey = `manual_${side}`;
      state[manualKey] = saved?.[manualKey] === true && Object.hasOwn(registry(side), saved?.[side]);
      state[side] = state[manualKey] ? saved[side]
        : registry(side)[announced] ? announced : options[0]?.id || "";
      if (!registry(side)[state[side]]) state[manualKey] = false;
    }
    const persist = () => { try { sessionStorage.setItem(key, JSON.stringify(state)); } catch {} };
    content.replaceChildren();
    const warning = node("div", "alert"); warning.setAttribute("role", "status"); warning.hidden = true;
    const match = node("div", "match");
    for (const side of SIDES) {
      const team = game[`${side}Team`];
      const card = node("div"); card.dataset.goalieSide = side;
      const portrait = node("div", "portrait");
      const fallback = node("div", "photo-placeholder", "Foto pendiente");
      const photo = node("img", "mug"); photo.hidden = true; photo.width = 104; photo.height = 108;
      photo.onload = () => { photo.hidden = false; fallback.hidden = true; };
      photo.onerror = () => { photo.hidden = true; fallback.hidden = false; };
      const crest = node("img", "crest"); crest.alt = `Logo de ${teamName(team)}`;
      const logo = https(team.logo, true);
      if (logo) crest.src = logo; else crest.hidden = true;
      crest.onerror = () => { crest.hidden = true; };
      portrait.append(fallback, photo, crest);
      const name = node("p", "name");
      const choose = node("label", "choose-label", "Portero que consultas"); choose.htmlFor = `goalie-${side}`;
      const select = node("select"); select.id = `goalie-${side}`;
      select.setAttribute("aria-label", `Portero de ${teamName(team)}`);
      for (const goalie of Object.values(registry(side)).sort((a, b) => a.name.localeCompare(b.name))) {
        const option = node("option", "", goalie.name); option.value = goalie.id; select.append(option);
      }
      if (!select.options.length) { const option = node("option", "", "Sin captura prepartido"); option.value = ""; select.append(option); select.disabled = true; }
      const consulting = node("p", "consulting");
      const starterLabel = node("p", "starter-label"); starterLabel.dataset.announced = side;
      const status = node("span", "pill pending"); status.dataset.starterStatus = side;
      const source = node("p", "source"); const checked = node("p", "source");
      const published = node("p", "source");
      const consensus = node("p", "source"); consensus.dataset.consensus = side;
      card.append(portrait, name, node("p", "sub", `${teamName(team)} · ${side === "away" ? "Visitante" : "Local"}`),
        choose, select, consulting, starterLabel, status, consensus, source, checked, published);
      select.addEventListener("change", () => { state[side] = select.value; state[`manual_${side}`] = true; persist(); render(); });
      cards[side] = { photo, fallback, name, select, consulting, starterLabel, status, consensus, source, checked, published };
      if (side === "home") match.append(node("div", "vs", "VS"));
      match.append(card);
    }
    const controls = [];
    function filters(title, values, property) {
      const box = node("div", "filters"); box.append(node("p", "filterlabel", title));
      const group = node("div", "controls"); group.setAttribute("role", "group"); group.setAttribute("aria-label", title);
      for (const [value, label] of Object.entries(values)) {
        const button = node("button", "", label); button.type = "button"; button.dataset[property] = value;
        button.addEventListener("click", () => { state[property] = value; persist(); render(); });
        controls.push({ button, property, value }); group.append(button);
      }
      box.append(group); return box;
    }
    const panel = node("section", "panel");
    const panelhead = node("div", "panelhead"); const caption = node("p", "sub");
    panelhead.append(node("h3", "", "Comparativa de porteros"), caption);
    const names = node("div", "teams"); const rows = node("div"); rows.setAttribute("aria-live", "polite");
    const sampleNote = node("p", "comparison-warning"); sampleNote.dataset.sampleNotice = "";
    const legend = node("div", "legend");
    for (const side of SIDES) {
      const label = node("span"); label.append(node("i", `dot${side === "home" ? " second" : ""}`), game[`${side}Team`].abbrev); legend.append(label);
    }
    panel.append(panelhead, names, rows, sampleNote, legend,
      node("p", "note", "Barras de magnitud relativa; en GSAx y GSAx/60 se conserva el signo en la cifra. No indican probabilidad de victoria."));
    const reading = node("section", "panel read"); const readingText = node("p");
    reading.append(node("h3", "", "Lectura rápida"), readingText);
    const performance = detail("Rendimiento y tamaño de la muestra", "performance", true);
    const recent = detail("Últimas cinco apariciones del portero", "recent");
    const workload = detail("Descanso, carga y disponibilidad", "workload");
    const danger = detail("Calidad de los disparos enfrentados", "danger");
    const reliability = detail("Confirmaciones y fiabilidad de los datos", "reliability");
    const footer = node("footer");
    footer.append(node("p", "sub", `Estadísticas: ${dateLabel(stats?.updated_at)} · Caracas · actualización diaria a las 06:00.`),
      node("p", "sub", "Titulares: consulta programada cada 15 min. Cada anuncio conserva su propia hora de consulta."));
    const credit = node("p", "sub");
    credit.append("Fuentes: ", linked("MoneyPuck", "https://moneypuck.com/data.htm"), " · ",
      linked("NHL", "https://www.nhl.com/stats/goalies"), " · ",
      linked("Daily Faceoff", `https://www.dailyfaceoff.com/starting-goalies/${schedule.date}`), " · ",
      linked("ESPN", "https://www.espn.com/nhl/scoreboard"));
    footer.append(credit);
    content.append(warning, match, filters("Periodo del portero", PERIODS, "period"),
      filters("Situación de juego", SITUATIONS, "situation"), panel, reading,
      performance.box, recent.box, workload.box, danger.box, reliability.box, footer);

    function selected(side) {
      const goalie = registry(side)[state[side]];
      const period = goalie?.periods?.[state.period]; const sample = period?.situations?.[state.situation];
      const actual = period?.game_ids; const expected = period?.expected_game_ids;
      const validIds = Array.isArray(actual) && Array.isArray(expected) && actual.length === new Set(actual.map(String)).size &&
        actual.length === period.sample_games && actual.length === expected.length &&
        actual.every(id => String(id) !== String(game.id) && String(id).slice(0, 6) === String(game.id).slice(0, 6) && expected.map(String).includes(String(id))) &&
        (!period.last_game_date || period.last_game_date < pair?.cutoff_date);
      const sameSituation = Array.isArray(sample?.game_ids) && Array.isArray(actual) && sample.game_ids.length === actual.length &&
        new Set(sample.game_ids.map(String)).size === actual.length && sample.game_ids.every(id => actual.map(String).includes(String(id)));
      const available = validIds && sameSituation && sample?.coverage_verified === true;
      return { goalie, period, sample, available };
    }
    function value(side, key) {
      const item = selected(side);
      return item.available && item.sample.status === "ok" && Number.isFinite(item.sample.metrics?.[key]) ? item.sample.metrics[key] : null;
    }
    function total(side, key) {
      const item = selected(side);
      return item.available && item.sample.status !== "no_appearances" ? item.sample.totals?.[key] : null;
    }
    function addRow(body, title, get, key, digits = 0) {
      body.append(comparisonRow(title, ...SIDES.map(side => {
        const v = get(selected(side), side); return typeof v === "string" ? v : number(v, digits);
      }), key));
    }
    function header(body, note) {
      body.replaceChildren();
      if (note) body.append(node("p", "sub", note));
      body.append(comparisonRow("", ...SIDES.map(side => selected(side).goalie?.name || game[`${side}Team`].abbrev)));
    }
    function render() {
      for (const item of controls) item.button.setAttribute("aria-pressed", String(state[item.property] === item.value));
      const issues = [];
      if (!pair) issues.push("Estadísticas de esta jornada o encuentro no disponibles.");
      else if (pair.status !== "ok") issues.push("No hay una captura de plantilla anterior al inicio de este encuentro.");
      else {
        const issue = inspectGoalies({ ...stats, games: { [String(game.id)]: pair }, coverage_verified: pair.coverage_verified,
          danger_coverage_verified: pair.danger_coverage_verified }, { ...schedule, games: [game] });
        if (issue) issues.push(issue + ".");
      }
      if (!announcements) issues.push("No se pudo validar la consulta de titulares de este encuentro.");
      else {
        const identity = SIDES.every(side => announcements[side]?.status === "pending" || announcements[side]?.identity_status === "matched");
        const issue = inspectGoalieStarters({ ...starters, games: { [String(game.id)]: announcements },
          coverage_verified: announcements.status === "ok" && announcements.source_status === "ok", identity_verified: identity },
          { ...schedule, games: [game] });
        if (issue) issues.push(issue + ".");
      }
      for (const side of SIDES) {
        const row = currentAnnouncement(side);
        if (pair?.status === "ok" && row?.status !== "pending" && row?.player_id && !Object.hasOwn(registry(side), row.player_id)) {
          issues.push(`${game[`${side}Team`].abbrev}: el titular anunciado no tiene estadísticas en esta plantilla.`);
        }
      }
      warning.textContent = issues.join(" "); warning.hidden = !issues.length;
      for (const side of SIDES) {
        const card = cards[side]; const item = selected(side); const row = currentAnnouncement(side);
        card.select.value = state[side];
        card.name.textContent = item.goalie?.name || "Sin portero consultable";
        const url = https(item.goalie?.headshot, true);
        card.photo.alt = item.goalie ? `Foto de ${item.goalie.name}` : "";
        if (url) { if (card.photo.getAttribute("src") !== url) { card.photo.hidden = true; card.fallback.hidden = false; card.photo.src = url; } }
        else { card.photo.removeAttribute("src"); card.photo.hidden = true; card.fallback.hidden = false; }
        const status = statusLabel(row);
        card.starterLabel.textContent = row?.status === "confirmed" || row?.status === "projected"
          ? `Titular anunciado: ${row.goalie_name || "Por identificar"}`
          : row?.goalie_name ? `Titular pendiente · candidato listado: ${row.goalie_name}` : "Titular del partido: pendiente";
        card.status.textContent = announcements?.status === "no_pregame_snapshot" ? "Sin captura prepartido" : status;
        card.status.className = `pill ${row?.status === "confirmed" ? "" : row?.status === "projected" ? "projected" : "pending"}`;
        card.consensus.textContent = !row?.sources ? "" : row.verification === "disputed"
          ? "Confirmaciones o proyecciones contradictorias. Revisar las fuentes."
          : row.support_count >= 2 ? row.evidence_group_count < 2
            ? "Varias páginas repiten el mismo anuncio; se cuenta una evidencia."
            : "Fuentes coincidentes; independencia de los anuncios sin verificar."
          : "Sin consenso entre dos fuentes. Detalle al final del bloque.";
        card.source.replaceChildren("Fuente principal: ", linked(row?.source_name || "Daily Faceoff", row?.source_url));
        card.checked.textContent = `Consulta: ${dateLabel(row?.primary_checked_at || row?.checked_at)} · Caracas`;
        card.published.textContent = `Publicación: ${dateLabel(row?.reported_at)}`;
        card.consulting.textContent = !item.goalie ? "Estadísticas previas no disponibles"
          : row?.player_id === item.goalie.id && row.status !== "pending" ? `Consultando al ${STATUS[row.status].toLowerCase()}`
          : "Consulta individual · titular anunciado arriba";
      }
      caption.textContent = `${PERIODS[state.period]} · ${SITUATIONS[state.situation]}`;
      names.replaceChildren(...SIDES.map(side => node("span", "", `${selected(side).goalie?.name || "—"} · ${game[`${side}Team`].abbrev}`)));
      rows.replaceChildren();
      for (const [key, title, lower, percent] of [["gsax", "GSAx", false, false], ["gsax_per60", "GSAx/60", false, false],
        ["sv_pct", "SV%", false, true], ["gaa", "GAA", true, false]]) {
        const a = value("away", key); const b = value("home", key);
        const row = node("div", "metric"); row.dataset.metric = key;
        const values = node("div", "values");
        const first = node("span", "", number(a) + (percent && Number.isFinite(a) ? "%" : ""));
        const second = node("span", "", number(b) + (percent && Number.isFinite(b) ? "%" : ""));
        if (Number.isFinite(a) && Number.isFinite(b) && a !== b) ((lower ? a < b : a > b) ? first : second).classList.add("best");
        values.append(first, node("span", "metricname", title), second); row.append(values);
        if (Number.isFinite(a) && Number.isFinite(b)) {
          const tracks = node("div", "tracks"); tracks.setAttribute("aria-hidden", "true");
          const width = Math.abs(a) + Math.abs(b) ? Math.abs(a) / (Math.abs(a) + Math.abs(b)) * 100 : 50;
          const left = node("span", "g-away"); const right = node("span", "g-home");
          left.style.width = `${width}%`; right.style.width = `${100 - width}%`; tracks.append(left, right); row.append(tracks);
        }
        rows.append(row);
      }
      sampleNote.textContent = SIDES.map(side => {
        const item = selected(side); const who = item.goalie?.name || game[`${side}Team`].abbrev;
        if (!item.period) return `${who}: sin datos previos.`;
        if (!item.available) return `${who}: muestra incompleta.`;
        if (item.sample.status === "no_appearances") return `${who}: sin apariciones previas.`;
        if (item.sample.status === "no_participation") return `${who}: sin tiempo en ${SITUATIONS[state.situation]}.`;
        return `${who}: ${item.period.sample_games} apariciones · ${number(item.sample.sample_minutes, 1)} min ${SITUATIONS[state.situation]}` +
          (item.period.small_sample ? " · muestra pequeña." : ".");
      }).join(" ");
      const a = value("away", "gsax_per60"); const b = value("home", "gsax_per60");
      readingText.textContent = Number.isFinite(a) && Number.isFinite(b)
        ? a === b ? "GSAx/60 igualado en la muestra seleccionada."
          : `${selected(a > b ? "away" : "home").goalie.name} tiene mayor GSAx/60 en la muestra seleccionada.`
        : "La comparación requiere una muestra completa y tiempo de participación en esta situación.";
      if (SIDES.some(side => selected(side).period?.small_sample)) readingText.textContent += " Menos de 10 apariciones: interpretar con cautela.";
      if (SIDES.some(side => currentAnnouncement(side)?.status !== "confirmed")) readingText.textContent += " Hay titulares pendientes o proyectados.";
      if (SIDES.some(side => currentAnnouncement(side)?.status !== "pending" && currentAnnouncement(side)?.player_id && currentAnnouncement(side).player_id !== state[side])) {
        readingText.textContent += " Se compara un portero consultado distinto del anunciado.";
      }
      header(performance.body, "Contadores y tasas: MoneyPuck. Las mismas apariciones se usan en General, 5v5 y 4v5.");
      addRow(performance.body, "Apariciones de la ventana", item => item.period?.sample_games, "appearances");
      addRow(performance.body, "Inicios / relevos", item => item.period ? `${item.period.starts} / ${item.period.relief_appearances}` : "—", "roles");
      addRow(performance.body, "Con tiempo en esta situación", item => item.available ? item.sample.situation_appearances : null, "situational-appearances");
      addRow(performance.body, "Minutos", (_, side) => { const s = total(side, "icetime"); return Number.isFinite(s) ? s / 60 : null; }, "minutes", 1);
      for (const [key, title, digits] of [["ongoal", "Tiros recibidos", 0], ["goals", "Goles recibidos", 0], ["xGoals", "xGA", 2]]) {
        addRow(performance.body, title, (_, side) => total(side, key), key, digits);
      }
      addRow(performance.body, "xGA/60", (_, side) => value(side, "xga_per60"), "xga_per60", 2);
      performance.body.append(node("p", "note", "GAA representa goles recibidos por 60 minutos de la situación elegida. Una ventana corta por falta de apariciones no equivale a registros ausentes."));
      header(recent.body, "General · orden de más reciente a más antiguo · inicios y relevos. Tiempo y tiros NHL; GSAx calculado con MoneyPuck.");
      for (let i = 0; i < 5; i++) {
        const row = node("div", "row"); row.append(node("span", "sub", `Aparición ${i + 1}`));
        for (const side of SIDES) {
          const item = selected(side).goalie?.recent_games?.[i]; const cell = node("span");
          if (!item) cell.textContent = "—";
          else {
            cell.append(node("span", "", `${dayLabel(item.date)} · ${item.opponent}`),
              node("span", "recentmetric", `${item.started ? "Inicio" : "Relevo"} · TOI NHL ${clock(item.seconds)}`),
              node("span", "recentmetric", `Tiros NHL: ${number(item.shots_against, 0)} · GSAx MP: ${number(item.gsax)}`));
            const mp = item.moneypuck;
            if (Number.isFinite(mp?.ongoal) && mp.ongoal !== item.shots_against) cell.append(node("span", "recentmetric", `Tiros MoneyPuck: ${number(mp.ongoal, 0)}`));
            if (Number.isFinite(mp?.icetime) && mp.icetime !== item.seconds) cell.append(node("span", "recentmetric", `TOI MoneyPuck: ${clock(mp.icetime)}`));
          }
          row.append(cell);
        }
        recent.body.append(row);
      }
      header(workload.body, "General · fuente NHL · ventanas de 7/14 días previos al corte; incluyen relevos.");
      addRow(workload.body, "Última aparición", item => item.goalie?.workload?.last_appearance_date || "—", "last-appearance");
      addRow(workload.body, "Días completos de descanso", item => item.goalie?.workload?.full_rest_days, "rest");
      addRow(workload.body, "Participó el día anterior", item => item.goalie?.workload?.last_appearance_date
        ? item.goalie.workload.appeared_previous_day ? "Sí" : "No" : "—", "previous-day");
      for (const days of [7, 14]) {
        addRow(workload.body, `Apariciones últimos ${days} días`, item => item.goalie?.workload?.[`last${days}`]?.appearances, `appearances-${days}`);
        addRow(workload.body, `Minutos últimos ${days} días`, item => {
          const n = item.goalie?.workload?.[`last${days}`]?.seconds; return Number.isFinite(n) ? n / 60 : null;
        }, `minutes-${days}`, 1);
      }
      workload.body.append(node("p", "note", "La pertenencia a la plantilla consultada no confirma condición médica ni titularidad. Las lesiones no están incluidas en este archivo."));
      header(danger.body, "Contadores de la categoría publicados por MoneyPuck para la ventana y situación elegidas.");
      for (const [key, title, digits] of [["lowDangerShots", "Intentos de peligro bajo", 0], ["mediumDangerShots", "Intentos de peligro medio", 0],
        ["highDangerShots", "Intentos de peligro alto", 0], ["highDangerxGoals", "xGA de peligro alto", 2],
        ["highDangerGoals", "Goles de peligro alto", 0], ["flurryAdjustedxGoals", "xGA ajustado por secuencias", 2]]) {
        addRow(danger.body, title, item => item.available && item.period.sample_games > 0 ? item.sample.quality?.totals?.[key] : null, key, digits);
      }
      danger.body.append(node("p", "note", "Los contadores anteriores describen intentos sin bloqueo. Peligro MoneyPuck por xG: bajo <8%; medio ≥8% y <20%; alto ≥20%."),
        node("h4", "", "Paradas ante tiros a puerta por nivel de peligro"));
      for (const [tier, title] of [["low", "bajo"], ["medium", "medio"], ["high", "alto"]]) {
        const getDanger = side => {
          const item = selected(side);
          return item.available && !inspectDanger(item.sample) ? item.sample.quality.danger.tiers[tier] : null;
        };
        danger.body.append(comparisonRow(`SV% · peligro ${title}`, ...SIDES.map(side => {
          const v = getDanger(side)?.sv_pct; return Number.isFinite(v) ? `${number(v)}%` : "—";
        }), `danger-${tier}-sv_pct`));
        danger.body.append(comparisonRow(`Paradas / tiros a puerta · peligro ${title}`, ...SIDES.map(side => {
          const v = getDanger(side); return v ? `${v.saves} / ${v.shots_on_goal}` : "—";
        }), `danger-${tier}-sample`));
      }
      const missingDanger = SIDES.some(side => { const item = selected(side); return !item.available || inspectDanger(item.sample); });
      danger.body.append(node("p", missingDanger ? "comparison-warning" : "note", missingDanger
        ? "SV% por peligro no disponible en alguna muestra: el detalle de disparos debe coincidir con el resumen del portero. No se sustituye por porcentajes de intentos."
        : "SV% = paradas / tiros a puerta × 100. Se excluyen tiros fallados, portería vacía y shootout. Sin tiros a puerta, el porcentaje se muestra como —. Clasificación MoneyPuck; no equivale a las zonas NHL EDGE ni a Natural Stat Trick."));
      header(reliability.body, "Las selecciones de consulta no cambian los anuncios de titular. Dos proyecciones coincidentes no equivalen a una confirmación.");
      addRow(reliability.body, "Cobertura de la ventana", item => !item.period ? "Sin datos" : item.period.coverage_verified ? "Completa" : "Incompleta", "coverage");
      addRow(reliability.body, "Ventana solicitada", item => !item.period ? "—" : item.period.requested_games === null ? "Temporada" : `${item.period.sample_games} de ${item.period.requested_games}`, "window");
      reliability.body.append(node("p", "note", `Corte exclusivo: fechas NHL anteriores a ${pair?.cutoff_date || "—"}. El encuentro analizado queda fuera de las muestras.`),
        node("p", "note", `Plantilla y estadísticas observadas: ${dateLabel(pair?.observed_at)} · Caracas.`));
      if (start <= Date.now()) reliability.body.append(node("p", "note", "Se conserva la última captura prepartido disponible; los anuncios posteriores al inicio no la reemplazan."));
      for (const side of SIDES) {
        const announcement = currentAnnouncement(side);
        if (announcement?.sources) {
          const group = node("section"); group.dataset.starterSources = side;
          group.append(node("h4", "", `${teamName(game[`${side}Team`])} · ${statusLabel(announcement)}`));
          for (const source of announcement.sources) {
            const line = node("p", "source"); line.dataset.provider = source.provider;
            const state = source.counted ? STATUS[source.status] : source.reason_text || "Sin anuncio verificable";
            line.append(linked(source.provider, source.source_url),
              ` · ${source.goalie_name || "Sin titular anunciado"} · ${state}`,
              node("span", "recentmetric", `Consulta: ${dateLabel(source.checked_at)} · Caracas · ${source.counted ? "aporta al contraste" : "no vota"}`));
            if (source.reported_at) line.append(node("span", "recentmetric", `Publicación: ${dateLabel(source.reported_at)}`));
            if (source.origin_url) line.append(node("span", "recentmetric", "Anuncio: "), linked(source.source_name || "Fuente original", source.origin_url));
            group.append(line);
          }
          group.append(node("p", "note", "NHL verifica las identidades del encuentro; su comparación estadística no anuncia un titular. ESPN no proporciona aquí el origen de su confirmación."));
          reliability.body.append(group);
        }
        const item = selected(side); const period = item.period;
        for (const [gid, fields] of Object.entries(period?.counter_mismatches || {})) {
          const values = period.counter_differences?.[gid];
          const message = fields.map(field => {
            const v = values?.[field]; const label = { ongoal: "tiros", icetime: "segundos", goals: "goles" }[field] || field;
            return v ? `${label}: NHL ${number(v.nhl, 0)} / MoneyPuck ${number(v.moneypuck, 0)}` : label;
          }).join(" · ");
          reliability.body.append(node("p", "comparison-warning", `${item.goalie.name} · ${gid} · ${message}. Se conservan los valores de cada fuente.`));
        }
      }
    }
    render();
    if (location.hash === "#sap-goalies") root.scrollIntoView({ block: "start" });
    let timer = setInterval(render, 60000);
    window.addEventListener("pagehide", () => { clearInterval(timer); timer = null; });
    window.addEventListener("pageshow", () => { render(); if (timer === null) timer = setInterval(render, 60000); });
    document.addEventListener("visibilitychange", () => { if (!document.hidden) render(); });
  } catch (error) {
    content.replaceChildren(node("p", "alert", `No se pudo mostrar el análisis de porteros: ${error.message}`));
    console.warn("Porteros NHL:", error);
  } finally {
    root.setAttribute("aria-busy", "false");
  }
}
