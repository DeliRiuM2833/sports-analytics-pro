// Read-only display; these stats never feed the model.
export function selectBasicBackup(doc, game, scheduleDate) {
  if (doc?.schema_version !== 1 || doc.date !== scheduleDate ||
      doc.source !== "NHL Gamecenter boxscore") return null;
  const pair = doc.games?.[String(game.id)];
  if (!pair || Date.parse(pair.start) !== Date.parse(game.startTimeUTC)) return null;
  for (const side of ["away", "home"]) {
    const data = pair[side];
    if (data?.team_id !== game[side + "Team"]?.id ||
        !Array.isArray(data.verified_games) || !Array.isArray(data.players) ||
        data.verified_games.length > data.expected) return null;
  }
  return pair.away.verified_games.length || pair.home.verified_games.length ? pair : null;
}

export async function showBasicBackup(schedule, game, mount) {
  async function read(name) {
    const r = await fetch("data/nhl/" + name + ".json", {cache:"no-store"});
    return r.ok ? r.json() : null;
  }
  const checked = await Promise.allSettled(["players","goalies","basic_backup"].map(read));
  const [skaters, goalies, backup] = checked.map(x => x.status === "fulfilled" ? x.value : null);
  const has = (doc, types) => doc?.date === schedule.date && types.includes(doc.games?.[game.id]?.status);
  const needSkaters = !has(skaters, ["pregame_snapshot"]);
  const needGoalies = !has(goalies, ["ok"]);
  if (!needSkaters && !needGoalies) return;
  const pair = selectBasicBackup(backup, game, schedule.date);
  if (!pair) return;
  const make = (tag, str) => {
    const el = document.createElement(tag); el.textContent = str; return el;
  };
  const box = make("details", "");
  box.className = "context-details";
  box.open = true;
  box.append(make("summary", "Estadísticas básicas de respaldo · NHL"));
  box.append(make("p", "Últimos 5 partidos de cada equipo, no últimas 5 apariciones de cada jugador. No incluye PP/PK, métricas avanzadas ni pronósticos."));
  for (const team of [pair.away, pair.home]) {
    box.append(make("h3", team.team + " · " + team.verified_games.length + "/" + team.expected + " partidos verificados"));
    if (!team.verified_games.length) {
      box.append(make("p", "Sin estadísticas verificadas")); continue;
    }
    const groups = [
      [needSkaters, false, "Jugadores", "Goles, asistencias, tiros a puerta", "sog",
        p => p.goals + " G · " + p.assists + " A · " + p.sog + " tiros"],
      [needGoalies, true, "Porteros", "Paradas de tiros recibidos", "shotsAgainst",
        p => p.saves + "/" + p.shotsAgainst + " paradas"]
    ];
    for (const [needed, goalie, title, hint, sort, stats] of groups) {
      if (!needed) continue;
      const group = make("details", "");
      group.open = true;
      group.append(make("summary", title + " · " + hint));
      const list = make("ul", "");
      for (const p of team.players.filter(p => p.goalie === goalie).sort((a,b) => b[sort]-a[sort])) {
        list.append(make("li", p.name + " · " + p.games + " PJ · " + stats(p) + " · " + Math.floor(p.seconds/60) + " min"));
      }
      group.append(list);
      box.append(group);
    }
  }
  mount.append(box);
}
