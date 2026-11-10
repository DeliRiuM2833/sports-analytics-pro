const KEY = "sap:nhl:following:v1";

function node(tag, className, text) {
  const item = document.createElement(tag);
  if (className) item.className = className;
  if (text !== undefined) item.textContent = text;
  return item;
}

function teamName(team) {
  return typeof team.commonName === "string"
    ? team.commonName : team.commonName?.default || team.abbrev;
}

function snapshot(game) {
  return {
    id: String(game.id),
    away: teamName(game.awayTeam),
    home: teamName(game.homeTeam),
    start: game.startTimeUTC
  };
}

function readSaved() {
  const raw = localStorage.getItem(KEY);
  if (raw === null) return [];

  const data = JSON.parse(raw);
  if (data.version !== 1 || !Array.isArray(data.games)) {
    throw new Error("Formato de seguimiento no válido.");
  }

  const seen = new Set();
  return data.games.filter(game => {
    const valid = game && /^\d+$/.test(game.id)
      && typeof game.away === "string"
      && typeof game.home === "string"
      && Number.isFinite(new Date(game.start).getTime());
    if (!valid || seen.has(String(game.id))) return false;
    seen.add(String(game.id));
    game.id = String(game.id);
    return true;
  });
}

export function initializeFollowing(schedule) {
  const entry = document.querySelector("aside .side .entry");
  if (!entry) return;

  const heading = node("h3", "", "Partidos guardados");
  const list = node("div");
  const message = node("p", "small muted");
  message.setAttribute("role", "alert");
  entry.replaceChildren(heading, list, message);

  const current = new Map(
    schedule.games.map(game => [String(game.id), snapshot(game)])
  );
  const buttons = new Map();
  let saved = [];
  let available = true;

  function load() {
    try {
      saved = readSaved();
      available = true;
      message.textContent = "";
    } catch {
      available = false;
      message.textContent =
        "No se pudo leer el seguimiento de este navegador.";
    }
  }

  function save(next) {
    try {
      localStorage.setItem(KEY, JSON.stringify({
        version: 1,
        games: next
      }));
      saved = next;
      message.textContent = "";
      render();
    } catch {
      message.textContent =
        "No se pudo guardar el cambio en este navegador.";
    }
  }

  function toggle(id) {
    if (!available) return;
    if (saved.some(game => game.id === id)) {
      save(saved.filter(game => game.id !== id));
    } else if (current.has(id)) {
      save([...saved, current.get(id)]);
    }
  }

  function render() {
    heading.textContent = `Partidos guardados (${saved.length})`;
    list.replaceChildren();

    for (const [id, button] of buttons) {
      const selected = saved.some(game => game.id === id);
      button.textContent = selected
        ? "Quitar de seguimiento" : "Guardar partido";
      button.setAttribute("aria-pressed", String(selected));
      button.disabled = !available;
    }

    if (!saved.length) {
      list.append(node("p", "small muted",
        available
          ? "Todavía no hay encuentros guardados."
          : "Seguimiento no disponible."));
      return;
    }

    for (const stored of saved) {
      const game = current.get(stored.id) || stored;
      const item = node("div", "follow-entry");
      const title = `${game.away} vs ${game.home}`;
      const label = current.has(stored.id)
        ? node("a", "follow-link", title)
        : node("span", "", title);

      if (current.has(stored.id)) {
        label.href = `partido.html?id=${encodeURIComponent(stored.id)}`;
      }

      const date = new Intl.DateTimeFormat("es-VE", {
        timeZone: "America/Caracas",
        dateStyle: "short",
        timeStyle: "short"
      }).format(new Date(game.start));

      const remove = node("button", "follow-button", "Quitar");
      remove.type = "button";
      remove.disabled = !available;
      remove.setAttribute("aria-label", `Quitar ${title} del seguimiento`);
      remove.addEventListener("click", () => toggle(stored.id));

      item.append(label, node("p", "small muted", `${date} · Caracas`));
      if (!current.has(stored.id)) {
        item.append(node("p", "small muted",
          "Fuera de la jornada disponible."));
      }
      item.append(remove);
      list.append(item);
    }
  }

  load();

  for (const game of schedule.games) {
    const id = String(game.id);
    if (!/^\d+$/.test(id)) continue;
    const card = document.querySelector(`[data-game-id="${id}"]`);
    if (!card) continue;

    const button = node("button", "follow-button");
    button.type = "button";
    button.addEventListener("click", () => toggle(id));
    buttons.set(id, button);
    card.append(button);
  }

  window.addEventListener("storage", event => {
    if (event.key === KEY || event.key === null) {
      load();
      render();
    }
  });

  render();
}
