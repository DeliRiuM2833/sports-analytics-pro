function node(tag, className, text) {
  const item = document.createElement(tag);
  if (className) item.className = className;
  if (text !== undefined) item.textContent = text;
  return item;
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

function abbreviation(team) {
  return typeof team.teamAbbrev === "string"
    ? team.teamAbbrev : team.teamAbbrev?.default;
}

async function readStandings(schedule) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 10000);
  try {
    const response = await fetch("data/nhl/standings.json", {
      cache: "no-store",
      signal: controller.signal
    });
    if (!response.ok) throw new Error("Archivo pendiente de descargar.");

    const data = await response.json();
    if (
      !Array.isArray(data.standings) || !data.standings.length ||
      !data.as_of_date ||
      data.date !== schedule.date ||
      !Number.isFinite(new Date(data.updated_at).getTime())
    ) {
      throw new Error("Clasificación pendiente de sincronizar.");
    }

    for (const team of data.standings) {
      if (
        !abbreviation(team) ||
        !Number.isInteger(team.divisionSequence) ||
        team.divisionSequence < 1 ||
        !Number.isInteger(team.conferenceSequence) ||
        team.conferenceSequence < 1 ||
        !Number.isFinite(team.points)
      ) {
        throw new Error("La clasificación contiene datos incompletos.");
      }
    }
    return data;
  } catch (error) {
    if (controller.signal.aborted) throw new Error("La clasificación no respondió a tiempo.");
    throw error;
  } finally {
    clearTimeout(timer);
  }
}

function position(team, all) {
  const conference = all.filter(
    item => item.conferenceName === team.conferenceName
  );
  const wildCards = conference
    .filter(item => item.divisionSequence > 3)
    .sort((a, b) => a.conferenceSequence - b.conferenceSequence);

  const third = conference.find(item =>
    item.divisionName === team.divisionName &&
    item.divisionSequence === 3
  );

  if (!third || !wildCards[1]) {
    throw new Error("Faltan equipos para calcular el corte.");
  }

  const wildIndex = wildCards.findIndex(
    item => abbreviation(item) === abbreviation(team)
  );
  const divisionPlace = team.divisionSequence <= 3;
  const wildPlace = wildIndex >= 0 && wildIndex < 2;
  const inside = divisionPlace || wildPlace;

  const gap = inside ? null : Math.max(
    0, Math.min(third.points, wildCards[1].points) - team.points
  );

  return {
    division: `${team.divisionSequence}.º · ${team.divisionName}`,
    conference: `${team.conferenceSequence}.º · ${team.conferenceName}`,
    situation: divisionPlace ? "Dentro · plaza divisional"
      : wildPlace ? `Dentro · WC${wildIndex + 1}`
      : "Fuera del corte",
    distance: inside ? "Dentro del corte"
      : gap === 0 ? "Igualado en puntos; fuera por desempate"
      : `${gap} ${gap === 1 ? "punto" : "puntos"} por debajo`,
  };
}

export async function enhanceStandings(schedule, game, card, alerts) {
  const section = [...card.querySelectorAll("details.context-details")]
    .find(item =>
      item.querySelector("summary")?.textContent ===
        "Clasificacion y situacion competitiva"
    );
  if (!section) return;

  try {
    const data = await readStandings(schedule);
    const teams = [game.awayTeam, game.homeTeam].map(team => {
      const found = data.standings.find(
        item => abbreviation(item) === team.abbrev
      );
      if (!found) throw new Error(`Falta ${team.abbrev} en la clasificación.`);
      return position(found, data.standings);
    });

    for (const item of section.querySelectorAll(".comparison")) {
      if (item.firstElementChild?.textContent === "Posición y distancia a playoffs") {
        item.remove();
      }
    }

    const rows = [
      row("Posición en división", ...teams.map(team => team.division)),
      row("Posición en conferencia", ...teams.map(team => team.conference)),
      row("Situación al corte", ...teams.map(team => team.situation)),
      row("Distancia si está fuera", ...teams.map(team => team.distance))
    ];

    const note = section.querySelector("p.context");
    const cutoff = data.as_of_date.split("-").reverse().join("/");
    const explanation =
      `Clasificación oficial al ${cutoff}. La distancia indica puntos respecto a la vía más cercana: tercer puesto divisional o segundo wild card. Igualar puntos no garantiza entrar; influyen los desempates y los partidos jugados.`;

    if (note) {
      note.before(...rows);
      note.textContent = explanation;
    } else {
      section.append(...rows, node("p", "context", explanation));
    }

    const alertNote = alerts?.querySelector("p.small.muted");
    if (alertNote) {
      alertNote.textContent =
        "Los factores de carga están relacionados y no deben contarse como ventajas independientes. La clasificación utiliza su propia fecha de corte.";
    }
  } catch (error) {
    section.append(node("p", "context",
      `Clasificación no disponible: ${error.message}`));
  }
}

export async function updateStandingsStatus(schedule) {
  const panel = document.querySelector("aside .side:nth-child(2)");
  if (!panel) return;

  const entry = node("div", "entry");
  const status = node("p", "muted", "Comprobando clasificación…");
  entry.append(node("h3", "", "Clasificación NHL"), status);
  panel.append(entry);

  try {
    const data = await readStandings(schedule);
    for (const game of schedule.games) {
      for (const team of [game.awayTeam, game.homeTeam]) {
        const found = data.standings.find(
          item => abbreviation(item) === team.abbrev
        );
        if (!found) throw new Error(`Falta ${team.abbrev}.`);
        position(found, data.standings);
      }
    }
    status.textContent = "Disponible · Corte: "
      + data.as_of_date.split("-").reverse().join("/");
  } catch (error) {
    status.textContent = error.message;
  }
}
