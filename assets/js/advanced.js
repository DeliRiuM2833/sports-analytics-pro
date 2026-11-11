import { createSpecialTeams } from "./special-teams.js?v=special-teams-1794360748";
// special-teams-ui-v1
const PERIODS = {
  season: "Temporada",
  last10: "Últimos 10",
  last5: "Últimos 5",
};

// team-detail-sections-v1
const DETAIL_GROUPS = [
  {
    key: "offense",
    title: "Producción ofensiva y calidad de ocasiones",
    note: "Peligro alto: intentos sin bloqueo con xG ≥20% según MoneyPuck. xG por intento incluye los intentos bloqueados.",
    rows: [
      ["sog_for_per60", "Tiros a puerta /60", false, false],
      ["attempts_for_per60", "Intentos /60", false, false],
      ["xg_per_attempt_for", "xG por intento", false, false, 3],
      ["hd_for_per60", "Peligro alto /60", false, false],
      ["hd_xgf_per60", "xG de peligro alto /60", false, false],
      ["gf_per60", "Goles reales /60", false, false],
      ["xgf_per60", "Goles esperados /60", false, false],
    ],
  },
  {
    key: "defense",
    title: "Solidez defensiva y ocasiones concedidas",
    note: "Datos 5v5. Los goles encajados reflejan también el rendimiento del portero.",
    rows: [
      ["sog_against_per60", "Tiros permitidos /60", true, false],
      ["attempts_against_per60", "Intentos permitidos /60", true, false],
      ["xga_per60", "xGA/60", true, false],
      ["hd_against_per60", "Peligro alto permitido /60", true, false],
      ["xg_per_attempt_against", "xGA por intento rival", true, false, 3],
      ["ga_per60", "Goles encajados /60", true, false],
    ],
  },
  {
    key: "pace",
    title: "Ritmo y volumen de juego",
    note: "Totales = a favor + en contra, por 60 minutos de juego 5v5. Describen los partidos previos de cada equipo.",
    rows: [
      ["attempts_total_per60", "Intentos totales /60", null, false],
      ["sog_total_per60", "Tiros a puerta totales /60", null, false],
      ["xg_total_per60", "xG totales /60", null, false],
      ["hd_total_per60", "Peligro alto total /60", null, false],
    ],
  },
];

const STATS = [
  ["xgf_per60", "xGF/60", false, false],
  ["xga_per60", "xGA/60", true, false],
  ["xgd_per60", "xGD/60", false, false],
  ["xgf_pct", "xGF%", false, true],
  ["corsi_pct", "Corsi%", false, true],
  ["fenwick_pct", "Fenwick%", false, true],
];

function node(tag, cls, text) {
  const item = document.createElement(tag);
  if (cls) item.className = cls;
  if (text !== undefined) item.textContent = text;
  return item;
}

const label = value =>
  typeof value === "string" ? value : value?.default || "";

const name = team => label(team.commonName) || team.abbrev;

const format = (value, digits = 2) =>
  Number.isFinite(value)
    ? value.toLocaleString("es-VE", {
        minimumFractionDigits: digits,
        maximumFractionDigits: digits,
      })
    : "—";

function dateLabel(value) {
  const date = new Date(value);
  return Number.isFinite(date.getTime())
    ? new Intl.DateTimeFormat("es-VE", {
        timeZone: "America/Caracas",
        dateStyle: "short",
        timeStyle: "short",
      }).format(date)
    : "No disponible";
}

function teamBox(team, side) {
  const box = node("div", "adv-team");

  try {
    const url = new URL(team.logo);
    if (
      url.protocol === "https:" &&
      url.hostname === "assets.nhle.com"
    ) {
      const logo = node("img");
      logo.src = url.href;
      logo.alt = "";
      logo.width = 54;
      logo.height = 54;
      logo.addEventListener(
        "error", () => logo.remove(), { once: true }
      );
      box.append(logo);
    }
  } catch {}

  box.append(
    node("h3", "", name(team)),
    node("p", "adv-sub", side)
  );
  return box;
}

