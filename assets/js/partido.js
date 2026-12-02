import { enhanceLineups } from "./lineups.js?v=players-ui-v1";
import { enhanceMatchup } from "./matchup.js?v=matchup-ui-v2";
"use strict";
import { enhanceGoalies } from "./goalies.js?v=goalies-danger-v1";
import { enhanceContext } from "./context.js";
import { enhanceStandings } from "./standings.js";
import { enhanceAdvanced } from "./advanced.js?v=special-teams-1794360748";
import { initializeDataHealth } from "./health.js?v=players-ui-v1";

const container = document.getElementById("match-content");
const footer = document.getElementById("match-updated");
const zone = "America/Caracas";

function node(tag, className, text) {
  const item = document.createElement(tag);
  if (className) item.className = className;
  if (text !== undefined) item.textContent = text;
  return item;
}

function label(value) {
  return typeof value === "string" ? value : value?.default || "";
}

function formatDate(value) {
  return new Intl.DateTimeFormat("es-VE", {
    timeZone: zone,
    dateStyle: "short",
    timeStyle: "short"
  }).format(new Date(value));
}

function teamBox(team, condition) {
  const box = node("div", "team");
  try {
    const url = new URL(team.logo);
    if (url.protocol === "https:" && url.hostname === "assets.nhle.com") {
      const image = node("img");
      image.src = url.href;
      image.alt = "";
      image.width = 60;
      image.height = 60;
      image.addEventListener("error", () => image.remove(), { once: true });
      box.append(image);
    }
  } catch {
    // El nombre permite identificar al equipo sin logo.
  }
  box.append(
    node("p", "team-name", label(team.commonName) || team.abbrev),
    node("p", "small muted",
      [label(team.placeName), condition].filter(Boolean).join(" · "))
  );
  return box;
}

function row(title, away, home) {
  const item = node("div", "comparison");
  item.append(
    node("span", "", title),
    node("span", "", away),
    node("span", "", home)
  );
  return item;
}

function pendingSection(title, explanation) {
  const details = node("details", "context-details");
  details.append(
    node("summary", "", title),
    node("p", "muted", explanation)
  );
  return details;
}

async function loadMatch() {
  try {
    const id = new URLSearchParams(location.search).get("id");
    if (!id || !/^\d+$/.test(id)) {
      throw new Error("El enlace no contiene un identificador de partido valido.");
    }

    const response = await fetch("data/nhl/schedule.json", {
      cache: "no-store"
    });
    if (!response.ok) throw new Error("No se pudo leer el calendario.");

    const data = await response.json();
    if (!Array.isArray(data.games)) {
      throw new Error("El calendario no tiene un formato valido.");
    }

    const game = data.games.find(item => String(item.id) === id);
    if (!game) {
      throw new Error(
        "Este encuentro no esta en la jornada guardada. Vuelve al inicio y selecciona un partido disponible."
      );
    }

    const away = game.awayTeam;
    const home = game.homeTeam;
    initializeDataHealth(data);
    document.title =
      `${away.abbrev} vs ${home.abbrev} | Sports Analytics Pro`;

    const finished = ["FINAL", "OFF"].includes(game.gameState);
    const live = ["LIVE", "CRIT"].includes(game.gameState);
    const postponed = game.gameScheduleState === "PPD";
    const status = postponed ? "Pospuesto"
      : finished ? "Finalizado" : live ? "En juego" : "Programado";

    const card = node("article", "game");
    card.append(node("span", "badge", status));

    const match = node("div", "match");
    const center = node("div");
    const hasScore = Number.isFinite(away.score)
      && Number.isFinite(home.score);

    center.append(
      node("p", "score",
        !postponed && (finished || live) && hasScore
          ? `${away.score}–${home.score}` : "vs"),
      node("p", "small muted",
        finished ? "Final" : live ? "En juego" : "")
    );

    match.append(
      teamBox(away, "Visitante"),
      center,
      teamBox(home, "Local")
    );
    card.append(match);

    const competition = {
      1: "Pretemporada",
      2: "Temporada regular",
      3: "Playoffs"
    };

    card.append(
      node("p", "muted",
        `${label(game.venue) || "Sede por confirmar"} · ${competition[game.gameType] || "NHL"}`),
      node("p", "small muted",
        `Inicio programado: ${formatDate(game.startTimeUTC)} · Caracas`)
    );

    const rest = node("section", "context-panel");
    rest.append(
      node("h2", "", "Descanso y carga"),
      row("Al inicio del encuentro", label(away.commonName) || away.abbrev,
        label(home.commonName) || home.abbrev),
      row("Dias completos de descanso", "Pendiente", "Pendiente"),
      row("Back-to-back", "Pendiente", "Pendiente"),
      row("Partido anterior", "Pendiente", "Pendiente"),
      row("Resultado anterior", "Pendiente", "Pendiente"),
      node("p", "context",
        "Falta conectar el historial de ambos equipos para calcular descanso y carga.")
    );
    card.append(rest);

    const alerts = node("section", "context-panel");
    alerts.append(
      node("h2", "", "Alertas de contexto"),
      node("p", "muted",
        "Pendientes de calcular con el calendario completo.")
    );
    card.append(
      alerts,
      pendingSection("Clasificacion y situacion competitiva",
        "Pendiente de conectar la clasificacion NHL."),
      pendingSection("Rendimiento local y visitante",
        "Pendiente de calcular los registros por condicion."),
      pendingSection("Viajes y calendario proximo",
        "Pendiente de conectar las sedes anteriores y los proximos encuentros."),
      pendingSection("Ultimos resultados y rivales",
        "Pendiente de conectar los ultimos partidos de ambos equipos.")
    );

    container.replaceChildren(card);
    await enhanceContext(data, game, rest, alerts);
    await enhanceStandings(data, game, card, alerts);
    await enhanceAdvanced(data, game, container);
    await enhanceGoalies(data, game, container);
    await enhanceMatchup(data, game, container);
    await enhanceLineups(data, game, container);
    try {
      const { enhanceModel } = await import("./projections.js?v=model-ui-v2");
      await enhanceModel(data, game, container);
    } catch (error) {
      console.warn("Modelo predictivo pendiente de lectura:", error);
      container.append(pendingSection("Modelo predictivo", "El seguimiento está temporalmente pendiente de lectura."));
    }
    footer.textContent =
      `Ultima actualizacion de datos: ${formatDate(data.updated_at)} (Caracas) · Fuente: NHL`;
  } catch (error) {
    const card = node("article", "game");
    card.append(
      node("h2", "", "No se pudo abrir el partido"),
      node("p", "context", error.message)
    );
    container.replaceChildren(card);
    console.error("Ficha NHL:", error);
  }
}

loadMatch();
