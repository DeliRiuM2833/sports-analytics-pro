// Helpers puros del modelo Elo en evaluación (fase 4).
// Los datos vienen de data/tenis/elo.json, generados por
// scripts/update_tenis_elo.py: ratings derivados del archivo de Jeff
// Sackmann (CC BY-NC-SA 4.0) + TennisMyLife reciente, y el registro
// prospectivo de pronósticos capturados antes del partido. Sin
// recomendaciones hasta que le gane consistentemente a la referencia.
import { findPlayer } from './performance.mjs?v=b54354cc6a72';

export const MIN_MATCHES = 20;

// Rating de un jugador de la jornada ESPN, o null si no cruza.
export function findRating(players, espnName) {
  return findPlayer(players, espnName);
}

// Pronóstico capturado para un partido de la jornada, o null si el
// partido todavía no tiene captura prepartido (o no tuvo Elo
// suficiente para capturar).
export function findForecast(elo, tour, match) {
  if (!elo?.forecasts || !match) return null;
  const start = Math.floor(Date.parse(match.start) / 1000);
  return elo.forecasts[`${tour}:${match.id}:${start}`] || null;
}

export function eloLabel(rating, surface) {
  if (!rating) return 'sin datos guardados';
  if (rating.matches < MIN_MATCHES) {
    return `Elo ${Math.round(rating.elo)} con solo ${rating.matches} `
      + 'partidos en el historial: muestra insuficiente';
  }
  const surf = surface ? rating.surfaces?.[surface] : null;
  return `Elo ${Math.round(rating.elo)} (${rating.matches} partidos)`
    + (surf
      ? ` · en esta superficie ${Math.round(surf.elo)} `
        + `(${surf.matches} partidos)`
      : '');
}

// Lectura simple de la probabilidad capturada, sin recomendar nada.
export function forecastReading(forecast, aName, bName) {
  const [pa, pb] = forecast.p;
  const favorite = pa >= pb ? aName : bName;
  const top = Math.max(pa, pb);
  if (top < 0.55) {
    return 'El Elo lo ve parejo: ninguna de las dos rutas manda y '
      + 'el partido se decide por el día, no por el historial.';
  }
  if (top < 0.65) {
    return `El Elo inclina la balanza hacia ${favorite}, pero sin `
      + 'separarse: es favorito leve, no una sentencia.';
  }
  return `El Elo pone a ${favorite} claramente por delante por `
    + 'historial; aun así el modelo sigue en evaluación y no '
    + 'recomienda nada.';
}

// Resumen de evaluación contra las referencias, en lenguaje simple.
export function evaluationLabel(evaluation) {
  const overall = evaluation?.overall;
  if (!overall || !overall.n) {
    return 'Todavía sin partidos evaluados: el registro acaba de '
      + 'empezar y no hay muestra para juzgar el modelo.';
  }
  const parts = [
    `${overall.n} partidos evaluados en ${overall.days} días`,
    `Brier del modelo ${overall.model_brier.toFixed(4)} contra `
      + `${overall.coin_brier.toFixed(4)} de la moneda `
      + '(menor es mejor)',
  ];
  if (overall.ranking?.n) {
    parts.push(
      `en los ${overall.ranking.n} con ranking de ambos, `
      + `${overall.ranking.model_brier.toFixed(4)} contra `
      + `${overall.ranking.reference_brier.toFixed(4)} del favorito `
      + 'por ranking');
  }
  parts.push(overall.first_review
    ? 'ya alcanzó el primer corte de revisión (50 partidos y 10 días)'
    : 'aún no alcanza el primer corte de revisión '
      + '(50 partidos y 10 días)');
  return parts.join('; ') + '.';
}