function metricRow(key, title, lower, percent, away, home, digits = percent ? 1 : 2) {
  const row = node("div", "adv-metric");
  const values = node("div", "adv-values");
  const a = away.metrics[key];
  const b = home.metrics[key];

  const valid =
    away.coverage_verified &&
    home.coverage_verified &&
    Number.isFinite(a) &&
    Number.isFinite(b);

  const left = node(
    "span", "",
    format(a, digits) +
      (percent && Number.isFinite(a) ? "%" : "")
  );
  const right = node(
    "span", "",
    format(b, digits) +
      (percent && Number.isFinite(b) ? "%" : "")
  );

  if (valid && a !== b && lower !== null) {
    const best = (lower ? a < b : a > b) ? left : right;
    best.classList.add("adv-best");
  }

  values.append(
    left,
    node("span", "adv-stat-name", title),
    right
  );
  row.append(values);

  if (valid) {
    const sum = Math.abs(a) + Math.abs(b);
    const width = sum ? Math.abs(a) / sum * 100 : 50;
    const track = node("div", "adv-track");
    track.setAttribute("aria-hidden", "true");

    const first = node("span", "adv-away");
    const second = node("span", "adv-home");
    first.style.width = `${width}%`;
    second.style.width = `${100 - width}%`;

    track.append(first, second);
    row.append(track);
  }

  return row;
}

