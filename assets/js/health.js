const zone = "America/Caracas";
const limits = {
  Calendario: 3,
  Contexto: 26,
  Clasificación: 26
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
  if (!data) return "No se pudo cargar";
  const timestamp = new Date(data.updated_at).getTime();

  if (!Number.isFinite(timestamp)) return "Fecha no válida";
  if (timestamp > Date.now() + 5 * 60000) {
    return "Fecha futura: revisar reloj o datos";
  }
  if (data.date !== schedule.date) return "Corresponde a otra jornada";
  if (data.date !== today()) return "La jornada guardada es de otra fecha";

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
  entry.append(node("h3", "", "Vigencia de los datos"), lines);
  panel?.append(entry);

  const results = await Promise.allSettled([
    readFile("context"),
    readFile("standings")
  ]);

  const records = [
    ["Calendario", schedule],
    ["Contexto", results[0].status === "fulfilled"
      ? results[0].value : null],
    ["Clasificación", results[1].status === "fulfilled"
      ? results[1].value : null]
  ];

  function render() {
    lines.replaceChildren();
    const problems = [];

    for (const [name, data] of records) {
      const problem = inspect(name, data, schedule);
      const line = node("p", "health-line");
      line.dataset.state = problem ? "warning" : "ok";
      line.append(
        node("span", "", `${name}: ${problem || "Vigente"}`),
        node("span", "small muted", updatedLabel(data))
      );
      lines.append(line);
      if (problem) problems.push(`${name}: ${problem}`);
    }

    notice.hidden = problems.length === 0;
    notice.textContent = problems.length
      ? "Revisar datos. " + problems.join(". ") + "."
      : "";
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
