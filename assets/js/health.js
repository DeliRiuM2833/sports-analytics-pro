import {healthKind,healthLabels,healthGroupNotes} from "./health-display.js?v=nhl-vigencia-v1";
import {readDecisionView,inspectDecisions,decisionsDetail} from "./decisions-health.js?v=decisions-v1";
import {inspectCoreScore,coreScoreDetail} from './core-score-health.js?v=core-score-v1';
import {inspectSuite,suiteStatusDetail} from './suite-model-health.js?v=suite-v1';
import {inspectTotalsStatus,totalsStatusDetail} from './totals-model-health.js?v=totals-shadow-v1';
import {inspectModelRisk,riskStatusDetail} from './risk-model-health.js?v=model-risk-v1';
import {inspectGoalsStatus,goalsStatusDetail} from './goals-model-health.js?v=goals-shadow-v1';
import { inspectModelStatus, modelStatusDetail } from './model-health.js?v=model-registry-v1';
import { inspectPlayers } from './players-health.js?v=players-v1';
import { inspectLineups } from "./lineups-health.js?v=lineups-v1";
import { inspectMatchupData } from "./matchup-health.js?v=matchup-data-v1";
import { inspectGoalieStarters } from "./goalie-starters-health.js?v=goalies-danger-v1";
import { inspectGoalies } from "./goalie-health.js?v=goalies-danger-v1";
import { inspectSpecialTeams } from "./special-teams.js?v=special-teams-1794360748";
// special-teams-health-v1
// advanced-data-health-v1
const zone = "America/Caracas";
const limits = {
  Calendario: 3,
  Contexto: 26,
  Clasificación: 26,
  "Estadísticas avanzadas": 26,
  "Equipos especiales": 26,
  "Matchup táctico": 26,
  "Porteros": 26
};

function node(tag, className, text) {
  const item = document.createElement(tag);
  if (className) item.className = className;
  if (text !== undefined) item.textContent = text;
  return item;
}

function today() {
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone: zone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit"
  }).formatToParts(new Date());
  const value = type => parts.find(part => part.type === type).value;
  return `${value("year")}-${value("month")}-${value("day")}`;
}

async function readFile(name) {
  const response = await fetch(`data/nhl/${name}.json`, {
    cache: "no-store"
  });
  if (!response.ok) throw new Error("No disponible");
  return response.json();
}

