export const ZONE = "America/Caracas";
const KEY = "sap:nba:following:v1";
export const val = value => value === null || value === undefined ? "—" : String(value);
export const yes = value => value === null || value === undefined ? "—" : value ? "Sí" : "No";
export function el(tag, cls = "", text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = String(text);
  return node;
}
export function when(value, options = {dateStyle:"short",timeStyle:"short"}) {
  const date = new Date(value);
  return value && Number.isFinite(date.getTime()) ? new Intl.DateTimeFormat("es-VE", {timeZone:ZONE,...options}).format(date) : "—";
}
export function today() {
  return new Intl.DateTimeFormat("en-CA", {timeZone:ZONE,year:"numeric",month:"2-digit",day:"2-digit"}).format(new Date());
}
export function safeLink(url) {
  try { const u = new URL(url); return u.protocol === "https:" && ["site.api.espn.com","www.espn.com","official.nba.com","www.nba.com"].includes(u.hostname) ? u.href : null; }
  catch { return null; }
}
export function notice(text) {
  const node = document.getElementById("nba-notice");
  node.textContent = text; node.hidden = !text;
}
export async function loadData() {
  const response = await fetch("data/nba/context.json", {cache:"no-store"});
  if (!response.ok) throw Error("No se pudo cargar el contexto NBA. Ejecuta la actualización NBA en Actions.");
  const data = await response.json();
  if (data.schema_version !== 1 || data.sport !== "NBA" || !Array.isArray(data.games) || !data.contexts || !Number.isFinite(new Date(data.updated_at).getTime())) throw Error("Los datos NBA guardados no tienen un formato válido.");
  let status = null;
  try { const r = await fetch("data/nba/status.json", {cache:"no-store"}); if (r.ok) status = await r.json(); } catch {}
  const messages = [];
  if (data.date !== today()) messages.push("La jornada guardada es de otra fecha.");
  if (Date.now() - new Date(data.updated_at).getTime() > 4 * 3600000) messages.push("Datos de más de 4 horas: revisa la actualización en Actions.");
  if (status?.status === "error") messages.push("La última descarga falló; se conserva la información anterior.");
  if (data.warnings?.length) messages.push("Hay fuentes pendientes: consulta Estado de los datos.");
  notice(messages.join(" "));
  document.getElementById("nba-updated").textContent = `Actualizado: ${when(data.updated_at)} (Caracas) · ESPN`;
  renderHealth(data, status);
  return data;
}
export function renderHealth(data, status) {
  const root = document.getElementById("nba-health"); root.replaceChildren();
  const labels = {calendar:"Calendario, carga y forma",standings:"Clasificación actual",injuries:"Disponibilidad · ESPN",official_injuries:"Reporte oficial · NBA"};
  for (const [key, label] of Object.entries(labels)) {
    const source = data.sources?.[key] || {};
    const box = el("div", "nba-entry");
    box.append(el("h3", "", label));
    const stale = source.updated_at && Date.now() - new Date(source.updated_at).getTime() > 4 * 3600000;
    box.append(el("p", source.status !== "ok" || stale ? "nba-warn" : "muted",
      source.status === "ok" ? (stale ? "Datos antiguos" : "Descargado") : source.status === "partial" ? "Cobertura parcial" : source.status === "error" ? "Error de consulta · —" : "Pendiente de integrar"));
    if (source.updated_at) box.append(el("p", "nba-note", `${when(source.updated_at)} · Caracas`));
    if (key === "calendar" && source.teams) box.append(el("p", "nba-note", `${source.teams}/30 equipos · ${source.season_games} encuentros de calendario`));
    if (key === "calendar") box.append(el("p", "nba-note", "Carga: todos los tipos de competición descargados. Forma: competición del encuentro, antes de su inicio."));
    if (key === "injuries") box.append(el("p", "nba-note", "Avisos actuales; no confirman quintetos ni reconstruyen la previa de partidos iniciados."));
    if (key === "official_injuries" && Number.isInteger(source.total_teams)) box.append(el("p","nba-note",`${source.covered_teams}/${source.total_teams} equipos con reporte verificado`));
    const href = safeLink(source.url);
    if (href) { const a = el("a", "nba-source-link", "Consultar fuente"); a.href = href; a.target = "_blank"; a.rel = "noopener noreferrer"; box.append(a); }
    root.append(box);
  }
  if (status) root.append(el("p", "nba-note", `Último intento: ${when(status.attempted_at)} · ${status.status === "error" ? "Falló" : status.status === "partial" ? "Con avisos" : "Completado"}`));
  root.append(el("p", "nba-note", "Actualización programada: cada 2 horas. La descarga desde Actions debe quedar verificada."));
}
export function teamView(team, condition) {
  const box = el("div", "nba-team");
  try {
    const url = new URL(team.logo);
    if (url.protocol === "https:" && url.hostname === "a.espncdn.com") {
      const img = el("img"); img.src = url.href; img.alt = `Logo ${team.name}`; img.width = 70; img.height = 70;
      img.addEventListener("error",()=>img.remove(),{once:true}); box.append(img);
    }
  } catch {}
  box.append(el("strong", "", team.name), el("p", "small muted", `${team.location || ""} · ${condition}`));
  return box;
}
export function gameHeader(game) {
  const box = el("section", "game");
  const labels = {scheduled:"Programado",live:"En juego · Dato guardado",final:"Finalizado",postponed:"Pospuesto / demorado",cancelled:"Cancelado"};
  const row = el("div", "section-head"); row.append(el("span","badge", labels[game.status] || "Por verificar"),el("span","small muted",{1:"Pretemporada",2:"Temporada regular",3:"Playoffs"}[game.season_type] || "NBA"));
  const match = el("div", "nba-match"); const center = el("div");
  const score = ["live","final"].includes(game.status) && Number.isFinite(game.awayTeam.score) && Number.isFinite(game.homeTeam.score);
  center.append(el("div","nba-score", score ? `${game.awayTeam.score}–${game.homeTeam.score}` : game.time_valid === false ? "Por confirmar" : when(game.startTimeUTC,{hour:"2-digit",minute:"2-digit"})),el("p","small muted", "Caracas"));
  match.append(teamView(game.awayTeam,"Visitante"),center,teamView(game.homeTeam,"Local"));
  box.append(row,match,el("p","small muted",[game.venue.name,game.venue.city,game.neutral ? "Sede neutral" : ""].filter(Boolean).join(" · ") || "Sede por confirmar"));
  return box;
}
function readSaved() {
  const raw = localStorage.getItem(KEY);
  if (!raw) return [];
  const stored = JSON.parse(raw);
  if (!Array.isArray(stored)) throw Error("Seguimiento no válido");
  return stored.filter(s => /^\d+$/.test(s.id) && typeof s.away === "string" && typeof s.home === "string");
}
export function saveButton(game, onChange = () => {}) {
  const button = el("button"); button.type = "button";
  const message = el("p", "nba-save-message"); message.setAttribute("role","status");
  const wrap = el("div"); wrap.append(button,message);
  function refresh() {
    try { const saved = readSaved().some(g => g.id === game.id); button.setAttribute("aria-pressed",String(saved)); button.textContent = saved ? "Quitar de seguimiento" : "Guardar partido"; }
    catch { button.disabled = true; button.textContent = "Seguimiento no disponible"; message.textContent = "No se pudo leer el seguimiento de este navegador."; }
  }
  button.addEventListener("click",()=>{
    try {
      const saved = readSaved(); const exists = saved.some(g=>g.id===game.id);
      localStorage.setItem(KEY,JSON.stringify(exists ? saved.filter(g=>g.id!==game.id) : [...saved,{id:game.id,away:game.awayTeam.name,home:game.homeTeam.name,start:game.startTimeUTC}]));
      message.textContent = ""; refresh(); onChange();
    } catch { message.textContent = "No se pudo guardar el cambio en este navegador."; }
  });
  refresh(); return wrap;
}
export function following(data) {
  const root = document.getElementById("nba-following"); if (!root) return;
  root.replaceChildren();
  try {
    const saved = readSaved();
    if (!saved.length) root.append(el("p","nba-note","Todavía no hay encuentros NBA guardados."));
    for (const g of saved) {
      const box = el("div","nba-entry"); const available = data.games.find(v=>v.id===g.id);
      const title = el(available ? "a" : "p","",`${g.away} vs ${g.home}`);
      if (available) title.href = `nba-partido.html?id=${encodeURIComponent(g.id)}`;
      box.append(title,el("p","nba-note", `${when(g.start)} · ${available ? "En la jornada disponible" : "Fuera de la jornada disponible"}`));
      const remove = el("button","","Quitar");remove.type="button";
      remove.addEventListener("click",()=>{try{localStorage.setItem(KEY,JSON.stringify(readSaved().filter(s=>s.id!==g.id))); location.reload();}catch{notice("No se pudo modificar el seguimiento.");}});
      box.append(remove);root.append(box);
    }
  } catch {root.append(el("p","nba-warn","No se pudo leer el seguimiento de este navegador."));}
}
export function table(headings, rows) {
  const t = el("table"),thead=el("thead"),tr=el("tr");
  for (const heading of headings) {const th=el("th","",heading);th.scope="col";tr.append(th);}
  thead.append(tr);const body=el("tbody");
  for (const row of rows) {const r=el("tr");row.forEach((value,i)=>{const cell=el(i ? "td" : "th","",val(value));if(!i)cell.scope="row";r.append(cell);});body.append(r);}
  t.append(thead,body);return t;
}
export function panel(title, ...children) {const p=el("section","nba-panel");p.append(el("h2","",title),...children);return p;}
