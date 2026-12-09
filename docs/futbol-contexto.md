# Fútbol: contexto y calendario (rama de prueba)

La entrada es `futbol.html`. La captura guardada usa ESPN para nueve competiciones: Premier, LaLiga, Serie A, Bundesliga, Ligue 1, Champions, Europa League, Conference League y MLS. No es un servicio de resultados en vivo, no se generan pronósticos ni se publican cambios a la rama principal.

## Validar una actualización

- En local: `python scripts/update_futbol_context.py`. Opcionalmente, `--date AAAA-MM-DD` fija la fecha en Caracas; `--pilot` limita la consulta a las tres competiciones iniciales.
- El proceso valida los nueve calendarios y tablas antes de sustituir la captura de forma atómica. Si falta una competición, conserva la captura anterior. Si faltan fechas aisladas, se indican en la ficha y en el resumen. No se guardan credenciales.
- En GitHub Actions, **Probar actualización de contexto fútbol** se ejecuta al cambiar componentes de fútbol en la rama `futbol-bloque-1-prueba`. Descarga a un archivo temporal, valida las nueve y deja un artefacto privado de siete días, sin permisos de escritura. No existe aún una tarea diaria que publique datos.

## Interpretación

Los últimos 5/10 y la forma de local o visitante solo usan finales previos de esa competición y muestran cuántos partidos hay. Descanso y carga usan los finales disponibles de las nueve competiciones, no un historial exhaustivo. Viajes siguen pendientes. La tabla muestra el estado al descargar, no una tabla histórica a la fecha de un partido pasado. Fase, sede, hora, global y escudos no se inventan cuando no están en la fuente.

## Pruebas locales

```
python -m unittest discover -s tests -p test_futbol_context.py
node --test tests/futbol_context.test.mjs
```
