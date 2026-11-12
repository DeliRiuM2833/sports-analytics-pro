// Cada archivo conserva su propia fecha; una plantilla no confirma al titular.
const periods = ["season", "last10", "last5"];
const situations = ["all", "5on5", "4on5"];

export function inspectGoalies(data, schedule) {
  if (data.schema_version !== 1 || data.time_unit !== "seconds" ||
      !data.games || !Array.isArray(schedule.games)) return "Formato de porteros inesperado";
  const disagreements = new Set();
  for (const game of schedule.games) {
    const pair = data.games[String(game.id)];
    if (!pair || pair.reference_start_time_utc !== game.startTimeUTC ||
        pair.cutoff_exclusive !== true) return "Falta el corte prepartido de algún encuentro";
    const day = new Intl.DateTimeFormat("en-CA", {
      timeZone: "America/New_York", year: "numeric", month: "2-digit", day: "2-digit",
    }).formatToParts(new Date(game.startTimeUTC));
    const part = type => day.find(item => item.type === type)?.value;
    if (pair.cutoff_date !== `${part("year")}-${part("month")}-${part("day")}`) {
      return "Corte de porteros inesperado";
    }
    if (pair.status === "no_pregame_snapshot") return "Falta una captura previa al inicio";
    const observed = Date.parse(pair.observed_at);
    if (!Number.isFinite(observed) || observed >= Date.parse(game.startTimeUTC) ||
        observed > Date.now() + 300000) return "Captura de porteros inválida";
    if (!pair.frozen && Date.now() - observed > 26 * 3600000) return "Estadísticas de porteros antiguas";
    for (const side of ["away", "home"]) {
      const team = pair[side];
      if (team?.team_id !== game[`${side}Team`].id ||
          !team.goalies || !Object.keys(team.goalies).length) return "Plantilla NHL de porteros incompleta";
      for (const [id, goalie] of Object.entries(team.goalies)) {
        if (goalie.id !== id) return "Identidad de portero inconsistente";
        for (const key of periods) {
          const window = goalie.periods?.[key];
          if (!window || !Number.isInteger(window.sample_games) || window.sample_games < 0 ||
              !Array.isArray(window.game_ids) || !Array.isArray(window.expected_game_ids)) {
            return "Ventana de apariciones inválida";
          }
          const actual = new Set(window.game_ids.map(String));
          const expected = new Set(window.expected_game_ids.map(String));
          if (actual.has(String(game.id)) || actual.size !== window.sample_games ||
              window.game_ids.length !== actual.size || window.expected_game_ids.length !== expected.size ||
              actual.size !== expected.size || [...expected].some(id => !actual.has(id)) ||
              window.starts + window.relief_appearances !== window.sample_games) {
            return "La ventana de porteros no coincide con NHL";
          }
          if (!Array.isArray(window.source_game_ids) ||
              new Set(window.source_game_ids.map(String)).size !== actual.size ||
              window.source_game_ids.some(id => !actual.has(String(id))) ||
              window.unexpected_game_ids?.length) {
            return "Las apariciones de MoneyPuck no coinciden con NHL";
          }
          for (const [gid, fields] of Object.entries(window.counter_mismatches || {})) {
            if (!Array.isArray(fields) || fields.some(k => !["ongoal", "icetime", "goals"].includes(k))) {
              return "Identidad, fecha o aparición de portero sin verificar";
            }
            if (window.metric_source !== "MoneyPuck" || !window.counter_differences?.[gid]) {
              return "Diferencias entre fuentes sin trazabilidad";
            }
            for (const field of fields) {
              const values = window.counter_differences[gid][field];
              if (!Number.isFinite(values?.moneypuck) || !Number.isFinite(values?.nhl) ||
                  !Number.isFinite(values?.difference) ||
                  Math.abs(values.difference - (values.moneypuck - values.nhl)) > 1e-8) {
                return "Comparación de contadores incompleta";
              }
            }
            disagreements.add(`${id}/${gid}`);
          }
          if (!window.coverage_verified) return "Faltan apariciones, situaciones o contadores de porteros";
          for (const sit of situations) {
            const sample = window.situations?.[sit];
            if (!sample?.coverage_verified || !Array.isArray(sample.game_ids) ||
                sample.game_ids.length !== actual.size ||
                new Set(sample.game_ids.map(String)).size !== actual.size ||
                sample.game_ids.some(id => !actual.has(String(id)))) return "Situaciones de porteros incompletas";
            if (["no_participation", "no_appearances"].includes(sample.status)) {
              if (Object.values(sample.metrics || {}).some(v => v !== null) ||
                  (sample.status === "no_appearances" && actual.size !== 0) ||
                  ["icetime", "xGoals", "goals", "ongoal"].some(k => sample.totals?.[k] !== 0)) {
                return "Tasas o contadores sin participación";
              }
              continue;
            }
            if (sample.status !== "ok" || !Number.isFinite(sample.totals?.icetime) ||
                sample.totals.icetime <= 0 ||
                ["gsax", "gsax_per60", "gaa", "xga_per60"].some(k => !Number.isFinite(sample.metrics?.[k]))) {
              return "Minutos o métricas de porteros no disponibles";
            }
            if (sample.metrics.gaa < 0 || sample.metrics.xga_per60 < 0) return "Tasas negativas de porteros";
            const sv = sample.metrics.sv_pct;
            if (sample.totals.ongoal > 0 ? !Number.isFinite(sv) || sv < 0 || sv > 100 : sv !== null) {
              return "SV% de porteros inválido";
            }
          }
        }
      }
    }
  }
  if (data.coverage_verified !== true) return "Hay datos de porteros sin verificar";
  return disagreements.size
    ? `Cobertura completa; diferencias NHL/MoneyPuck en ${disagreements.size} apariciones (métricas MoneyPuck)`
    : null;
}
