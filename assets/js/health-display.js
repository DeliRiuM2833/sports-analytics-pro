const coverageMessages=new Map([
  ["Estadísticas avanzadas",new Set(["Hay muestras incompletas","Hay ventanas sin cobertura completa","Muestra incompleta","Algún equipo aún no tiene muestra previa"])],
  ["Equipos especiales",new Set(["Hay ventanas PP/PK incompletas","Cobertura global PP/PK incompleta","Algún equipo aún no tiene muestra previa"])],
  ["Matchup táctico",new Set(["Hay muestras de matchup incompletas","Sin partidos previos para matchup","Faltan métricas nuevas o su cálculo 5v5 no coincide; puede ser una captura congelada anterior","Faltan métricas nuevas o su cálculo PP/PK no coincide; puede ser una captura congelada anterior"])],
  ["Alineaciones y bajas",new Set(["Hay equipos con fuentes incompletas"])],
  ["Titulares de porteros",new Set(["Hay fuentes que discrepan sobre el titular"])],
  ["Porteros",new Set(["SV% por peligro pendiente: falta verificar el detalle de disparos","Faltan apariciones, situaciones o contadores de porteros","Situaciones de porteros incompletas","Hay datos de porteros sin verificar"])]
]);
const monitoring=new Map([
  ["Centro de decisiones",new Set(["Centro de decisiones · validación pendiente","Centro de decisiones · comparación manual"])],
  ["Marcador base",new Set(["Marcador base · validación pendiente","Marcador base revisado · seguimiento continuo","Marcador base con casos para revisar"])],
  ["Marcador ampliado",new Set(["Seguimiento ampliado · validación pendiente","Seguimiento ampliado con casos para revisar"])],
  ["Props modeladas",new Set(["Seguimiento ampliado · validación pendiente","Seguimiento ampliado con casos para revisar"])],
  ["Escenarios del modelo",new Set(["Seguimiento ampliado · validación pendiente","Seguimiento ampliado con casos para revisar"])],
  ["Modelo predictivo",new Set(["Registro pendiente de activar","Validación pendiente · acumulando historial","Validación pendiente · seguimiento experimental"])],
  ["Proyección de goles",new Set(["Validación pendiente · seguimiento de goles"])],
  ["Totales de goles",new Set(["Validación pendiente · seguimiento de totales"])],
  ["Riesgo del modelo",new Set(["Contexto de riesgo · efectos pendientes de cuantificar"])]
]);
export function healthKind(section,issue){
  if(!issue)return "ok";
  if(coverageMessages.get(section)?.has(issue))return "partial";
  if(section==="Alineaciones y bajas"&&/^Fuentes por verificar \(\d+ avisos\)$/.test(issue))return "partial";
  if(section==="Rendimiento individual"&&/^Cobertura parcial: \d+ ventanas por situación y \d+ ventanas de uso; valores incompletos con —$/.test(issue))return "partial";
  if(monitoring.get(section)?.has(issue))return "monitor";
  // Unknown, stale, invalid and inconsistent states remain actionable.
  return "review";
}
export const healthLabels={
  review:"Requieren revisión",
  partial:"Cobertura parcial",
  monitor:"Validación y seguimiento",
  ok:"Datos vigentes"
};
export const healthGroupNotes={
  partial:"Los datos disponibles siguen visibles. Un guion indica que no hay muestra verificable.",
  monitor:"El registro está en seguimiento. Esto no equivale a un fallo de actualización ni a una validación."
};
