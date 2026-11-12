// La consulta de titulares tiene su propia fecha y no depende del selector de porteros.
export function inspectGoalieStarters(data, schedule) {
  if (data.schema_version !== 1 || data.source?.name !== "Daily Faceoff" || !data.games) {
    return "Formato de titulares inesperado";
  }
  for (const game of schedule.games) {
    const pair = data.games[String(game.id)];
    const start = Date.parse(game.startTimeUTC);
    if (!pair || pair.reference_start_time_utc !== game.startTimeUTC || !Number.isFinite(start)) {
      return "Falta la referencia del encuentro en titulares";
    }
    if (pair.status === "no_pregame_snapshot") return "Falta una captura de titulares previa al inicio";
    if (pair.source_status !== "ok") return "Falta un listado de titulares coincidente";
    const queried = Date.parse(pair.checked_at);
    if (!Number.isFinite(queried) || queried >= start || queried > Date.now() + 300000) {
      return "Fecha de consulta de titulares inválida";
    }
    const reference = Math.min(start, Date.now());
    if (reference - queried > 45 * 60000) {
      return start <= Date.now()
        ? "La última consulta de titulares fue más de 45 min antes del inicio"
        : "Más de 45 min sin consultar titulares";
    }
    for (const side of ["away", "home"]) {
      const row = pair[side];
      if (row?.team_id !== game[`${side}Team`].id ||
          !["confirmed", "projected", "pending"].includes(row.status) ||
          row.checked_at !== pair.checked_at) return "Anuncio de titulares incompleto";
      if (row.status_reason) return "Hay un anuncio de titular pendiente de validar";
      if (row.reported_at !== null) {
        const published = Date.parse(row.reported_at);
        if (!Number.isFinite(published) || published > queried || published >= start) {
          return "Fecha de publicación del titular inválida";
        }
      }
      if (row.status !== "pending" && (!row.goalie_name || row.identity_status !== "matched" ||
          typeof row.player_id !== "string" || !/^\d+$/.test(row.player_id))) {
        return "Titular anunciado sin correspondencia única con NHL";
      }
    }
  }
  return data.coverage_verified === true && data.identity_verified === true
    ? null : "Hay anuncios de titulares sin verificar";
}
