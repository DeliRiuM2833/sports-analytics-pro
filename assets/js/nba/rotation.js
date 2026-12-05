import {el, panel, table, when} from "./shared.js?v=nba-b1-v1";

const sides = ["away", "home"];
const ranges = [["five", "Últimos 5"], ["ten", "Últimos 10"], ["season", "Temporada"]];
const decimal = new Intl.NumberFormat("es-VE", {minimumFractionDigits: 1, maximumFractionDigits: 1});
const min = value => decimal.format(value) + " min";

function choices(label, options, active, selection) {
  const group = el("div", "nba-switch");
  group.setAttribute("role", "group");
  group.setAttribute("aria-label", label);
  for (const [value, name] of options) {
    const button = el("button", "", name);
    button.type = "button";
    button.dataset[selection] = value;
    button.setAttribute("aria-pressed", String(value === active));
    group.append(button);
  }
  return group;
}

function history(date, row) {
  const fragment = document.createDocumentFragment();
  if (!row?.verified) {
    fragment.append(el("p", "nba-warn", row?.expected === 0 ? "No hay partidos previos en esta ventana." : "— · Aún no hay box scores verificados para esta selección."));
    return fragment;
  }
  fragment.append(el("p", row.verified < row.expected ? "nba-warn" : "nba-note",
    `${row.verified} de ${row.expected} partidos verificados · Minutos por aparición · ${date}`));
  const reserves = row.players.filter(p => p.bench > 0);
  const first = reserves.filter(p => p.first > 0).sort((a,b) => b.first - a.first || b.minutes - a.minutes);
  const firstBox = panel("Primeros en entrar desde el banco");
  firstBox.append(el("p", "nba-note", `Primer cambio registrado en el primer cuarto: ${row.first_sample} de ${row.verified} partidos. Si entran juntos, cuentan ambos.`));
  if (first.length) {
    for (const p of first.slice(0, 4)) firstBox.append(el("p", "", `${p.name} · ${p.first} de ${row.first_sample} partidos`));
  } else firstBox.append(el("p", "muted", "— · Sin primeros cambios verificables."));
  const rotation = panel("Minutos y rol",
    table(["Jugador", "Min/PJ", "Titular", "Banco"], row.players.map(p => [p.name, decimal.format(p.minutes), p.starts, p.bench])),
    el("p", "nba-note", "Titular y Banco indican cuántos partidos jugó en cada rol. El promedio cuenta solo sus apariciones; no proyecta minutos para hoy."));
  const absences = panel("¿Quién jugó más cuando faltó un compañero?");
  if (!row.absences.length) absences.append(el("p", "muted", row.official_known
    ? "El reporte oficial previo no lista bajas para comparar."
    : "— · No hay un reporte oficial previo verificable para cruzar las bajas."));
  for (const absent of row.absences) {
    absences.append(el("h3", "", absent.name));
    if (!absent.matched) {
      absences.append(el("p", "muted", "— · No se pudo vincular al jugador con el historial de esta ventana."));
      continue;
    }
    absences.append(el("p", "nba-note", `${absent.present} partidos donde jugó · ${absent.absent} donde no registró minutos.`));
    if (absent.players.length) {
      absences.append(table(["Compañero", "Con él", "Sin él", "Cambio"], absent.players.map(
        p => [p.name, `${min(p.with_minutes)} (${p.present} PJ)`, `${min(p.without_minutes)} (${p.absent} PJ)`, `+${min(p.difference)}`])));
    } else absences.append(el("p", "muted", "Sin aumentos respaldados por al menos tres apariciones comparables de cada lado."));
  }
  absences.append(el("p", "nba-note", "«Sin él» compara partidos completos donde no jugó, no minutos en el banco. Es histórico: no demuestra la causa ni garantiza el reparto de hoy."));
  fragment.append(firstBox, rotation, absences);
  return fragment;
}

export async function loadRotation(root, game, date) {
  if (!root) return;
  const content = el("div");
  content.setAttribute("aria-live", "polite");
  root.hidden = false;
  root.replaceChildren(el("h2", "", "Rotación y minutos"), el("p", "nba-note", "Historial previo al partido · ESPN"), content);
  content.append(el("p", "muted", "Cargando historial…"));
  let row, report;
  try {
    const response = await fetch("data/nba/rotation.json", {cache: "no-store"});
    if (!response.ok) throw Error();
    report = await response.json();
    row = report.games?.[game.id];
    if (report.schema_version !== 1 || report.date !== date || report.source !== "ESPN"
        || !Number.isFinite(Date.parse(report.updated_at)) || row?.cutoff !== game.startTimeUTC
        || sides.some(side => row.teams?.[side]?.team_id !== game[side + "Team"].id)) throw Error();
  } catch {
    content.replaceChildren(el("p", "nba-warn", "— · El historial de rotación aún no está disponible para este partido."));
    document.getElementById("nba-health")?.append(el("p", "nba-note", "Rotación NBA: informe pendiente o no compatible con esta jornada."));
    return;
  }
  const teamOptions = sides.map(s => [s, game[s + "Team"].name]);
  const controls = el("div"), current = {team: "away", range: "five"};
  root.insertBefore(controls, content);
  function refresh(selection) {
    controls.replaceChildren(choices("Equipo", teamOptions, current.team, "rotationTeam"),
      choices("Período", ranges, current.range, "rotationRange"));
    content.replaceChildren(history(date, row.teams[current.team].windows?.[current.range]));
    if (selection) {
      [...controls.querySelectorAll("button")].find(b => b.dataset[selection] === current[
        selection === "rotationTeam" ? "team" : "range"])?.focus({preventScroll:true});
    }
  }
  controls.addEventListener("click", event => {
    const b = event.target.closest("button");
    if (b?.dataset.rotationTeam) {
      current.team = b.dataset.rotationTeam; refresh("rotationTeam");
    } else if (b?.dataset.rotationRange) {
      current.range = b.dataset.rotationRange; refresh("rotationRange");
    }
  });
  refresh();
  document.getElementById("nba-health")?.append(el("p", "nba-note",
    `Rotación NBA · ESPN · ${report.coverage.verified}/${report.coverage.expected} box scores validados · ${when(report.updated_at)} (Caracas).`));
}
