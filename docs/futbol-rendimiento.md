# Rendimiento de equipos · rama de prueba

Abre Fútbol, selecciona un partido y entra en **Rendimiento de equipos**. Se muestra una comparación prepartido de goles reales, tiros totales, tiros a puerta, xG/xGA y xG/tiro si existe. Las ventanas son Temporada (solo cobertura guardada, no toda la temporada), últimos 10 o 5, y todos los partidos o local contra visitante. Las muestras se cuentan por fila. Solo se comparan partidos terminados y verificados antes de la hora de inicio; los totales que incluyen prórroga o penales se dejan fuera.

La prueba consulta fichas de ESPN para un subconjunto del calendario existente (priorizando los dos equipos del primer encuentro disponible de cada competición). La fuente devuelve los goles y tiros, pero no publicó xG en las fichas comprobadas. El guion no estima xG a partir de tiros ni consulta cuotas. La tabla no sustituye datos ausentes por cero.

Una futura fuente de xG debe validar cobertura por competición/temporada, los permisos de uso y la coincidencia exacta de cada partido y equipo. [Sportmonks documenta cobertura de xG en las nueve](https://docs.sportmonks.com/v3/tutorials-and-guides/tutorials/expected/coverage); no se contrató ni conectó. No hay publicación en la rama principal ni actualización automática de este bloque.

Generar una muestra: `python scripts/update_futbol_performance.py`.
Pruebas: `node --test tests/futbol_performance.test.mjs` y `python -m unittest discover -s tests -p test_futbol_performance.py`.
