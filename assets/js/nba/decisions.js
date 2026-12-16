import {el, today, when} from "./shared.js?v=4a364ea5c2f9";

const VERSION = "nba-team-pace-efficiency-v0.1";
const fmt = new Intl.NumberFormat("es-VE", {maximumFractionDigits:1});
const validTime = v => typeof v === "string" && Number.isFinite(Date.parse(v));
const pct = p => fmt.format(100 * p) + " %";

export function pregameRows(context, snapshot, day, now) {
  if (context?.schema_version !== 1 || context.sport !== "NBA" ||
      context.date !== day || !Array.isArray(context.games)) return null;
  const usable = snapshot?.schema_version === 1 && snapshot.date === day &&
    snapshot.model === VERSION && snapshot.preview === false && snapshot.experimental === true &&
    validTime(snapshot.updated_at) && Date.parse(snapshot.updated_at) <= now;
  const games = context.games.filter(g => typeof g?.id === "string" &&
    /^\d{6,15}$/.test(g.id) && typeof g.awayTeam?.name === "string" && typeof g.homeTeam?.name === "string");
  const rows = games.map(g => {
    const entry = usable ? snapshot.games?.[g.id] : null;
    const r = entry?.record;
    const f = r?.forecast;
    const start = Date.parse(g.startTimeUTC), capture = Date.parse(r?.captured_at);
    const upcoming = g.status === "scheduled" && g.time_valid === true && start > now && g.date === day;
    const verified = entry?.state === "captured" && r?.version === VERSION &&
      r.game?.id === g.id && r.game.start === g.startTimeUTC && r.game.date === day &&
      ["home","away"].every(s => r.game.teams?.[s] === g[s+"Team"].id) &&
      validTime(r.captured_at) && capture <= Date.parse(snapshot.updated_at) && capture < start &&
      Number.isFinite(f?.home_win) && f.home_win >= 0 && f.home_win <= 1 &&
      Number.isFinite(f.total) && f.total > 0;
    return {g, upcoming, forecast: verified ? f : null, changed: entry?.state === "fixture_changed"};
  }).sort((a,b) => Date.parse(a.g.startTimeUTC) - Date.parse(b.g.startTimeUTC));
  return {
    rows: rows.filter(r => r.upcoming),
    registered: rows.filter(r => r.forecast).length,
    total: rows.length,
    evaluation: usable ? snapshot.evaluation : null,
    updated: usable ? snapshot.updated_at : null
  };
}

const box = (title, value) => {
  const card = el("div", "dc-box");
  card.append(el("span", "dc-label", title), el("strong", "dc-value", value));
  return card;
};
const row = (label,value) => {
  const line = el("div","dc-row");
  line.append(el("span","",label),el("strong","",value));
  return line;
};

export async function initializeNBACenter(get = fetch, clock = Date.now) {
  const panel = document.getElementById("decision-panel");
  if (!panel) return;
  const status = document.getElementById("nba-dc-status");
  const note = document.getElementById("nba-dc-note");
  const list = document.getElementById("nba-dc-games");
  const jornada = document.getElementById("jornada-panel");
  const navGame = document.getElementById("nba-nav-jornada");
  const navDecisions = document.getElementById("nba-nav-decisiones");
  const render = async () => {
    const load = async path => {
      try {const r = await get(path,{cache:"no-store",signal:AbortSignal.timeout(7000)});return r.ok ? await r.json() : null;}
      catch {return null;}
    };
    const [context, snapshot] = await Promise.all([load("data/nba/context.json"),load("data/nba/model_status.json")]);
    const data = pregameRows(context,snapshot,today(),clock());
    list.replaceChildren();
    if (!data) {
      status.replaceChildren(box("Registro prepartido","—"),box("Resultados evaluados","—"));
      note.textContent = "No se pudo verificar la jornada de hoy. No se muestran pronósticos de otra fecha.";
      return;
    }
    const evalGames = data.evaluation?.games;
    status.replaceChildren(box("Registros de hoy",data.registered+" / "+data.total),
      box("Partidos evaluados",Number.isSafeInteger(evalGames)&&evalGames>=0 ? evalGames : "—"));
    note.textContent = data.updated ?
      "Último registro consultado: "+when(data.updated)+" · Caracas. Solo partidos por empezar." :
      "Aún no hay pronósticos prepartido verificables para esta jornada.";
    if (!data.rows.length) {
      list.append(el("p","dc-muted","No hay partidos de hoy pendientes de comenzar."));
      return;
    }
    for (const {g,forecast,changed} of data.rows) {
      const card = el("article","dc-box");
      card.append(el("span","dc-label",when(g.startTimeUTC,{hour:"numeric",minute:"2-digit"})+" · Caracas"),
        el("h4","",g.awayTeam.name+" vs "+g.homeTeam.name));
      if (forecast) card.append(row(g.awayTeam.name,pct(1-forecast.home_win)),
        row(g.homeTeam.name,pct(forecast.home_win)),row("Total proyectado",fmt.format(forecast.total)),
        el("p","dc-muted","Ganador final, incluida la prórroga."));
      else card.append(el("p","dc-muted",changed ? "Cambió el encuentro. No se usa el registro anterior." : "Sin pronóstico prepartido verificado."));
      const a = el("a","dc-match-link","Ver modelo del partido");
      a.href = "nba-partido.html?id="+encodeURIComponent(g.id)+"#nba-model";card.append(a);list.append(card);
    }
  };
  let pending = false;
  async function sync() {
    const active = location.hash === "#decisiones";
    jornada.hidden = active;panel.hidden = !active;
    const current = active ? navDecisions : navGame, inactive = active ? navGame : navDecisions;
    current.setAttribute("aria-current","location");inactive.removeAttribute("aria-current");
    if (active && !pending) {
      pending = true;
      try { await render(); } finally { pending = false; }
    }
  }
  window.addEventListener("hashchange",sync);
  setInterval(() => { if (!document.hidden && location.hash === "#decisiones") void sync(); }, 60000);
  await sync();
}
if (typeof document !== "undefined") void initializeNBACenter();
