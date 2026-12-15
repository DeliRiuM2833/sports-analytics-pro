# Fútbol: contexto y calendario 

La entrada es `futbol.html`. La captura guardada usa ESPN para nueve competiciones: Premier, LaLiga, Serie A, Bundesliga, Ligue 1, Champions, Europa League, Conference League y MLS. No es un servicio de resultados en vivo, no se generan pronósticos ni afecta las actualizaciones de NHL o NBA.

## Validar una actualización

- En local: `python scripts/update_futbol_context.py`. Opcionalmente, `--date AAAA-MM-DD` fija la fecha en Caracas; `--pilot` limita la consulta a las tres competiciones iniciales.
- El proceso valida los nueve calendarios y tablas antes de sustituir la captura de forma atómica. Si falta una competición, conserva la captura anterior. Si faltan fechas aisladas, se indican en la ficha y en el resumen. No se guardan credenciales.
- En GitHub Actions, **Probar actualización de contexto fútbol** se ejecuta al cambiar componentes de fútbol en la rama `futbol-bloque-1-prueba`. Descarga a un archivo temporal, valida las nueve y deja un artefacto privado de siete días, sin permisos de escritura. En la rama principal, **Actualizar calendario y contexto de fútbol** corre a las 06:17 de Caracas y al incorporarse su configuración. Solo publica `data/futbol/context.json` si pasan las comprobaciones. Si una descarga queda incompleta, conserva la captura anterior. Si se publica otra actualización de fútbol mientras corre, no la sobrescribe. En Codespaces el servidor de vista previa lee ese archivo de `main` junto con los archivos deportivos ya sincronizados. Los datos nuevos se muestran al volver a abrir Fútbol.

## Interpretación

Los últimos 5/10 y la forma de local o visitante solo usan finales previos de esa competición y muestran cuántos partidos hay; cada resultado de la forma lleva su marcador (goles del equipo primero), el rival, si fue de local, visitante o en sede neutral y la fecha. Descanso y carga usan los finales disponibles de las nueve competiciones, no un historial exhaustivo. Viajes siguen pendientes. La tabla muestra el estado al descargar, no una tabla histórica a la fecha de un partido pasado, con partidos jugados, ganados, empatados, perdidos, goles a favor, goles en contra, diferencia de goles y puntos tomados de la clasificación de ESPN (que nombra los empates `ties` y los goles `pointsFor`/`pointsAgainst`); si una captura anterior o una competición no trae algún campo, se muestra «—» hasta la próxima actualización. Fase, sede, hora, global y escudos no se inventan cuando no están en la fuente.

## Pruebas locales

```
python -m unittest discover -s tests -p test_futbol_context.py
node --test tests/futbol_context.test.mjs
```

Para cubrir jornadas UEFA que no figuren en el índice de ESPN se consultan las fechas oficiales de la fase de liga 2026/27: [Champions](https://www.uefa.com/uefachampionsleague/news/02a6-20d57cfcd03e-407c22a7f465-1000--2026-27-champions-league-teams-dates-draws-format-final-/), [Europa](https://www.uefa.com/uefaeuropaleague/news/02a6-20d57d095740-e1e0b3de85df-1000--2026-27-europa-league-teams-dates-draws-format-final/) y [Conference](https://www.uefa.com/uefaconferenceleague/news/02a6-20d57d15f093-a90cf54c928f-1000--2026-27-conference-league-teams-dates-draws-final/). Solo se guardan partidos efectivamente devueltos por la fuente. En otras fases se usa el calendario del proveedor. Los escudos de la primera captura se incluyen localmente cuando estuvieron disponibles; al incorporarse otros equipos se usa la imagen de la fuente, con iniciales si no carga.
