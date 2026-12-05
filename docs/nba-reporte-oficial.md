# NBA · Disponibilidad oficial

El workflow de contexto consulta NBA.com y verifica los reportes PDF enlazados por la liga.
Para cada juego utiliza fecha de Nueva York, cruce visitante/local y el PDF más cercano que
pueda verificar antes del inicio y antes de la hora de consulta. El encabezado del boletín debe
coincidir con su hora publicada. No se usan boletines posteriores al inicio.

La ficha indica fuente, hora de publicación en Caracas y estados de disponibilidad. Distingue
jugadores reportados, reporte explícitamente vacío, equipo sin enviar el reporte y dato imposible
de verificar. No deduce disponibilidad de una fila ausente. Los avisos ESPN se muestran aparte
cuando falta el reporte oficial y no se presentan como confirmaciones prepartido. Los quintetos,
roles y minutos previstos son del bloque 3. El panel de salud indica cuántos equipos tienen estado
verificado. El fallo de consulta oficial no interrumpe el calendario ni sus demás fuentes.

La automatización conserva la cadencia del bloque 1. El enlace al PDF permite ver el boletín
completo, que la NBA puede actualizar con mayor frecuencia.
