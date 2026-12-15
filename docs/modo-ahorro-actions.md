# Horarios de actualizadores: del modo ahorro a frecuencias moderadas

El 2026-12-13 la cuenta alcanzó el límite de gasto de Actions con el
repo privado (1.800 de 2.000 minutos mensuales usados). El PR #42 puso
los actualizadores en modo ahorro: 12 pausados y 8 reducidos a una vez
al día o día por medio.

El 2026-12-14 el repo se hizo público, con lo que los minutos de
Actions en runners estándar son ilimitados. Aun así no se vuelve a las
frecuencias originales (583 corridas programadas al día), porque
congestionaban la cola compartida de concurrencia y muchos horarios ni
arrancaban. En su lugar se usan frecuencias moderadas, concentradas en
las ventanas donde hay partidos.

Horas UTC; Caracas es UTC-4 y el Este de EE. UU. es UTC-5 en invierno.
Los partidos NHL/NBA suelen empezar entre las 7:00 y las 10:30 p. m.
del Este (8:00 p. m. a 11:30 p. m. Caracas, 00:00 a 03:30 UTC).

## Frecuencias moderadas

- Titulares NHL y quintetos NBA: cada 15 minutos solo en ventana de
  partidos, 21:00 a 03:59 UTC (5:00 p. m. a 11:59 p. m. Caracas).
  Fuera de esa ventana no aportan frescura útil.
- Capturas de modelos NBA v0.1 y v0.2: 4 veces al día (17:13, 20:13,
  23:13 y 02:13 UTC; v0.2 cinco minutos después), para capturar antes
  de los partidos tempranos y tardíos sin correr cada media hora.
- Ganador NHL recalibrado: 4 veces en ventana de partidos (21:27,
  23:27, 01:27 y 03:27 UTC), desfasado del flujo en vivo.
- Contexto NBA: cada 4 horas (13:43, 17:43, 21:43 y 01:43 UTC).
  Rendimiento NBA: cada 4 horas, media hora después del contexto.
- NBA matchup, con-sin, jugadores y rotación: 3 veces al día
  (12:xx, 18:xx y 00:xx UTC, minutos escalonados).
- Tipos de jugada NBA (estilos): 3 veces al día (13:08, 19:08 y
  01:08 UTC), después del contexto NBA, del que toma la jornada;
  captura solo antes del salto de cada partido y publica
  data/nba/styles.json con reintentos.
- Estadísticas y contexto NHL: diario 10:00 UTC, tras la jornada.
  Calendario NHL: 3 veces al día. Reintento de cobertura NHL: 3 veces
  al día y solo descarga si la cobertura está incompleta.
- Fútbol: contexto y rendimiento diarios por la mañana UTC;
  alineaciones cada 30 minutos de 14:00 a 23:59 UTC (ventana de
  partidos europeos y americanos); cruce táctico, jugadores/porteros y
  pronósticos 3 veces al día.

Cuenta estimada: unas 132 corridas programadas al día, frente a las
583 originales. Si la frescura se queda corta en algún bloque, se sube
solo ese bloque; no hace falta volver al esquema completo.

## Historial

- PR #42 (2026-12-13): modo ahorro por límite de gasto en repo privado.
- Repo público (2026-12-14): minutos ilimitados; este cambio restaura
  los horarios a frecuencias moderadas y sostenibles.
