// Pure validation shared by data health and the future matchup component.
const ADV = {
  flurry_xgf_per60: ['flurryAdjustedxGoalsFor'],
  flurry_xga_per60: ['flurryAdjustedxGoalsAgainst'],
  rebounds_for_per60: ['reboundsFor'],
  rebounds_against_per60: ['reboundsAgainst'],
  low_danger_for_per60: ['lowDangerShotsFor'],
  low_danger_against_per60: ['lowDangerShotsAgainst'],
  medium_danger_for_per60: ['mediumDangerShotsFor'],
  medium_danger_against_per60: ['mediumDangerShotsAgainst'],
  gf_minus_xgf: ['goalsFor', 'xGoalsFor'],
  ga_minus_xga: ['goalsAgainst', 'xGoalsAgainst'],
};

function equal(value, expected) {
  return expected === null ? value === null :
    Number.isFinite(value) && Math.abs(value - expected) <= 0.00001;
}

function check(sample, rules, seconds) {
  const t = sample?.totals;
  if (!t || !Number.isFinite(seconds) || seconds < 0) return false;
  return Object.entries(rules).every(([metric, fields]) => {
    if (fields.some(f => !Number.isFinite(t[f]) || t[f] < 0)) return false;
    const expected = seconds === 0 ? null : fields.length === 2
      ? t[fields[0]] - t[fields[1]] : t[fields[0]] * 3600 / seconds;
    return equal(sample.metrics?.[metric], expected);
  });
}

export function inspectMatchupData(advanced, special, schedule) {
  if (advanced?.matchup_data_version !== 1 || special?.matchup_data_version !== 1)
    return 'Ampliación de matchup pendiente de generar';
  if (advanced.date !== schedule.date || special.date !== schedule.date)
    return 'Las fuentes de matchup corresponden a otra jornada';
  for (const game of schedule.games) {
    const gid = String(game.id), a = advanced.games?.[gid], b = special.games?.[gid];
    if (!a || !b) return 'Falta una captura de matchup para algún encuentro';
    if (a.cutoff_exclusive !== true || b.cutoff_exclusive !== true ||
        Date.parse(b.cutoff_start_time_utc) !== Date.parse(game.startTimeUTC))
      return 'Corte de matchup inesperado';
    for (const side of ['away', 'home']) {
      if (a[side]?.team_id !== game[side + 'Team'].id ||
          b[side]?.team_id !== game[side + 'Team'].id)
        return 'Equipos de matchup incompatibles';
      for (const window of ['season', 'last10', 'last5']) {
        const ap = a[side].periods?.[window], bp = b[side].periods?.[window];
        if (!ap?.coverage_verified || !bp?.coverage_verified)
          return 'Hay muestras de matchup incompletas';
        if (!Array.isArray(ap.game_ids) || !Array.isArray(bp.game_ids) ||
            ap.game_ids.includes(gid) || ap.game_ids.length !== bp.game_ids.length ||
            ap.game_ids.some((id, i) => id !== bp.game_ids[i]))
          return 'Las ventanas de las fuentes no coinciden';
        if (ap.game_ids.length === 0) return 'Sin partidos previos para matchup';
        if (!check(ap, ADV, ap.totals?.iceTime))
          return 'Faltan métricas nuevas o su cálculo 5v5 no coincide; puede ser una captura congelada anterior';
        for (const [sit, suffix, direction] of [['5on4', 'gf', 'for'], ['4on5', 'ga', 'against']]) {
          const rules = {
            [`${suffix}_${sit}_per60`]: [`${sit}_goals`],
            [`sog_${direction}_${sit}_per60`]: [`${sit}_sog`],
            [`flurry_x${suffix}_${sit}_per60`]: [`${sit}_flurry_xg`],
            [`rebounds_${direction}_${sit}_per60`]: [`${sit}_rebounds`],
            [`${suffix}_minus_x${suffix}_${sit}`]: [`${sit}_goals`, `${sit}_xg`],
          };
          if (!check(bp, rules, bp.totals?.[`${sit}_seconds`]))
            return 'Faltan métricas nuevas o su cálculo PP/PK no coincide; puede ser una captura congelada anterior';
        }
        const t = bp.totals, n = bp.game_ids.length;
        if (!equal(bp.metrics.pk_opportunities_per_game, t.times_shorthanded / n) ||
            !equal(bp.metrics.penalty_differential_per_game, (t.penalties_drawn - t.penalties_taken) / n))
          return 'Frecuencia o diferencial de disciplina incompatible';
      }
    }
  }
  return '';
}
