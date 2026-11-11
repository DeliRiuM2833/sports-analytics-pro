const WINDOWS = {
  season: "Temporada", last10: "Últimos 10", last5: "Últimos 5",
};
const REPORTS = [
  "powerplay", "penaltykill", "penalties", "5on4", "4on5",
];
const TOTALS = [
  "pp_goals", "pp_opportunities", "pk_goals_against",
  "times_shorthanded", "penalties_taken", "penalties_drawn",
  "5on4_seconds", "5on4_xg", "5on4_high_danger",
  "4on5_seconds", "4on5_xg", "4on5_high_danger",
];
const RULES = [
  ["pp_pct", "pp_goals", "pp_opportunities", 100],
  ["pk_pct", "pk_goals_against", "times_shorthanded", 100, true],
  ["pp_opportunities_per_game", "pp_opportunities", null, 1],
  ["penalties_taken_per_game", "penalties_taken", null, 1],
  ["penalties_drawn_per_game", "penalties_drawn", null, 1],
  ["xgf_5on4_per60", "5on4_xg", "5on4_seconds", 3600],
  ["xga_4on5_per60", "4on5_xg", "4on5_seconds", 3600],
  ["hd_for_5on4_per60", "5on4_high_danger", "5on4_seconds", 3600],
  ["hd_against_4on5_per60", "4on5_high_danger", "4on5_seconds", 3600],
];

export function inspectSpecialTeams(data, schedule, checkGlobal = true) {
  if (
    data?.schema_version !== 1 || data.scope !== "special_teams" ||
    data.time_unit !== "seconds" || data.date !== schedule.date
  ) return "Formato o jornada de equipos especiales incorrectos";

  if (!Array.isArray(data.sources) || !["NHL", "MoneyPuck"].every(
    name => data.sources.some(source => source?.name === name)
  )) return "Faltan las fuentes de equipos especiales";

  for (const game of schedule.games) {
    const gid = String(game.id);
    const pair = data.games?.[gid];
    const cutoff = Date.parse(pair?.cutoff_start_time_utc);

    if (
      pair?.game_id !== gid || pair.cutoff_exclusive !== true ||
      !Number.isFinite(cutoff) || cutoff !== Date.parse(game.startTimeUTC)
    ) return "El corte de equipos especiales no coincide con el partido";

    for (const side of ["away", "home"]) {
      const team = pair[side];
      const reference = team?.periods?.season?.expected_game_ids;
      if (
        team?.team_id !== game[`${side}Team`].id ||
        team.abbrev !== game[`${side}Team`].abbrev ||
        !Array.isArray(reference)
      ) return "Faltan datos de equipos especiales de algún equipo";

      for (const window of Object.keys(WINDOWS)) {
        const p = team.periods?.[window];
        if (p?.coverage_verified !== true)
          return "Hay ventanas PP/PK incompletas";

        const ids = p.expected_game_ids;
        const expected = window === "season"
          ? reference
          : reference.slice(window === "last5" ? -5 : -10);

        if (
          !Array.isArray(ids) || !Array.isArray(p.game_ids) ||
          ids.length !== expected.length ||
          ids.some((id, i) => id !== expected[i]) ||
          ids.some(id =>
            typeof id !== "string" || !/^\d{10}$/.test(id) ||
            id === gid || id.slice(0, 6) !== gid.slice(0, 6)
          ) ||
          new Set(ids).size !== ids.length ||
          p.expected_games !== ids.length ||
          p.sample_games !== ids.length ||
          p.game_ids.length !== ids.length ||
          p.game_ids.some((id, i) => id !== ids[i]) ||
          !REPORTS.every(source =>
            Array.isArray(p.missing_game_ids?.[source]) &&
            p.missing_game_ids[source].length === 0
          )
        ) return "La muestra PP/PK no coincide con el historial prepartido";

        const t = p.totals;
        if (!t || TOTALS.some(key =>
          !Number.isFinite(t[key]) || t[key] < 0
        )) return "Recuentos o tiempos PP/PK inválidos";

        const counts = TOTALS.filter(key =>
          !key.endsWith("_seconds") && !key.endsWith("_xg")
        );
        if (counts.some(key => !Number.isInteger(t[key])))
          return "Recuentos PP/PK no enteros";

        for (const state of ["5on4", "4on5"]) {
          if (
            t[`${state}_seconds`] === 0 &&
            (t[`${state}_xg`] > 0 || t[`${state}_high_danger`] > 0)
          ) return "Hay eventos de equipos especiales sin tiempo de juego";
        }

        for (const [key, numerator, denominator, scale, invert] of RULES) {
          const divisor = denominator ? t[denominator] : ids.length;
          const value = p.metrics?.[key];
          if (divisor === 0) {
            if (value !== null)
              return "Una tasa sin denominador debe figurar como no disponible";
          } else {
            const expectedValue = invert
              ? 100 - t[numerator] / divisor * scale
              : t[numerator] / divisor * scale;
            if (
              !Number.isFinite(value) ||
              Math.abs(value - expectedValue) > 0.00001
            ) return "Las tasas PP/PK no coinciden con sus recuentos y tiempos";
          }
        }
      }
    }
  }
  if (checkGlobal && data.coverage_verified !== true)
    return "Cobertura global PP/PK incompleta";
  return "";
}

