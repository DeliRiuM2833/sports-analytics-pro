import { initializeDecisionCenter } from "./decisions.js?v=7a61f4b20a98";
"use strict";
import { initializeFollowing } from "./following.js?v=7a61f4b20a98";
import { updateContextStatus } from "./context.js?v=7a61f4b20a98";
import { updateStandingsStatus } from "./standings.js?v=7a61f4b20a98";
import { initializeDataHealth } from "./health.js?v=7a61f4b20a98";

const zone = "America/Caracas";
const gamesList = document.getElementById("games-list");
const dateLabel = document.getElementById("jornada-fecha");
const updatedLabel = document.getElementById("data-updated");

const statusEntries = document.querySelectorAll(
  'aside .side:nth-child(2) .entry p'
);

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function localized(value) {
  return typeof value === "string" ? value : value?.default || "";
}

function localDate(date) {
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: zone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit"
  }).format(date);
}

function timeLabel(value) {
  return new Intl.DateTimeFormat("es-VE", {
    timeZone: zone,
    hour: "2-digit",
    minute: "2-digit"
  }).format(new Date(value));
}

function teamView(team, condition) {
  const box = element("div", "team");

  if (typeof team.logo === "string") {
    try {
      const url = new URL(team.logo);
      if (url.protocol === "https:" && url.hostname === "assets.nhle.com") {
        const logo = element("img");
        logo.src = url.href;
        logo.alt = "";
        logo.width = 60;
        logo.height = 60;
        logo.addEventListener("error", () => logo.remove(), { once: true });
        box.append(logo);
      }
    } catch {
      // El nombre del equipo sigue visible si el logo no es valido.
    }
  }

  box.append(
    element("p", "team-name", localized(team.commonName) || team.abbrev),
    element("p", "small muted",
      [localized(team.placeName), condition].filter(Boolean).join(" · "))
  );
  return box;
}

function gameCard(game) {
  const finished = ["FINAL", "OFF"].includes(game.gameState);
  const live = ["LIVE", "CRIT"].includes(game.gameState);
  const postponed = game.gameScheduleState === "PPD";
  const status = postponed ? "Pospuesto"
    : finished ? "Finalizado"
    : live ? "En juego" : "Programado";

  const card = element("article", "game");
  card.dataset.gameId = String(game.id);
  const header = element("div", "section-head");
  header.append(
    element("span", "badge", status),
    element("span", "small muted",
      `${timeLabel(game.startTimeUTC)} · Caracas`)
  );

  const match = element("div", "match");
  const center = element("div");
  const hasScore = Number.isFinite(game.awayTeam.score)
    && Number.isFinite(game.homeTeam.score);

  center.append(
    element("div", "score",
      !postponed && (finished || live) && hasScore
        ? `${game.awayTeam.score}–${game.homeTeam.score}` : "vs"),
    element("p", "small muted",
      finished ? "Final" : live ? "En juego" : "")
  );

  match.append(
    teamView(game.awayTeam, "Visitante"),
    center,
    teamView(game.homeTeam, "Local")
  );

  const facts = element("div", "facts");
  const competition = {
    1: "Pretemporada",
    2: "Temporada regular",
    3: "Playoffs"
  };

  for (const [label, value] of [
    ["Sede", localized(game.venue) || "Por confirmar"],
    ["Competición", competition[game.gameType] || "NHL"]
  ]) {
    const fact = element("div");
    fact.append(
      element("span", "small muted", label),
      element("span", "fact-value", value)
    );
    facts.append(fact);
  }

  const button = element("a", "primary", "Ver partido");
  button.href = `partido.html?id=${encodeURIComponent(game.id)}`;
  button.style.marginTop = "18px";

  card.append(header, match, facts, button);
  return card;
}

async function loadSchedule() {
  try {
    const response = await fetch("data/nhl/schedule.json", {
      cache: "no-store"
    });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);

    const data = await response.json();
    if (!Array.isArray(data.games) || !/^\d{4}-\d{2}-\d{2}$/.test(data.date)) {
      throw new Error("Calendario no valido");
    }

    const updated = new Date(data.updated_at);
    if (!Number.isFinite(updated.getTime())) {
      throw new Error("Fecha de actualizacion no valida");
    }

    const stale = data.date !== localDate(new Date());
    const day = new Date(`${data.date}T12:00:00-04:00`);
    dateLabel.textContent = new Intl.DateTimeFormat("es-VE", {
      timeZone: zone,
      dateStyle: "full"
    }).format(day) + " · Caracas";

    updateContextStatus(data);
    updateStandingsStatus(data);
    initializeDataHealth(data);
    const cards = data.games.map(gameCard);
    gamesList.replaceChildren(...cards);
    initializeFollowing(data);
    initializeDecisionCenter(data);

    if (!cards.length) {
      const empty = element("article", "game empty-state");
      empty.append(
        element("h3", "", "Sin partidos programados"),
        element("p", "muted", "La NHL no registra encuentros para esta fecha.")
      );
      gamesList.append(empty);
    }

    if (stale) {
      gamesList.prepend(element("p", "context",
        "La jornada guardada corresponde a otra fecha. Revisa la actualización en Actions."));
    }

    updatedLabel.textContent = "Última actualización de datos: "
      + new Intl.DateTimeFormat("es-VE", {
        timeZone: zone,
        dateStyle: "short",
        timeStyle: "short"
      }).format(updated) + " (Caracas) · Fuente: NHL";

    if (statusEntries[0]) {
      statusEntries[0].textContent = stale
        ? "Jornada de otra fecha."
        : `${data.games.length} partidos · Jornada de hoy.`;
    }
    if (statusEntries[1]) {
      statusEntries[1].textContent =
        "Calendario: cada 2 h. Estadísticas: diario a las 06:00 (Caracas).";
    }
  } catch (error) {
    initializeDecisionCenter();
    const empty = element("article", "game empty-state");
    empty.append(
      element("h3", "", "No se pudo cargar la jornada"),
      element("p", "muted",
        "Revisa la actualización en Actions y vuelve a cargar la página.")
    );
    gamesList.replaceChildren(empty);
    if (statusEntries[0]) statusEntries[0].textContent = "Error de carga.";
    console.error("Calendario NHL:", error);
  }
}

loadSchedule();