function inspect(name, data, schedule) {
  if (name === "Centro de decisiones") return inspectDecisions(data, schedule);
  if (name === "Marcador base") return inspectCoreScore(data,schedule);
  if (["Marcador ampliado", "Props modeladas", "Escenarios del modelo"].includes(name)) return inspectSuite(data, schedule);
  if (name === "Totales de goles") return inspectTotalsStatus(data, schedule);
  if (name === "Riesgo del modelo") return inspectModelRisk(data, schedule);
  if (name === "Proyección de goles") return inspectGoalsStatus(data, schedule);
  if (!data) return "No se pudo cargar";
  const timestamp = new Date(data.updated_at).getTime();

  if (!Number.isFinite(timestamp)) return "Fecha no válida";
  if (timestamp > Date.now() + 5 * 60000) {
    return "Fecha futura: revisar reloj o datos";
  }
  if (data.date !== schedule.date) return "Corresponde a otra jornada";
  if (data.date !== today()) return "La jornada guardada es de otra fecha";

  if (name === "Modelo predictivo") return inspectModelStatus(data, schedule);

  if (name === "Titulares de porteros") {
    return inspectGoalieStarters(data, schedule);
  }

  if (name === "Rendimiento individual") return inspectPlayers(data, schedule);

  if (name === "Alineaciones y bajas") {
    return inspectLineups(data, schedule);
  }

  if (name === "Contexto") {
    const complete = schedule.games.every(game => {
      const pair = data.games?.[String(game.id)];
      return pair?.away?.team_id === game.awayTeam.id
        && pair?.home?.team_id === game.homeTeam.id;
    });
    if (!data.games || !complete) return "Falta contexto de algún partido";
  }

  if (name === "Clasificación") {
    const cutoff = new Date(`${schedule.date}T12:00:00Z`);
    cutoff.setUTCDate(cutoff.getUTCDate() - 1);
    if (data.as_of_date !== cutoff.toISOString().slice(0, 10)) {
      return "Fecha de corte inesperada";
    }
    if (!Array.isArray(data.standings) || !data.standings.length) {
      return "Clasificación incompleta";
    }
    const teams = new Set(data.standings.map(team =>
      typeof team.teamAbbrev === "string"
        ? team.teamAbbrev : team.teamAbbrev?.default
    ));
    if (!schedule.games.every(game =>
      teams.has(game.awayTeam.abbrev) && teams.has(game.homeTeam.abbrev)
    )) {
      return "Faltan equipos en la clasificación";
    }
  }

  if (name === "Estadísticas avanzadas") {
    if (data.schema_version !== 1 || data.situation !== "5on5" ||
        data.time_unit !== "seconds" || data.source?.name !== "MoneyPuck") {
      return "Formato o situación de juego inesperados";
    }
    if (data.coverage_verified !== true) return "Hay muestras incompletas";

    const keys = ["xgf_per60", "xga_per60", "xgd_per60",
      "xgf_pct", "corsi_pct", "fenwick_pct"];
    // extended-team-health-v1
    const groups = Object.values(data.metric_groups || {});
    if (groups.some(group => !Array.isArray(group) ||
        group.some(key => typeof key !== "string"))) {
      return "Grupos de métricas inválidos";
    }
    for (const key of groups.flat()) {
      if (!keys.includes(key)) keys.push(key);
    }

    for (const game of schedule.games) {
      const pair = data.games?.[String(game.id)];

      for (const side of ["away", "home"]) {
        const team = pair?.[side];
        if (team?.team_id !== game[`${side}Team`].id) {
          return "Faltan estadísticas de algún equipo";
        }

        for (const window of ["season", "last10", "last5"]) {
          const period = team.periods?.[window];
          if (!period || period.coverage_verified !== true) {
            return "Hay ventanas sin cobertura completa";
          }
          if (!Number.isInteger(period.sample_games) ||
              period.sample_games < 0 ||
              !Array.isArray(period.game_ids) ||
              !Array.isArray(period.expected_game_ids)) {
            return "Muestra inválida";
          }

          const actual = new Set(period.game_ids.map(String));
          const expected = new Set(period.expected_game_ids.map(String));

          if (actual.has(String(game.id))) {
            return "El corte incluye el partido analizado";
          }
          if (actual.size !== period.sample_games ||
              expected.size !== period.expected_games ||
              actual.size !== expected.size ||
              [...expected].some(id => !actual.has(id))) {
            return "Muestra incompleta";
          }
          if (period.sample_games === 0) {
            return "Algún equipo aún no tiene muestra previa";
          }
          if (!Number.isFinite(period.sample_minutes) ||
              period.sample_minutes <= 0 ||
              keys.some(key => !Number.isFinite(period.metrics?.[key]))) {
            return "Faltan minutos o métricas 5v5";
          }

          const metrics = period.metrics;
          if (metrics.xgf_per60 < 0 || metrics.xga_per60 < 0 ||
              ["xgf_pct", "corsi_pct", "fenwick_pct"].some(
                key => metrics[key] < 0 || metrics[key] > 100)) {
            return "Métricas fuera de rango";
          }
        }
      }
    }
  }
  if (name === "Matchup táctico") {
    const issue = inspectMatchupData(data.advanced, data.special, schedule);
    if (issue) return issue;
  }

  if (name === "Equipos especiales") {
    const issue = inspectSpecialTeams(data, schedule);
    if (issue) return issue;
    if (schedule.games.some(game => ["away", "home"].some(side =>
        data.games[String(game.id)][side].periods.season.sample_games === 0))) {
      return "Algún equipo aún no tiene muestra previa";
    }
  }

  if (name === "Porteros") {
    const issue = inspectGoalies(data, schedule);
    if (issue) return issue;
  }

  if (Date.now() - timestamp > limits[name] * 3600000) {
    return `Más de ${limits[name]} horas sin renovar`;
  }
  return null;
}

function updatedLabel(data) {
  const timestamp = new Date(data?.updated_at).getTime();
  if (!Number.isFinite(timestamp)) return "";

  const minutes = Math.max(0, Math.floor((Date.now() - timestamp) / 60000));
  const age = minutes < 1 ? "hace menos de 1 min"
    : minutes < 60 ? `hace ${minutes} min`
    : `hace ${Math.floor(minutes / 60)} h ${minutes % 60} min`;

  const date = new Intl.DateTimeFormat("es-VE", {
    timeZone: zone,
    dateStyle: "short",
    timeStyle: "short"
  }).format(new Date(timestamp));

  return `${date} · ${age}`;
}

