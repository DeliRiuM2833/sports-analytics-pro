# Modo ahorro de Actions hasta el 2027-01-01

El 2026-12-13 la cuenta llevaba 1.800 de 2.000 minutos mensuales de
Actions usados (90 %). Quedan unos 200 minutos hasta que el cupo se
renueva el 2027-01-01: unos 11 minutos al día. Al ritmo medio de
diciembre (unos 138 minutos al día) se agotarían en 1 o 2 días.

## Qué se pausa hasta enero (sin horario; sigue manual)

- Alineaciones prepartido de fútbol (corría cada 15 minutos)
- Todo el resto de fútbol: contexto, rendimiento, cruce táctico,
  jugadores/porteros y registro de pronósticos
- NBA: matchup táctico, con-sin, jugadores y rotación
- NHL: calendario suelto y reintento de cobertura

## Qué se mantiene, reducido

Horas UTC; Caracas es UTC-4.

- Estadísticas y contexto NHL: día por medio, 10:00 UTC
- Contexto NBA: día por medio, 20:43 UTC
- Rendimiento NBA: diario, 20:15 UTC
- Titulares NHL: diario, 22:07 UTC (antes cada 15 minutos)
- Quintetos NBA: diario, 22:08 UTC (antes cada 15 minutos)
- Captura modelo NBA v0.1: diario, 22:13 UTC
- Captura modelo NBA v0.2: diario, 22:18 UTC
- Captura ganador NHL recalibrado: diario, 22:27 UTC

Cuenta estimada: 7 trabajos al día de media. Si cada trabajo costara
solo el minuto mínimo redondeado serían unos 7 minutos al día; con
duraciones reales de los trabajos grandes (NHL diario, titulares,
contexto NBA) lo probable es 9-12 minutos al día, justo en el borde
de los 200 minutos para 18 días. No lanzar workflows manuales ni
abrir PRs innecesarios en este periodo: cada CI también gasta.

## Restaurar en enero

Descomentar los bloques `schedule:` pausados (quedan comentados en
cada archivo con su cron original) y devolver los cron reducidos a
sus valores anteriores, que están en el historial de este PR.
