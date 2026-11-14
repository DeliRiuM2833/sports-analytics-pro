export function inspectModelStatus(data, schedule, now = Date.now()) {
  if (!data) return 'Registro pendiente de activar';
  if (data.schema_version !== 1 || data.registry_version !== 1 ||
      data.phase !== 'history_accumulation' || data.target !== 'winner_including_ot_so') return 'Formato del registro no verificado';
  if (data.date !== schedule.date) return 'Registro de otra jornada';
  const stamp = Date.parse(data.updated_at);
  if (!Number.isFinite(stamp) || stamp > now + 5000) return 'Fecha del registro no válida';
  if (now - stamp > 90 * 60000) return 'Registro sin renovar durante más de 90 minutos';
  for (const key of ['brier_score', 'mae', 'calibration', 'confidence', 'model_version']) {
    if (data[key] !== null) return 'Métricas del modelo sin evaluación verificable';
  }
  if (!data.counts || data.counts.predictions_evaluated !== null) return 'Evaluación de predicciones pendiente de verificar';
  for (const key of ['registered_games', 'with_final_result', 'recovered_games', 'prospective_frozen',
    'all_input_refs_and_result', 'result_errors', 'unverified_publications', 'fixture_changes']) {
    if (!Number.isInteger(data.counts[key]) || data.counts[key] < 0 ||
        (key !== 'registered_games' && data.counts[key] > data.counts.registered_games)) return 'Contadores del registro no válidos';
  }
  if (data.counts.unverified_publications || data.counts.fixture_changes) return 'Capturas con publicación u horario pendientes de revisión; validación pendiente';
  if (data.counts.result_errors) return 'Resultados pendientes de recuperar; validación pendiente';
  return 'Validación pendiente · acumulando historial';
}

export function modelStatusDetail(data) {
  const count = key => Number.isInteger(data?.counts?.[key]) ? data.counts[key] : '—';
  return `Victoria final con OT/SO · registros: ${count('registered_games')}; con resultado: ${count('with_final_result')}; ` +
    `capturas nuevas congeladas: ${count('prospective_frozen')}; siete referencias y resultado: ${count('all_input_refs_and_result')}. ` +
    'Calidad por variable pendiente. Brier: — · MAE: — · Calibración pendiente.';
}