export function createSpecialTeams(schedule, game, helpers) {
  const { node, name, format, dateLabel, metricRow } = helpers;
  const element = node("details", "adv-quality adv-detail adv-special");
  element.append(node("summary", "", "Equipos especiales · PP y PK"));
  const body = node("div", "adv-quality-body");
  element.append(body);

  let selected = "last5", data = null, failure = "";

  function render(period) {
    selected = period;
    if (!data) {
      body.replaceChildren(node(
        "p", failure ? "adv-warning" : "adv-sub",
        failure || "Cargando equipos especiales…"
      ));
      return;
    }

    const pair = data.games[String(game.id)];
    const away = pair.away.periods[period];
    const home = pair.home.periods[period];
    const headings = node("div", "adv-detail-teams adv-sub");
    headings.append(
      node("span", "", name(game.awayTeam)),
      node("span", "", name(game.homeTeam))
    );
    body.replaceChildren(node("p", "adv-sub", WINDOWS[period]), headings);

    const groups = [
      ["PP, PK y disciplina · NHL", [
        ["pp_pct", "PP%", false, true],
        ["pk_pct", "PK%", false, true],
        ["pp_opportunities_per_game", "Oportunidades PP / partido", null, false],
        ["penalties_taken_per_game", "Sanciones cometidas / partido", true, false],
        ["penalties_drawn_per_game", "Sanciones provocadas / partido", false, false],
      ]],
      ["Producción en superioridad · 5v4 · MoneyPuck", [
        ["xgf_5on4_per60", "xGF/60 · 5v4", false, false],
        ["hd_for_5on4_per60", "Peligro alto /60 · 5v4", false, false],
      ]],
      ["Defensa en inferioridad · 4v5 · MoneyPuck", [
        ["xga_4on5_per60", "xGA/60 · 4v5", true, false],
        ["hd_against_4on5_per60", "Peligro alto permitido /60 · 4v5", true, false],
      ]],
    ];

    for (const [title, rows] of groups) {
      body.append(node("h4", "adv-special-title", title));
      for (const row of rows)
        body.append(metricRow(...row, away, home));
    }

    body.append(node(
      "p", "adv-sub",
      "PP% y PK% incluyen todas las superioridades e inferioridades. Las tasas MoneyPuck usan únicamente los minutos 5v4 o 4v5 indicados. Peligro alto: intentos no bloqueados con xG ≥20%."
    ));

    for (const [team, sample] of [
      [game.awayTeam, away], [game.homeTeam, home]
    ]) {
      const t = sample.totals;
      body.append(node(
        "p", "adv-sub",
        `${name(team)}: ${sample.sample_games} PJ · ${format(t.pp_opportunities, 0)} oportunidades PP · ${format(t.times_shorthanded, 0)} inferioridades · ${format(t["5on4_seconds"] / 60, 1)} min 5v4 · ${format(t["4on5_seconds"] / 60, 1)} min 4v5.`
      ));
      for (const warning of sample.warnings || [])
        body.append(node("p", "adv-warning", `${name(team)}: ${warning}`));
    }

    body.append(node(
      "p", "adv-sub",
      "Las sanciones provocadas y las oportunidades de PP son recuentos distintos. — indica ausencia de muestra o denominador; no equivale a cero."
    ));

    const credit = node("p", "adv-sub");
    credit.append("Fuentes: ");
    const links = [
      ["NHL", "https://www.nhl.com/stats/teams"],
      ["MoneyPuck", "https://moneypuck.com/data.htm"],
    ];
    for (const [index, [title, url]] of links.entries()) {
      if (index) credit.append(" · ");
      const link = node("a", "", title);
      link.href = url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      credit.append(link);
    }

    body.append(
      credit,
      node("p", "adv-sub",
        `Corte: antes del ${dateLabel(pair.cutoff_start_time_utc)} · Caracas. Actualizado: ${dateLabel(data.updated_at)} · Caracas.`
      )
    );

    const time = Date.parse(data.updated_at);
    if (
      !Number.isFinite(time) || time > Date.now() + 300000 ||
      Date.now() - time > 26 * 3600000
    ) body.append(node(
      "p", "adv-warning",
      "Revisar vigencia de los datos de equipos especiales."
    ));
  }

  render(selected);
  const ready = (async () => {
    try {
      const response = await fetch(
        "data/nhl/special_teams.json", { cache: "no-store" }
      );
      if (!response.ok)
        throw new Error(`Archivo PP/PK no disponible (HTTP ${response.status}).`);

      const candidate = await response.json();
      const issue = inspectSpecialTeams(
        candidate, { ...schedule, games: [game] }, false
      );
      if (issue) throw new Error(issue);
      data = candidate;
    } catch (error) {
      failure = `Equipos especiales no disponibles: ${error.message}`;
      console.error("Equipos especiales NHL:", error);
    }
    render(selected);
  })();

  return { element, render, ready };
}
