# Modelo predictivo: alcance y primer diagnóstico

Se conservan los siete bloques. Título visible: «Modelo predictivo».
Pestañas: Resumen, Goles, Mercados, Jugadores, Escenarios y Fiabilidad.

La salida principal acordada es victoria final del local/visitante, incluida
prórroga y shootout. Se elimina la victoria reglamentaria de las salidas visibles.
Temporada regular y playoffs requieren identificación y evaluación separadas.
Goles de equipos y total: marcador final oficial NHL, incluyendo OT y el gol asignado al ganador del SO. No se suman lanzamientos de la tanda. El candidato de medias y MAE se documenta en modelo-goles-v01.md; probabilidades de totales y puck line siguen pendientes.
Los props requerirán su propia cobertura, definición y evaluación.

## Diagnóstico inicial de historial

Ejecutar manualmente «Revisar historial para Modelo predictivo NHL» desde Actions.
El checkout descarga el historial completo. El script examina hasta 1000 versiones
por archivo siguiendo el primer padre de main; se informa cualquier límite.
Las versiones no se confunden con partidos independientes. El límite puede
ampliarse manualmente, hasta 10000, si el tiempo de ejecución lo permite.

El artefacto `historial-modelo-nhl` incluye `report.json` y `summary.md`.
El informe distingue entradas publicadas antes del inicio, resultados finales
posteriores, datos ausentes, formatos no verificados y desajustes de identidad,
horarios o fechas. La precisión de las fechas de commit es de un segundo.
Las fechas Git/datos son evidencia temporal, no una prueba criptográfica.

La unión temporal por partido todavía no es un dataset validado: faltan calidad
por variable, definiciones y revisión de versiones. El informe no descarga datos
actuales para rellenar supuestos titulares o lesiones del pasado.

## Validación pendiente

No hay un modelo entrenado ni probabilidades publicadas por este diagnóstico.
Brier, MAE, calibración y confianza permanecen ausentes. La futura evaluación
usará cortes temporales, referencias sencillas y resultados fuera de muestra.
Los pesos, hiperparámetros y ajustes de calibración solo podrán usar el pasado
del tramo que se esté evaluando. Las frecuencias del bloque de jugadores
seguirán siendo descriptivas. No se han elegido los parámetros de la maqueta
como método definitivo.

## Conservación del sistema

Este paso añade un script, sus pruebas, un workflow manual y este documento.
No cambia datos de producción, UI, actualizaciones existentes, reintentos,
arranque o sincronización de Codespaces. El workflow solo tiene permiso de
lectura y guarda un artefacto diagnóstico. Todas las ejecuciones y pruebas
se hacen desde Actions.

Al activar salidas del modelo se incorporarán a Estado/Vigencia: disponibilidad
de entradas, fechas de corte y captura, versión, historial de predicciones,
resultado de validación y cobertura. El diagnóstico manual no se presenta en
la página como una validación aprobada o una estadística nueva.

Se conservan las discrepancias MoneyPuck/NHL, métricas ausentes y ceros reales,
consultas individuales con referencia por equipo y advertencias de porteros.
No se desarrolla el H2H pendiente ni se integran cuotas externas.