export async function initializeDataHealth(schedule) {
  if (document.getElementById("data-health-notice")) return;

  const notice = node("p", "context");
  notice.id = "data-health-notice";
  notice.setAttribute("role", "status");
  notice.hidden = true;
  document.querySelector(".intro")?.after(notice);

  const panel = document.querySelector("aside .side:nth-child(2)");
  const entry = node("div", "entry");
  const lines = node("div");
  const heading=node("h3", "", "Vigencia de los datos");
  heading.id="nhl-data-vigencia";
  entry.append(heading, lines);
  panel?.append(entry);

  const results = await Promise.allSettled([
    readFile("context"),
    readFile("standings"),
    readFile("advanced"),
    readFile("special_teams"),
    readFile("goalies"),
    readFile("goalie_starters"),
    readFile("lineups"),
    readFile("players"),
    readFile("model_status"),
    readFile("model_goals_status"),
    readFile("model_totals_status"),
    readFile("model_risk"),
    readFile("model_suite_status"),
    readFile("model_core_score_status"),
    readDecisionView(),
  ]);

  const records = [
    ["Calendario", schedule],
    ["Centro de decisiones", results[14].status === "fulfilled" ? results[14].value : null],
    ["Contexto", results[0].status === "fulfilled"
      ? results[0].value : null],
    ["Clasificación", results[1].status === "fulfilled"
      ? results[1].value : null],
    ["Estadísticas avanzadas", results[2].status === "fulfilled"
      ? results[2].value : null],
    ["Equipos especiales", results[3].status === "fulfilled"
      ? results[3].value : null],
    ["Porteros", results[4].status === "fulfilled"
      ? results[4].value : null],
    ["Titulares de porteros", results[5].status === "fulfilled"
      ? results[5].value : null],
    ["Alineaciones y bajas", results[6].status === "fulfilled"
      ? results[6].value : null],
    ["Rendimiento individual", results[7].status === "fulfilled" ? results[7].value : null],
    ["Modelo predictivo", results[8].status === "fulfilled" ? results[8].value : null],
    ["Proyección de goles", results[9].status === "fulfilled" ? results[9].value : null],
    ["Totales de goles", results[10].status === "fulfilled" ? results[10].value : null],
    ["Riesgo del modelo", results[11].status === "fulfilled" ? results[11].value : null],
    ["Marcador base",results[13].status === "fulfilled" ? results[13].value : null],
    ...["Marcador ampliado", "Props modeladas", "Escenarios del modelo"].map(name=>[name,results[12].status === "fulfilled" ? results[12].value : null]),
  ];

  const advanced = results[2].status === "fulfilled" ? results[2].value : null;
  const special = results[3].status === "fulfilled" ? results[3].value : null;
  records.push(["Matchup táctico", advanced && special ? {
    date: advanced.date, updated_at: Math.min(Date.parse(advanced.updated_at), Date.parse(special.updated_at)),
    advanced, special
  } : null]);

  function render() {
    const open = new Map([...lines.querySelectorAll("details")].map(d=>[d.dataset.kind,d.open]));
    lines.replaceChildren();
    const groups = {review:[],partial:[],monitor:[],ok:[]};
    const problems = [];

    for (const [name, data] of records) {
      const problem = inspect(name, data, schedule);
      const line = node("p", "health-line");
      const kind=healthKind(name,problem);
      line.dataset.state = kind === "review" ? "warning" : kind;
      if(kind==="review")problems.push(name);
      const queried = Object.values(data?.games || {}).map(pair => Date.parse(pair.checked_at))
        .filter(Number.isFinite);
      const labelData = name === "Centro de decisiones" ? data?.data : name === "Titulares de porteros"
        ? { updated_at: data?.source?.checked_at || (queried.length ? Math.max(...queried) : undefined) }
        : data;
      line.append(
        node("span", "", `${name}: ${problem || "Vigente"}`),
        node("span", "small muted", updatedLabel(labelData))
      );
      if (name === "Centro de decisiones") {const detail=node("span","small muted",decisionsDetail(data,schedule));detail.style.display="block";line.firstElementChild.append(detail);}
      if (name === "Estadísticas avanzadas") {
        const detail = node("span", "small muted",
          "advanced.json · 5v5 · xGF/60, xGA/60, xGD/60, xGF%, Corsi% y Fenwick%." +
          (data?.metric_groups?.offense ? " Incluye ataque, defensa y ritmo." : ""));
        detail.style.display = "block";
        line.firstElementChild.append(detail);
      }
      if (name === "Equipos especiales") {
        const detail = node("span", "small muted",
          "NHL y MoneyPuck · PP%, PK%, disciplina y tasas 5v4/4v5.");
        detail.style.display = "block";
        line.firstElementChild.append(detail);
      }      if (name === "Matchup táctico") {
        const detail = node("span", "small muted", "Datos para cruces 5v5, goles frente a xG, rebotes y xG ajustado por secuencias; PP/PK con minutos propios.");
        detail.style.display = "block";
        line.firstElementChild.append(detail);
      }
      if (name === "Porteros") {
        const detail = node("span", "small muted",
          "goalies.json · Métricas y SV% por peligro: MoneyPuck. Apariciones y carga: NHL. " +
          `Diferencias entre fuentes: ${data?.source_discrepancy_count ?? "pendiente"}.`);
        detail.style.display = "block";
        line.firstElementChild.append(detail);
      }
      if (name === "Totales de goles" || name === "Riesgo del modelo") {
        const detail=node("span","small muted",name === "Totales de goles" ? totalsStatusDetail(data,schedule) : riskStatusDetail(data,schedule));
        detail.style.display="block";line.firstElementChild.append(detail);
      }
      if (name === "Marcador base") {const detail=node("span","small muted",coreScoreDetail(data,schedule));detail.style.display="block";line.firstElementChild.append(detail);}
      if (["Marcador ampliado", "Props modeladas", "Escenarios del modelo"].includes(name)) {
        const detail=node("span","small muted",suiteStatusDetail(data,schedule,Date.now(),name === "Props modeladas" ? "shots" : "score"));detail.style.display="block";line.firstElementChild.append(detail);
      }
      if (name === "Proyección de goles") {
        const detail = node("span", "small muted", goalsStatusDetail(data, schedule));
        detail.style.display = "block"; line.firstElementChild.append(detail);
      }
      if (name === "Modelo predictivo") {
        const detail = node("span", "small muted", modelStatusDetail(data));
        detail.style.display = "block"; line.firstElementChild.append(detail);
      }
      if (name === "Rendimiento individual") {
        const detail = node("span", "small muted", "NHL / MoneyPuck · G/A/P, SOG, intentos, ixG, TOI, roles PP/PK, on/off, unidades históricas, forma y frecuencias descriptivas. Temporada / 10 / 5 apariciones; líneas por partidos del equipo. xA y con/sin compañeros sin cobertura validada.");
        detail.style.display = "block"; line.firstElementChild.append(detail);
      }
      if (name === "Alineaciones y bajas") {
        const detail = node("span", "small muted",
          "ESPN, NHL y Daily Faceoff · líneas, parejas, PP/PK y bajas; consulta cada 15 min. " +
          "Proyecciones, confirmaciones y discrepancias conservan su estado; captura previa al inicio.");
        detail.style.display = "block";
        line.firstElementChild.append(detail);
      }
      if (name === "Titulares de porteros") {
        const detail = node("span", "small muted",
          "goalie_starters.json · ESPN, Daily Faceoff y NHL · contraste cada 15 min; " +
          "Consenso, confirmación explícita y avisos de discrepancia; captura anterior al inicio.");
        detail.style.display = "block";
        line.firstElementChild.append(detail);
      }
      groups[kind].push(line);
    }

    for(const [kind,items] of Object.entries(groups)){
      if(!items.length)continue;
      const details=node("details");
      details.dataset.kind=kind;
      details.open=open.has(kind)?open.get(kind):kind==="review";
      details.append(node("summary","",`${healthLabels[kind]} (${items.length})`));
      if(healthGroupNotes[kind])details.append(node("p","small muted",healthGroupNotes[kind]));
      const list=node("div");
      list.append(...items);
      details.append(list);
      lines.append(details);
    }

    notice.hidden = problems.length === 0;
    notice.replaceChildren();
    if(problems.length){
      const shown=problems.slice(0,2).join(", ");
      notice.append(document.createTextNode(`Revisar actualización de datos: ${shown}${problems.length>2?` y ${problems.length-2} más`:""}. `));
      const link=node("a","","Ver detalles");
      link.href="#nhl-data-vigencia";
      notice.append(link);
    }
  }

  render();
  let timer = setInterval(render, 60000);

  window.addEventListener("pagehide", () => {
    clearInterval(timer);
    timer = null;
  });
  window.addEventListener("pageshow", () => {
    render();
    if (timer === null) timer = setInterval(render, 60000);
  });
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) render();
  });
}
