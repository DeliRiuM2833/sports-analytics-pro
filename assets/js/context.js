const zone = "America/Caracas";

function node(tag, className, text) {
  const item = document.createElement(tag);
  if (className) item.className = className;
  if (text !== undefined) item.textContent = text;
  return item;
}

async function readContext(schedule) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 8000);
  try {
    const response = await fetch("data/nhl/context.json", {
      cache: "no-store",
      signal: controller.signal
    });
    if (!response.ok) throw new Error(`No se pudo leer el contexto (HTTP ${response.status}).`);
    const data = await response.json();
    if (!data?.games || data.date !== schedule.date) {
      throw new Error("El calendario y el contexto corresponden a jornadas distintas.");
    }
    if (typeof data.updated_at !== "string" ||
        !Number.isFinite(new Date(data.updated_at).getTime())) {
      throw new Error("El contexto no contiene una fecha válida.");
    }
    return data;
  } catch (error) {
    if (controller.signal.aborted) {
      throw new Error("La vista previa tardó demasiado en entregar el contexto.");
    }
    throw error;
  } finally {
    clearTimeout(timer);
  }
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


function renderForm(card, game, teams) {
  if (!teams.every(team => team.form)) return;

  const forms = teams.map(team => team.form);
  const names = [teamName(game.awayTeam), teamName(game.homeTeam)];

  const record = stats =>
    `${stats.wins}–${stats.losses}–${stats.ot_losses}`;

  const percentage = stats =>
    stats.points_pct === null ? "Sin muestra" : `${stats.points_pct}%`;

  const values = getter => forms.map(getter);
  const heading = () => row("Antes del encuentro", ...names);

  function fill(title, items) {
    const section = [...card.querySelectorAll("details.context-details")]
      .find(item => item.querySelector("summary")?.textContent === title);
    if (!section) return;
    const summary = section.querySelector("summary");
    section.replaceChildren(summary, ...items);
  }

  const overall = [
    heading(),
    row("Partidos jugados", ...values(form => form.overall.played)),
    row("Récord · V–D–OT", ...values(form => record(form.overall)))
  ];

  if (game.gameType === 2) {
    overall.push(
      row("Puntos", ...values(form => form.overall.points)),
      row("Porcentaje de puntos",
        ...values(form => percentage(form.overall)))
    );
  }

  overall.push(
    row("Posición y distancia a playoffs", "Cargando…", "Cargando…"),
    node("p", "context",
      "Balance calculado con partidos finalizados antes de este encuentro. La posición se completa con la clasificación oficial cuando está disponible.")
  );

  fill("Clasificacion y situacion competitiva", overall);

  const splits = [forms[0].away, forms[1].home];
  fill("Rendimiento local y visitante", [
    row("Condición", `${names[0]} · visita`, `${names[1]} · local`),
    row("Partidos jugados", ...splits.map(stats => stats.played)),
    row("Récord · V–D–OT", ...splits.map(record)),
    ...(game.gameType === 2
      ? [row("Porcentaje de puntos", ...splits.map(percentage))]
      : []),
    row("Goles a favor", ...splits.map(stats => stats.goals_for)),
    row("Goles en contra", ...splits.map(stats => stats.goals_against)),
    node("p", "context",
      "V: victorias · D: derrotas en tiempo reglamentario · OT: derrotas en prórroga o shootout.")
  ]);

  const recent = [
    heading(),
    row("Muestra · últimos 5", ...values(form => form.last5.played)),
    row("Récord · últimos 5", ...values(form => record(form.last5))),
    row("GF–GC · últimos 5",
      ...values(form =>
        `${form.last5.goals_for}–${form.last5.goals_against}`)),
    row("Muestra · últimos 10", ...values(form => form.last10.played)),
    row("Récord · últimos 10", ...values(form => record(form.last10))),
    row("GF–GC · últimos 10",
      ...values(form =>
        `${form.last10.goals_for}–${form.last10.goals_against}`))
  ];

  function resultLabel(match) {
    if (!match) return "—";
    const [, month, day] = match.date.split("-");
    const condition = match.home ? "vs." : "en";
    const result = match.result === "W" ? "V" : "D";
    const extra = ["OT", "SO"].includes(match.finish)
      ? ` (${match.finish})` : "";
    return `${day}/${month} · ${condition} ${match.opponent} · ${result} ${match.goals_for}–${match.goals_against}${extra}`;
  }

  const count = Math.max(...forms.map(form => form.recent_games.length));
  for (let index = 0; index < count; index++) {
    recent.push(row(
      `Reciente ${index + 1}`,
      ...forms.map(form => resultLabel(form.recent_games[index]))
    ));
  }

  recent.push(node("p", "context",
    "Resultados ordenados del más reciente al más antiguo para cada equipo. GF–GC son goles a favor y en contra; las muestras pueden ser menores de 5 o 10 partidos."));

  fill("Ultimos resultados y rivales", recent);
}



function timezoneLabel(calendar) {
  if (!calendar.previous_venue) return "Sin sede previa";
  const hours = calendar.timezone_change?.hours;
  if (!Number.isFinite(hours)) return "No disponible";
  if (hours === 0) return "0 h · sin cambio";
  return `${hours > 0 ? "+" : ""}${hours} h · ${hours > 0 ? "adelanta" : "atrasa"} el reloj`;
}

