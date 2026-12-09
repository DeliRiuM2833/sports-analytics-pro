# Prueba de xG de PitchAPI (solo lectura)

La prueba usa la rama `futbol-bloque-2-prueba`. No actualiza la página, no guarda
datos del proveedor en el repositorio, no pide tarjeta y no activa una tarea diaria.
Si falta el secreto `PITCHAPI_KEY`, solo se ejecutan las pruebas con ejemplos locales
y el resumen deja claro que aún no se consultó la API.

Con la clave, verifica hasta tres finales recientes por cada una de las nueve
competiciones (máximo 37 consultas sin reintentos). Solo acepta xG de ambos equipos
en los dos tiempos reglamentarios. No rellena con cero ni mezcla prórroga o penales.
No se imprime la clave, no se pasa como argumento o URL, y no se siguen redirecciones.

Validar cobertura no significa que la integración esté activa: todavía hay que
contrastar clubes, fechas y partidos con el calendario actual antes de enlazar los
datos al Bloque 2. La prueba incompleta informa lo que falta por competición.

- [Plan gratis](https://pitchapi.dev/free-football-api).
- [Catálogo y partidos por competición](https://pitchapi.dev/docs/leagues).
- [Esquema de API](https://pitchapi.dev/openapi.json).

## Primera prueba con la clave

José confirmó que guardó el secreto. La comprobación vuelve a ejecutar el workflow en esta rama y deja solo el resumen de cobertura en Actions; no instala cambios en su vista previa.
