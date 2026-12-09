# Rendimiento de equipos · fútbol

Bloque 2: temporada, últimos diez o cinco partidos y local/visitante. Muestra goles, tiros, tiros a puerta, xG/xGA y xG por tiro; cada fila indica su muestra. Si no hay datos suficientes se muestra —, nunca cero por omisión.

PitchAPI es la fuente del histórico y del xG. ESPN mantiene calendario/contexto y una muestra de respaldo claramente etiquetada. No se mezclan filas de fuentes distintas en un mismo cálculo. Las identificaciones de clubes se cotejan con competición, nombres verificados, local/visitante, hora y marcador final; el desglose por sede usa solo sedes verificadas.

GitHub Actions actualiza a las 07:07 de Caracas (11:07 UTC), después del calendario. Usa `PITCHAPI_KEY` solo en el paso de descarga. Conserva el histórico anterior si la descarga es parcial y solo puede publicar `data/futbol/history.json`.