function renderCalendar(card, game, teams) {
  if (!teams.every(team => team.calendar)) return;

  const calendars = teams.map(team => team.calendar);
  const section = [...card.querySelectorAll("details.context-details")]
    .find(item =>
      item.querySelector("summary")?.textContent === "Viajes y calendario proximo"
    );
  if (!section) return;

  const summary = section.querySelector("summary");
  const values = getter => calendars.map(getter);

  function nextLabel(calendar) {
    const next = calendar.next_game;
    if (!next) return "Sin próximo en el calendario disponible";
    const [, month, day] = next.date.split("-");
    return `${day}/${month} · ${next.home ? "vs." : "en"} ${next.opponent}`;
  }

  function nextTime(calendar) {
    if (!calendar.next_game) return "—";
    return new Intl.DateTimeFormat("es-VE", {
      timeZone: zone,
      hour: "2-digit",
      minute: "2-digit"
    }).format(new Date(calendar.next_game.start_time_utc));
  }

  section.replaceChildren(
    summary,
    row("Contexto del encuentro",
      teamName(game.awayTeam), teamName(game.homeTeam)),
    row("Sede anterior",
      ...values(calendar => calendar.previous_venue || "Sin sede previa registrada")),
    row("Sede de este partido",
      ...values(calendar => calendar.current_venue)),
    row("Cambio de huso entre sedes", ...values(timezoneLabel)),
    row("Secuencia en calendario",
      ...values(calendar =>
        `${calendar.sequence_position}.º de ${calendar.sequence_length} ${calendar.sequence_home ? "en casa" : "fuera"}`)),
    row("Próximo partido", ...values(nextLabel)),
    row("Próximo horario · Caracas", ...values(nextTime)),
    row("Próxima sede",
      ...values(calendar => calendar.next_game?.venue || "—")),
    node("p", "context",
      "Las sedes siguen el orden del calendario y no describen el itinerario real del equipo. La secuencia incluye los próximos encuentros programados. Los husos de ambas sedes se comparan a la hora de inicio de este partido, considerando el horario estacional.")
  );
}

export async function enhanceContext(schedule, game, rest, alerts) {
  try {
    const data = await readContext(schedule);
    const pair = data.games[String(game.id)];
    if (!pair?.away || !pair?.home ||
        pair.away.team_id !== game.awayTeam.id ||
        pair.home.team_id !== game.homeTeam.id) {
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
      Number.isInteger(team.rest_days) ? `${team.rest_days} ${team.rest_days === 1 ? "día" : "días"}` : "Sin previo"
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
      "Estos factores están relacionados: no deben contarse como ventajas independientes. " +
      (teams.every(team => team.calendar)
        ? "La clasificación se muestra con su propia fecha de corte."
        : "Sin datos de viaje para este partido; la clasificación se muestra con su propia fecha de corte.")));

    rest.append(node("p", "small muted",
      "Contexto actualizado: " + new Intl.DateTimeFormat("es-VE", {
        timeZone: zone,
        dateStyle: "short",
        timeStyle: "short"
      }).format(new Date(data.updated_at)) + " · Caracas"));
    // No dejes que una sección opcional oculte el descanso ya verificado.
    for (const render of [renderForm, renderCalendar]) {
      try {
        render(rest.parentElement, game, teams);
      } catch (error) {
        console.warn("Sección de contexto no disponible:", error);
      }
    }
  } catch (error) {
    const message = error instanceof SyntaxError
      ? "La vista previa no devolvió un archivo de contexto válido."
      : error.message;
    rest.replaceChildren(
      node("h2", "", "Descanso y carga"),
      node("p", "context", message)
    );
    alerts.replaceChildren(
      node("h2", "", "Alertas de contexto"),
      node("p", "muted", "No disponibles sin el contexto del partido.")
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

    const formEntry = node("div", "entry");
    const hasForm = schedule.games.every(game => {
      const pair = data.games[String(game.id)];
      return pair?.away?.form && pair?.home?.form;
    });
    formEntry.append(
      node("h3", "", "Forma y resultados NHL"),
      node("p", "muted", hasForm
        ? "Récords y últimos resultados disponibles."
        : "Pendientes de generar en Actions.")
    );
    panel.append(formEntry);

    const calendarEntry = node("div", "entry");
    const hasCalendar = schedule.games.every(game => {
      const pair = data.games[String(game.id)];
      return pair?.away?.calendar && pair?.home?.calendar;
    });
    calendarEntry.append(
      node("h3", "", "Sedes y calendario próximo"),
      node("p", "muted", hasCalendar
        ? "Datos disponibles y sincronizados."
        : "Pendientes de generar en Actions.")
    );
    panel.append(calendarEntry);

    const timezoneEntry = node("div", "entry");
    const calendars = schedule.games.flatMap(game => {
      const pair = data.games[String(game.id)];
      return [pair?.away?.calendar, pair?.home?.calendar];
    });
    const processed = calendars.every(calendar =>
      calendar && Object.hasOwn(calendar, "timezone_change")
    );
    const available = calendars.filter(calendar =>
      Number.isFinite(calendar?.timezone_change?.hours)
    ).length;

    timezoneEntry.append(
      node("h3", "", "Husos horarios entre sedes"),
      node("p", "muted", !calendars.length
        ? "Sin partidos en esta jornada."
        : processed
          ? `${available}/${calendars.length} comparaciones disponibles.`
          : "Pendientes de generar en Actions.")
    );
    panel.append(timezoneEntry);
  } catch (error) {
    status.textContent = error.message;
  }
}
