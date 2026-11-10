const zone = "America/Caracas";

function node(tag, className, text) {
  const item = document.createElement(tag);
  if (className) item.className = className;
  if (text !== undefined) item.textContent = text;
  return item;
}

async function readContext(schedule) {
  const response = await fetch("data/nhl/context.json", {
    cache: "no-store"
  });
  if (!response.ok) throw new Error("Contexto pendiente de actualizar.");

  const data = await response.json();
  if (
    !data.games ||
    data.date !== schedule.date ||
    data.schedule_updated_at !== schedule.updated_at
  ) {
    throw new Error("Calendario y contexto pendientes de sincronizar.");
  }

  if (!Number.isFinite(new Date(data.updated_at).getTime())) {
    throw new Error("El contexto no contiene una fecha válida.");
  }
  return data;
}

function row(title, away, home) {
  const item = node("div", "comparison");
  item.append(
    node("span", "", title),
    node("span", "", String(away)),
    node("span", "", String(home))
  );
  return item;
}

function previousLabel(team) {
  const previous = team.previous_game;
  if (!previous) return "Sin previo registrado";
  const [, month, day] = previous.date.split("-");
  const condition = previous.venue === "local" ? "vs." : "en";
  return `${day}/${month} · ${condition} ${previous.opponent}`;
}

function teamName(team) {
  return typeof team.commonName === "string"
    ? team.commonName
    : team.commonName?.default || team.abbrev;
}

function crest(team) {
  const box = node("div");
  try {
    const url = new URL(team.logo);
    if (url.protocol === "https:" && url.hostname === "assets.nhle.com") {
      const image = node("img");
      image.src = url.href;
      image.alt = "";
      image.width = 48;
      image.height = 48;
      image.addEventListener("error", () => image.remove(), { once: true });
      box.append(image);
    }
  } catch {
    // El nombre sigue visible.
  }
  box.append(node("p", "small muted", teamName(team)));
  return box;
}

export async function enhanceContext(schedule, game, rest, alerts) {
  try {
    const data = await readContext(schedule);
    const pair = data.games[String(game.id)];
    if (!pair?.away || !pair?.home) {
      throw new Error("Todavía no hay contexto para este encuentro.");
    }

    const teams = [pair.away, pair.home];
    const header = node("div", "comparison");
    header.append(
      node("span", "small muted", "Al inicio del encuentro"),
      crest(game.awayTeam),
      crest(game.homeTeam)
    );

    const values = getter => teams.map(getter);
    const restValues = values(team =>
      Number.isInteger(team.rest_days) ? `${team.rest_days} días` : "Sin previo"
    );
    const b2bValues = values(team =>
      team.back_to_back === null ? "Sin previo"
        : team.back_to_back ? "Sí" : "No"
    );
    const resultValues = values(team =>
      team.previous_game
        ? team.previous_game.result || "Por finalizar"
        : "Sin previo"
    );

    rest.replaceChildren(
      node("h2", "", "Descanso y carga"),
      header,
      row("Días completos de descanso", ...restValues),
      row("Back-to-back", ...b2bValues),
      row("Partido anterior", ...values(previousLabel)),
      row("Resultado anterior", ...resultValues),
      row("Partidos en 7 días",
        ...values(team => team.games_in_days["7"])),
      row("Partidos en 14 días",
        ...values(team => team.games_in_days["14"])),
      row("3 partidos en 4 días",
        ...values(team => team.three_in_four ? "Sí" : "No")),
      row("4 partidos en 6 días",
        ...values(team => team.four_in_six ? "Sí" : "No")),
      node("p", "context",
        "La carga incluye este encuentro. El descanso se calcula entre fechas del calendario NHL; no representa horas exactas de recuperación.")
    );

    alerts.replaceChildren(node("h2", "", "Alertas de contexto"));
    let count = 0;

    for (const team of teams) {
      const factors = [];
      if (team.back_to_back) factors.push("juega en back-to-back");
      if (team.three_in_four) factors.push("acumula 3 partidos en 4 días");
      if (team.four_in_six) factors.push("acumula 4 partidos en 6 días");

      if (factors.length) {
        count += 1;
        alerts.append(node("p", "context",
          `${team.abbrev}: ${factors.join("; ")}.`));
      }
    }

    if (!count) {
      alerts.append(node("p", "muted",
        "Sin alertas de back-to-back, 3 en 4 o 4 en 6 en este calendario."));
    }

    alerts.append(node("p", "small muted",
      "Estos factores están relacionados: no deben contarse como ventajas independientes. Viajes y clasificación siguen pendientes."));

    rest.append(node("p", "small muted",
      "Contexto actualizado: " + new Intl.DateTimeFormat("es-VE", {
        timeZone: zone,
        dateStyle: "short",
        timeStyle: "short"
      }).format(new Date(data.updated_at)) + " · Caracas"));
  } catch (error) {
    alerts.replaceChildren(
      node("h2", "", "Alertas de contexto"),
      node("p", "context", error.message)
    );
  }
}

export async function updateContextStatus(schedule) {
  const panel = document.querySelector("aside .side:nth-child(2)");
  if (!panel) return;

  const entry = node("div", "entry");
  const status = node("p", "muted", "Comprobando datos…");
  entry.append(node("h3", "", "Descanso y carga NHL"), status);
  panel.append(entry);

  try {
    const data = await readContext(schedule);
    const complete = schedule.games.every(game => {
      const pair = data.games[String(game.id)];
      return pair?.away && pair?.home;
    });
    if (!complete) throw new Error("Faltan partidos por procesar.");

    status.textContent =
      "Contexto disponible y sincronizado con el calendario.";
  } catch (error) {
    status.textContent = error.message;
  }
}
