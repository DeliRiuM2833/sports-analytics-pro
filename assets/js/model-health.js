export function inspectModelStatus(data, schedule, now = Date.now()) {
  if (!data) return 'Registro pendiente de activar';
  if (data.schema_version !== 1 || data.registry_version !== 1 ||
      !['history_accumulation','shadow_evaluation'].includes(data.phase) || data.target !== 'winner_including_ot_so') return 'Formato del registro no verificado';
  if (data.date !== schedule.date) return 'Registro de otra jornada';
  const stamp = Date.parse(data.updated_at);
  if (!Number.isFinite(stamp) || stamp > now + 5000) return 'Fecha del registro no válida';
  if (now - stamp > 90 * 60000) return 'Registro sin renovar durante más de 90 minutos';
  if (!data.counts) return 'Evaluación de predicciones pendiente de verificar';
  if (Object.hasOwn(data.counts,'input_read_errors') && (!Number.isInteger(data.counts.input_read_errors) ||
    data.counts.input_read_errors < 0 || data.counts.input_read_errors > data.counts.registered_games)) return 'Contador de lectura de entradas no válido';
  if (data.phase === 'history_accumulation') {
    for (const key of ['brier_score', 'mae', 'calibration', 'confidence', 'model_version']) {
      if (data[key] !== null) return 'Métricas del modelo sin evaluación verificable';
    }
    if (data.counts.predictions_evaluated !== null) return 'Evaluación de predicciones pendiente de verificar';
  } else {
    if (data.shadow_schema_version !== 1 || data.model_version !== 'nhl-winner-context-5v5-v0.1' || data.mae !== null || data.confidence !== null ||
        data.validation_status !== 'Validación pendiente') return 'Versión o validación del seguimiento no verificadas';
    for (const key of ['shadow_predictions','shadow_frozen','shadow_scored','shadow_publication_errors','shadow_review_cases','predictions_evaluated']) {
      if (!Number.isInteger(data.counts[key]) || data.counts[key] < 0 || data.counts[key] > data.counts.registered_games) return 'Contadores de seguimiento no válidos';
    }
    const c=data.counts, e=data.evaluation;
    if (c.shadow_scored !== c.predictions_evaluated || c.shadow_scored > c.shadow_frozen ||
        c.shadow_frozen > c.shadow_predictions || !e || e.n_oos !== c.shadow_scored ||
        !Number.isInteger(e.n_dates) || e.n_dates < 0 || e.n_dates > e.n_oos) return 'Evaluación prospectiva inconsistente';
    if (e.n_oos < 50 || e.n_dates < 10) {
      if (data.brier_score !== null || data.calibration !== null || e.brier_model !== null ||
          e.brier_equal !== null || e.brier_home_only !== null) return 'Métricas agregadas con muestra insuficiente';
    } else if (!['brier_model','brier_equal','brier_home_only'].every(k=>Number.isFinite(e[k])&&e[k]>=0&&e[k]<=1) ||
      data.brier_score !== e.brier_model || !Array.isArray(data.calibration)) return 'Métricas prospectivas no verificadas';
    if (c.shadow_publication_errors || c.shadow_review_cases) return 'Pronósticos con publicación, horario o resultado pendientes de revisión';
  }
  for (const key of ['registered_games', 'with_final_result', 'recovered_games', 'prospective_frozen',
    'all_input_refs_and_result', 'result_errors', 'unverified_publications', 'fixture_changes']) {
    if (!Number.isInteger(data.counts[key]) || data.counts[key] < 0 ||
        (key !== 'registered_games' && data.counts[key] > data.counts.registered_games)) return 'Contadores del registro no válidos';
  }
  if (data.counts.unverified_publications || data.counts.fixture_changes) return 'Capturas con publicación u horario pendientes de revisión; validación pendiente';
  if (data.counts.result_errors) return 'Resultados pendientes de recuperar; validación pendiente';
  if (data.counts.input_read_errors) return 'Entradas del registro no legibles; validación pendiente';
  return data.phase === 'shadow_evaluation' ? 'Validación pendiente · seguimiento experimental' : 'Validación pendiente · acumulando historial';
}

export function modelStatusDetail(data) {
  const count = key => Number.isInteger(data?.counts?.[key]) ? data.counts[key] : '—';
  const general = `Victoria final con OT/SO · registros: ${count('registered_games')}; con resultado: ${count('with_final_result')}; ` +
    `capturas nuevas congeladas: ${count('prospective_frozen')}; siete referencias y resultado: ${count('all_input_refs_and_result')}. ` +
    'Calidad por variable pendiente. Brier: — · MAE: — · Calibración pendiente.';
  const goals = ' Goles finales por equipo y total con OT/SO: consultar su seguimiento independiente en Estado/Vigencia; Totales 4.5/5.5/6.5: candidato nhl-totals-final-context-5v5-v0.1 con seguimiento independiente en Estado/Vigencia; probabilidades visibles pendientes de validación.';
  if (data?.phase !== 'shadow_evaluation') return general + ` Capturas con entradas no legibles: ${count('input_read_errors')}.` + goals;
  const brier = Number.isFinite(data.brier_score) ? data.brier_score.toFixed(3) : '—';
  return `Victoria final con OT/SO · modelo base experimental; registrados: ${count('shadow_predictions')}; ` +
    `congelados: ${count('shadow_frozen')}; evaluados fuera de muestra: ${count('shadow_scored')}. ` +
    `Brier: ${brier} · MAE: no aplica a esta versión · Calibración: ${data.calibration === null ? 'pendiente' : 'diagnóstico disponible'}. ` +
    'Sin porteros, PP/PK, bajas ni alineaciones en el modelo base.' + ` Capturas con entradas no legibles: ${count('input_read_errors')}.` + goals;
}
