# Cruce táctico (prueba privada)

- [PitchAPI, estadísticas por partido](https://pitchapi.dev/docs/matches): xG de juego abierto y balón parado, córners y amarillas.
- [PitchAPI, métricas](https://pitchapi.dev/docs/metrics): PPDA, validado contra sus dos componentes. Es presión medida, no prueba de una salida eficaz.
- [PitchAPI, tiros](https://pitchapi.dev/docs/shots): xG de contragolpes según la clasificación del proveedor, y tiros de juego abierto desde carriles exteriores. No mide todos los desbordes.
- Se usan únicamente finales de 90 minutos ya verificados, anteriores al partido que se consulta. Los datos pueden faltar por variable. La captura de prueba prioriza las ventanas reales de cinco partidos anteriores por cada equipo de los próximos cruces (siete días); después amplía a diez si quedan consultas. No sustituye un partido sin datos por uno más antiguo y no afirma que tenga la temporada completa. Solo muestra una lectura con un mínimo de tres comparables de cada equipo.
- Cara a cara: resultados anteriores en la misma competición. No se usa para predecir.
- La prueba no publica datos, no programa actualizaciones ni cambia otras secciones. Árbitro prepartido aún no conectado. No se deducen estilos ni picks de las muestras incompletas.
