import {el, panel, table, when} from "./shared.js?v=8cd0bdfadb40";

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

function rowTitle(player) {
  const role = player.starts > player.bench ? ["start", "Titular habitual"]
    : player.bench > player.starts ? ["bench", "Banco habitual"] : ["mixed", "Rol mixto"];
  const label = el("div", "nba-rot-player");
  label.append(el("strong", "nba-rot-name", player.name),
    el("span", `nba-rot-badge nba-rot-${role[0]}`, role[1]));
  return label;
}

function minutesTable(players) {
  const t = table(["Jugador", "Min/PJ", "Titular", "Banco"],
    players.map(p => [p.name, decimal.format(p.minutes), p.starts, p.bench]));
  t.classList.add("nba-rot-table");
  const scale = Math.max(48, ...players.map(p => p.minutes));
  for (const [index, p] of players.entries()) {
    const cells = t.tBodies[0].rows[index].cells;
    cells[0].replaceChildren(rowTitle(p));
    const meter = el("span", "nba-rot-meter");
    meter.setAttribute("aria-hidden", "true");
    const fill = el("span");
    fill.style.width = `${100 * p.minutes / scale}%`;
    meter.append(fill);
    cells[1].replaceChildren(el("strong", "nba-rot-minutes", decimal.format(p.minutes)), meter);
    for (const [i, key, role] of [[2,"starts","start"],[3,"bench","bench"]]) {
      cells[i].replaceChildren(el("span", `nba-rot-count ${p[key] ? "nba-rot-"+ role : "nba-rot-zero"}`, p[key]));
    }
  }
  return t;
}

function scorecard(label, value, note, emphasis = false) {
  const item = el("div", `nba-rot-score${emphasis ? " nba-rot-score-focus" : ""}`);
  item.append(el("span", "nba-rot-kicker", label), el("strong", "nba-rot-value", value),
    el("span", "nba-rot-detail", note));
  return item;
}

function history(row) {
  const fragment = document.createDocumentFragment();
  if (!row?.verified) {
    fragment.append(el("p", "nba-warn", row?.expected === 0 ? "No hay partidos previos en esta ventana." : "— · Aún no hay box scores verificados para esta selección."));
    return fragment;
  }
  const leader = row.players[0];
  const reserves = row.players.filter(p => p.bench > 0);
  const first = reserves.filter(p => p.first > 0).sort((a,b) => b.first - a.first || b.minutes - a.minutes);
  const summary = el("div", "nba-rot-scoreboard");
  if (leader) summary.append(scorecard("Más minutos por aparición", min(leader.minutes), leader.name, true));
  summary.append(scorecard("Cobertura de la muestra", `${row.verified} de ${row.expected}`,
    "Partidos con acta verificada"));
  if (row.verified < row.expected) summary.lastChild.classList.add("nba-rot-partial");
  fragment.append(summary);
  const firstBox = panel("Primeros en entrar desde el banco");
  firstBox.classList.add("nba-rot-surface");
  firstBox.append(el("p", "nba-rot-detail",
    `Primer cambio anotado en el 1.er cuarto · ${row.first_sample} de ${row.verified} partidos verificados. Si entran juntos, cuentan ambos.`));
  if (first.length) {
    const grid = el("ul", "nba-rot-reserves");
    for (const p of first.slice(0, 4)) {
      const item = el("li", "nba-rot-reserve");
      item.append(el("strong", "nba-rot-name", p.name),
        el("span", "nba-rot-count nba-rot-bench", `${p.first} de ${row.first_sample} partidos`));
      grid.append(item);
    }
    firstBox.append(grid);
  } else firstBox.append(el("p", "muted", "— · Sin primeros cambios verificables."));
  const rotation = panel("Minutos y rol", minutesTable(row.players),
    el("p", "nba-note", "Titular y Banco cuentan las apariciones en cada rol. Min/PJ es el promedio de los partidos que jugó, no una proyección para hoy."));
  rotation.classList.add("nba-rot-surface", "nba-rot-minutes-panel");
  const absences = panel("¿Quién jugó más cuando faltó un compañero?");
  absences.classList.add("nba-rot-surface", "nba-rot-absences");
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
  const heading = el("header", "nba-rot-heading");
  const title = el("div");
  title.append(el("p", "nba-rot-kicker", "NBA · HISTORIAL PREPARTIDO"), el("h2", "", "Rotación y minutos"));
  heading.append(title, el("span", "nba-rot-source", "Datos de ESPN"));
  root.replaceChildren(heading, content);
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
  const controls = el("div", "nba-rot-controls"), current = {team: "away", range: "five"};
  root.insertBefore(controls, content);
  function refresh(selection) {
    controls.replaceChildren(choices("Equipo", teamOptions, current.team, "rotationTeam"),
      choices("Período", ranges, current.range, "rotationRange"));
    content.replaceChildren(history(row.teams[current.team].windows?.[current.range]));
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
