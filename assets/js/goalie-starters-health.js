// Cada proveedor conserva su fecha; las comparaciones NHL no son anuncios de titular.
const PROVIDERS = ["ESPN", "Daily Faceoff", "NHL"];
const COMBINED = "ESPN / Daily Faceoff / NHL";
function originKey(source) {
  try {
    const url = new URL(source.origin_url);
    if (url.protocol !== "https:") throw new Error();
    let host = url.hostname.replace(/^www\./, "");
    if (["twitter.com", "x.com"].includes(host)) host = "x.com";
    return host + url.pathname.replace(/\/$/, "");
  } catch { return `provider:${source.provider}`; }
}
function inspectSources(row, team, start, reference) {
  if (!["pending", "disputed", "consensus", "consensus_projected", "single_source", "projected_single"].includes(row.verification)) {
    return "Estado de verificación del titular inesperado";
  }
  if (!Array.isArray(row.sources) || row.sources.length !== 3 ||
      new Set(row.sources.map(source => source.provider)).size !== 3 ||
      row.sources.some(source => !PROVIDERS.includes(source.provider) || source.team_id !== team.id)) {
    return "Detalle de fuentes de titulares incompleto";
  }
  const votes = [];
  let issue = null;
  for (const source of row.sources) {
    const query = Date.parse(source.checked_at);
    const fresh = Number.isFinite(query) && query < start && query <= Date.now() + 300000 && reference - query <= 45 * 60000;
    const published = source.reported_at == null ? null : Date.parse(source.reported_at);
    const validDate = published === null || Number.isFinite(published) && published <= query && published < start;
    if (!source.available || !fresh || !validDate) issue ||= "Hay fuentes de titulares no disponibles o sin consulta vigente";
    if (source.provider === "NHL" && (source.can_vote || source.counted)) return "Una comparación NHL no confirma al titular";
    if (source.counted) {
      if (!source.available || !fresh || !validDate || !source.can_vote ||
          source.identity_status !== "matched" || !/^[0-9]+$/.test(source.player_id || "") ||
          !["confirmed", "projected"].includes(source.status)) return "Hay votos de titular sin verificar";
      votes.push(source);
    } else if (![null, "not_announced", "no_starting_goalie_field"].includes(source.reason)) {
      issue ||= "Hay anuncios de titulares pendientes de validar";
    }
  }
  if (row.verification === "disputed") return "Hay fuentes que discrepan sobre el titular";
  const confirmed = new Set(votes.filter(source => source.status === "confirmed").map(source => source.player_id));
  if (confirmed.size > 1) return "Hay confirmaciones contradictorias de titulares";
  const supporters = votes.filter(source => source.player_id === row.player_id);
  const confirmations = supporters.filter(source => source.status === "confirmed");
  const groups = new Set(supporters.map(originKey));
  if (row.support_count !== supporters.length || row.evidence_group_count !== groups.size ||
      row.confirmation_count !== new Set(confirmations.map(originKey)).size) return "Recuento de respaldo de titulares inválido";
  if (row.status === "confirmed" && !confirmations.length || row.status === "projected" && (!supporters.length || confirmations.length) ||
      row.status === "pending" && votes.length) return "Estado de titular sin respaldo en sus fuentes";
  if (["consensus", "consensus_projected"].includes(row.verification) && groups.size < 2) return "El consenso repite el mismo anuncio";
  if (row.verification === "consensus" && !confirmations.length || row.verification === "consensus_projected" && confirmations.length) {
    return "El consenso no distingue proyección y confirmación";
  }
  if (row.projection_disagreement) issue ||= "Una proyección difiere del titular confirmado";
  return issue;
}
export function inspectGoalieStarters(data, schedule) {
  if (data.schema_version !== 1 || !["Daily Faceoff", COMBINED].includes(data.source?.name) || !data.games) {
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
    if (!Number.isFinite(queried) || queried >= start || queried > Date.now() + 300000) return "Fecha de consulta de titulares inválida";
    const reference = Math.min(start, Date.now());
    if (reference - queried > 45 * 60000) {
      return start <= Date.now() ? "La última consulta de titulares fue más de 45 min antes del inicio" : "Más de 45 min sin consultar titulares";
    }
    for (const side of ["away", "home"]) {
      const row = pair[side];
      if (row?.team_id !== game[`${side}Team`].id || !["confirmed", "projected", "pending"].includes(row.status) ||
          row.checked_at !== pair.checked_at) return "Anuncio de titulares incompleto";
      if (row.status_reason) return row.verification === "disputed" ? "Hay fuentes que discrepan sobre el titular" : "Hay un anuncio de titular pendiente de validar";
      if (row.reported_at != null) {
        const published = Date.parse(row.reported_at);
        if (!Number.isFinite(published) || published > queried || published >= start) return "Fecha de publicación del titular inválida";
      }
      if (row.status !== "pending" && (!row.goalie_name || row.identity_status !== "matched" ||
          typeof row.player_id !== "string" || !/^\d+$/.test(row.player_id))) return "Titular anunciado sin correspondencia única con NHL";
      if (pair.verification_version === 2) {
        const issue = inspectSources(row, game[`${side}Team`], start, reference);
        if (issue) return issue;
      } else if (data.source.name === COMBINED && !(pair.frozen && start <= Date.now())) {
        return "Falta el contraste de fuentes del encuentro";
      }
    }
  }
  return data.coverage_verified === true && data.identity_verified === true ? null : "Hay anuncios de titulares sin verificar";
}
