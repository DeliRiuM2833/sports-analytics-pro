const providers = ['ESPN', 'NHL', 'Daily Faceoff'];
const baseGroups = ['f1','f2','f3','f4','d1','d2','d3'];
const states = new Set(['pending','partial','projected','confirmed','disputed']);

export function inspectLineups(data, schedule, now = Date.now()) {
  if (data?.schema_version !== 1 || data.mode !== 'production' || data.date !== schedule.date || !data.games) {
    return 'Formato o jornada de alineaciones inesperados';
  }
  let warnings = 0;
  for (const game of schedule.games) {
    const pair = data.games[String(game.id)], start = Date.parse(game.startTimeUTC);
    if (!pair || pair.game_id !== String(game.id) || pair.start_time_utc !== game.startTimeUTC) return 'Falta la captura de algún encuentro';
    if (pair.status === 'no_pregame_snapshot') return 'Sin captura prepartido de algún encuentro';
    const captured = Date.parse(pair.observed_at);
    if (!Number.isFinite(captured) || captured >= start || captured > now + 5000) return 'Captura fuera del corte prepartido';
    if (pair.status !== 'pregame_snapshot') return 'Hay equipos con fuentes incompletas';
    if (now < start && now - captured > 45 * 60000) return 'Más de 45 min sin renovar alguna alineación';
    for (const side of ['away','home']) {
      const team = pair[side];
      if (team?.team_id !== game[`${side}Team`].id || !team.players || !Object.keys(team.players).length ||
          !states.has(team.lineup_status) || !Array.isArray(team.groups) || !Array.isArray(team.injuries) || !Array.isArray(team.special_units)) {
        return 'Plantilla o alineación incompleta';
      }
      if (!Array.isArray(team.sources) || team.sources.length !== 3 ||
          new Set(team.sources.map(s => s.provider)).size !== 3 || !providers.every(p => team.sources.some(s => s.provider === p))) {
        return 'Falta el registro de las tres fuentes';
      }
      if (!baseGroups.every(key => team.groups.some(g => g.group === key))) return 'Faltan líneas o parejas defensivas';
      for (const source of team.sources) {
        if (source.status !== 'observed') { warnings++; continue; }
        const checked = Date.parse(source.checked_at);
        if (!Number.isFinite(checked) || checked >= start || checked > captured + 5000) return 'Consulta fuera de la captura prepartido';
        if (now < start && now - checked > 45 * 60000) return 'Alguna fuente lleva más de 45 min sin consultarse';
        if (source.reported_at && Date.parse(source.reported_at) > checked) return 'Publicación posterior a la consulta';
      }
      for (const group of [...team.groups, ...team.special_units]) {
        if (!states.has(group.status) || !Array.isArray(group.players) || !Array.isArray(group.versions)) return 'Grupo de jugadores inválido';
        const ids = group.players.map(p => p.player_id).filter(Boolean);
        if (new Set(ids).size !== ids.length) return 'Jugador repetido en una unidad';
        const chosen = [...ids].sort().join(',');
        const comparable = group.versions.filter(v => v.can_compare);
        const support = comparable.filter(v => v.players.map(p => p.player_id).sort().join(',') === chosen);
        if (!Number.isInteger(group.support_count) || group.support_count !== new Set(support.map(v => v.provider)).size) return 'Recuento de fuentes incompatible';
        if (group.status === 'confirmed') {
          const explicit = support.some(v => v.explicitly_confirmed && v.game_match_verified);
          if (!explicit || new Set(support.map(v => v.provider)).size < 2 || new Set(support.map(v => v.origin)).size < 2) {
            return 'Confirmación sin respaldo explícito suficiente';
          }
        }
        if (['disputed','pending','partial'].includes(group.status) ||
            group.versions.some(v => v.players.some(p => p.identity_status !== 'matched'))) warnings++;
      }
      warnings += team.injuries.filter(p => p.status === 'disputed' || p.identity_status !== 'matched').length;
      if (team.lineup_status === 'disputed') warnings++;
    }
  }
  return warnings ? `Fuentes por verificar (${warnings} avisos)` : null;
}
