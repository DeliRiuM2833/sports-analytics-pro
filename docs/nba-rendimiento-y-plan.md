# NBA · Rendimiento de los equipos y siguientes etapas

El bloque 2 muestra Resumen, Tiro, Posesiones, Forma y Datos. Incluye temporada y últimos 10/5,
global o visitante/local. La comparación usa box scores finales del mismo torneo anteriores al
inicio del encuentro seleccionado. El filtro de sede se aplica antes de escoger la ventana.
Cuando la serie de partidos o un box score no es verificable, la ventana queda sin métricas, con su
cobertura expuesta. No se reemplazan partidos omitidos ni se rellenan con cero.

ESPN suministra estadísticas por equipo y encuentro. Se validan identidad, corte, marcador,
coherencia de tiros y duración, y se coteja el tamaño de la muestra frente al contexto.
La estimación simple de posesiones se promedia entre ambos equipos; no reproduce los ratings
oficiales de NBA Stats. Los porcentajes se obtienen de los totales agregados, no de promediar
porcentajes de cada partido. No se etiqueta el rendimiento observado como predicción.

La actualización de este bloque es independiente de la publicación de Contexto. Solo el job de
producción en main publica performance.json. No hay cambios a archivos, pantallas ni datos NHL.

## Etapas aprobadas, pendientes de implementación o validación

1. Cerrar Contexto: primera actualización programada confirmada y reporte oficial NBA con su
   hora de publicación. No tratar el reporte como confirmación de titulares.
2. Rendimiento: este cambio cubre el núcleo aprobado. Ajustes por calidad de rival y minutos
   competitivos requieren probar cobertura; conservar ambos cortes si se incorporan.
3. Rotaciones: titulares, bajas, sustitutos, unidades, rangos de minutos y comparaciones con/sin
   selector, con muestra de partidos, posesiones y minutos. No etiquetar el on/off como causal.
4. Matchup: tiro propio vs permitido por zona, transición, media cancha, jugadas y calidad
   esperada vs acierto real según cobertura comprobada; candidatos NBA Stats y PBP Stats.
5. Jugadores: minutos, rol, volumen y oportunidades, estadísticas individuales y combinaciones.
   Separar DNP de un cero real; mostrar muestras y no llamar probabilidad al histórico.
6. Modelo: ritmo, eficiencia y distribución conjunta para ganador, margen, totales y props.
   Registrar antes del inicio, comparar en partidos futuros contra baselines con MAE y Brier.
7. Decisiones: limitar recomendaciones a señales verificadas y datos suficientes; Sin jugada
   como salida normal. No integrar cuotas de casas.