export async function enhanceAdvanced(schedule, game, container) {
  const root = node("article", "advanced-block");
  root.id = "advanced-statistics";
  root.append(
    node("h2", "", "Estadísticas avanzadas de equipos")
  );

  const content = node(
    "div", "", "Cargando estadísticas 5v5…"
  );
  root.append(content);
  container.append(root);

  try {
    const response = await fetch(
      "data/nhl/advanced.json", { cache: "no-store" }
    );
    if (!response.ok) {
      throw new Error(
        "No se pudo leer el archivo de estadísticas."
      );
    }

    const data = await response.json();
    const pair = data.games?.[String(game.id)];

    if (
      data.schema_version !== 1 ||
      data.time_unit !== "seconds" ||
      data.source?.name !== "MoneyPuck" ||
      data.date !== schedule.date ||
      data.situation !== "5on5" ||
      !pair
    ) {
      throw new Error(
        "Faltan estadísticas de esta jornada o encuentro."
      );
    }

    if (
      pair.away.team_id !== game.awayTeam.id ||
      pair.home.team_id !== game.homeTeam.id
    ) {
      throw new Error(
        "Los equipos del archivo no coinciden con el partido."
      );
    }

    content.replaceChildren();

    const teams = node("div", "adv-teams");
    teams.append(
      teamBox(game.awayTeam, "Visitante"),
      node("span", "adv-sub", "5 contra 5"),
      teamBox(game.homeTeam, "Local")
    );

    const controls = node("div", "adv-controls");
    controls.setAttribute("role", "group");
    controls.setAttribute(
      "aria-label", "Periodo de las estadísticas"
    );

    const panel = node("section", "adv-panel");
    panel.append(
      node("h3", "", "Rendimiento avanzado · 5v5")
    );

    const sample = node("p", "adv-sub");
    const rows = node("div");
    rows.setAttribute("aria-live", "polite");

    panel.append(
      sample,
      rows,
      node(
        "p", "adv-sub adv-note",
        `Azul: ${name(game.awayTeam)} · ` +
        `Naranja: ${name(game.homeTeam)}. ` +
        "Verde: mejor cifra del duelo. En xGD/60, " +
        "las barras usan magnitudes y la cifra conserva el signo."
      )
    );

    const reading = node("section", "adv-reading");
    const readingText = node("p");
    reading.append(
      node("h3", "", "Lectura rápida"),
      readingText
    );

    const detailRows = new Map();
    const extraSections = DETAIL_GROUPS.map(group => {
      const section = node("details", "adv-quality adv-detail");
      section.open = group.key === "offense";
      section.append(node("summary", "", group.title));

      const body = node("div", "adv-detail-body");
      const headings = node("div", "adv-detail-teams adv-sub");
      headings.append(
        node("span", "", name(game.awayTeam)),
        node("span", "", name(game.homeTeam))
      );

      const box = node("div");
      detailRows.set(group.key, box);
      body.append(
        headings, box,
        node("p", "adv-sub adv-note", group.note)
      );
      section.append(body);
      return section;
    });

    const specialTeams = createSpecialTeams(schedule, game, {
      node, name, format, dateLabel, metricRow,
    });
    const details = node("details", "adv-quality");
    details.append(
      node("summary", "", "Calidad y fiabilidad de los datos")
    );
    const quality = node("div", "adv-quality-body");
    details.append(quality);

    const updated = node(
      "p", "adv-sub adv-note",
      `Actualizado: ${dateLabel(data.updated_at)} · Caracas`
    );

    content.append(
      teams, controls, panel, reading, ...extraSections, specialTeams.element, details, updated
    );

    function render(period) {
      const away = pair.away.periods[period];
      const home = pair.home.periods[period];

      for (const button of controls.children) {
        button.setAttribute(
          "aria-pressed",
          String(button.dataset.period === period)
        );
      }

      sample.textContent = PERIODS[period];
      specialTeams.render(period);
      for (const group of DETAIL_GROUPS) {
        const box = detailRows.get(group.key);
        const declared = data.metric_groups?.[group.key] || [];

        if (!group.rows.every(([key]) => declared.includes(key))) {
          box.replaceChildren(node(
            "p", "adv-warning",
            "Datos de este apartado pendientes de actualización."
          ));
          continue;
        }

        box.replaceChildren(...group.rows.map(
          ([key, title, lower, percent, digits]) =>
            metricRow(
              key, title, lower, percent, away, home, digits
            )
        ));
      }

      rows.replaceChildren(
        ...STATS.map(stat =>
          metricRow(...stat, away, home)
        )
      );

      quality.replaceChildren();

      const credit = node("p");
      const link = node("a", "", "MoneyPuck");
      link.href = "https://moneypuck.com/data.htm";
      link.target = "_blank";
      link.rel = "noopener noreferrer";

      credit.append(
        "Fuente: ", link,
        " · 5v5 · sin ajuste por marcador."
      );

      quality.append(
        credit,
        node(
          "p", "",
          "Corte prepartido: fechas anteriores a " +
          `${pair.cutoff_date} del calendario NHL.`
        )
      );

      if (data.source.last_modified) {
        quality.append(
          node(
            "p", "adv-sub",
            "Archivo de MoneyPuck: " +
            `${dateLabel(data.source.last_modified)} · Caracas`
          )
        );
      }

      for (const [team, item] of [
        [game.awayTeam, away],
        [game.homeTeam, home],
      ]) {
        quality.append(
          node(
            "p", "",
            `${name(team)}: ${item.sample_games} PJ · ` +
            `${format(item.sample_minutes, 1)} minutos 5v5 · ` +
            `cobertura ${
              item.coverage_verified ? "verificada" : "incompleta"
            }.`
          )
        );

        if (item.first_game_date && item.last_game_date) {
          quality.append(
            node(
              "p", "adv-sub",
              `${item.first_game_date} — ${item.last_game_date}`
            )
          );
        }

        for (const warning of item.warnings || []) {
          quality.append(
            node(
              "p", "adv-warning",
              `${name(team)}: ${warning}`
            )
          );
        }
      }

      const timestamp = new Date(data.updated_at).getTime();
      if (
        !Number.isFinite(timestamp) ||
        timestamp > Date.now() + 300000 ||
        Date.now() - timestamp > 26 * 3600000
      ) {
        quality.append(
          node(
            "p", "adv-warning",
            "Revisar vigencia: fecha inválida, futura " +
            "o más de 26 horas sin renovar."
          )
        );
      }

      const a = away.metrics;
      const b = home.metrics;

      if (
        away.coverage_verified &&
        home.coverage_verified &&
        [
          a.xgf_per60, b.xgf_per60,
          a.xga_per60, b.xga_per60,
        ].every(Number.isFinite)
      ) {
        const attack = a.xgf_per60 === b.xgf_per60
          ? "Producción de xG igualada."
          : `${name(
              a.xgf_per60 > b.xgf_per60
                ? game.awayTeam : game.homeTeam
            )} genera más xG por 60 minutos.`;

        const defense = a.xga_per60 === b.xga_per60
          ? "xGA/60 igualado."
          : `${name(
              a.xga_per60 < b.xga_per60
                ? game.awayTeam : game.homeTeam
            )} permite menos xG por 60 minutos.`;

        readingText.textContent = `${attack} ${defense}`;

        if (
          Math.min(away.sample_games, home.sample_games) < 10
        ) {
          readingText.textContent +=
            " Muestra pequeña: interpretar con cautela.";
        }
      } else {
        readingText.textContent =
          "Muestra insuficiente o incompleta. " +
          "Revisa la calidad de los datos.";
      }
    }

    for (const [key, title] of Object.entries(PERIODS)) {
      const button = node("button", "", title);
      button.type = "button";
      button.dataset.period = key;
      button.addEventListener(
        "click", () => render(key)
      );
      controls.append(button);
    }

    render("last5");
  } catch (error) {
    content.replaceChildren(
      node(
        "p", "adv-warning",
        `Estadísticas no disponibles: ${error.message}`
      )
    );
    console.error("Estadísticas NHL:", error);
  }
}
