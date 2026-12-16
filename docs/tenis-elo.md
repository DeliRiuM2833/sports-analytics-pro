# Tenis · modelo Elo en evaluación (fase 4)

Cuarta fase de la sección de tenis, según la maqueta aprobada por
Jesus el 2026-12-15. En el Resumen de la ficha, tras carga/descanso:
bloque «Pronóstico Elo · en evaluación» con la probabilidad capturada
antes del partido, su «Cómo leerlo», los ratings guardados de cada
jugador y el resumen de evaluación contra las referencias. **Sin
recomendaciones ni centro de decisiones activo** hasta que el modelo
le gane consistentemente a la referencia, como los demás modelos.

## El modelo (`tenis-elo-superficie-v1`)

- Elo propio general y por superficie (dura, arcilla, grama). Todo
  jugador parte en 1500; K = 32 en el general y en cada superficie.
- Semilla: archivo de Jeff Sackmann (espejo
  `Aneeshers/tennis-sackmann-archive`, snapshot de junio de 2026 con
  techo 2026-05-25) desde 2015, más lo reciente de TennisMyLife (año
  en curso y anterior + torneos en curso), que suma los partidos
  posteriores al techo del archivo. Duplicados entre fuentes se
  fusionan como en la fase 3. Licencia del archivo: **CC BY-NC-SA
  4.0** (atribución visible en la ficha y en Datos, uso no comercial,
  derivados con la misma licencia). En el repo público se guardan
  **solo agregados derivados** (ratings por jugador actual y el
  registro de pronósticos) en `data/tenis/elo.json`, nunca la base
  cruda.
- La fecha de cada partido es la de **inicio de su torneo** en ambas
  fuentes: el orden dentro de un torneo es aproximado (ronda y nº de
  partido desempatan). Los W/O se excluyen; RET/DEF cuentan con el
  ganador registrado.
- Probabilidad: rating efectivo = Elo general + w · (Elo de la
  superficie − Elo general), con w = n_superficie / (n_superficie +
  12); sin superficie confirmada se usa solo el Elo general y se
  declara en la ficha. p = 1 / (1 + 10^(−(efectivo_a − efectivo_b) /
  400)).
- Solo se captura un pronóstico si ambos jugadores cruzan por nombre
  con la jornada ESPN y tienen al menos **20 partidos** en el
  historial; si no, se declara sin cruce o sin Elo suficiente y no se
  inventa una probabilidad. La página nunca calcula una probabilidad
  al vuelo: solo muestra la capturada.

## Registro prospectivo y evaluación

- Cada pronóstico se captura **antes del partido** (margen de 15
  minutos, horizonte de 3 días desde la jornada ESPN guardada, que
  debe tener menos de 36 horas) y queda **inmutable** en el registro
  append-only de `data/tenis/elo.json`; su publicación en Git es la
  prueba de fecha, como en fútbol.
- Referencias simples capturadas al mismo tiempo: la **moneda**
  (50/50) y el **favorito por ranking** (p según raíz del ranking;
  sin ranking de uno de los dos, esa referencia no existe para ese
  partido y se evalúa en su propio subconjunto).
- Evaluación con **Brier** (menor es mejor), total y por rama, con
  partidos y días evaluados y primer corte de revisión a los 50
  partidos y 10 días, como el modelo de fútbol. Los retiros no
  entran en la evaluación.
- Actualizador: `scripts/update_tenis_elo.py` (workflow «Actualizar
  Elo de tenis en evaluación», diario más el lote de fondo del
  disparo externo tras el cara a cara; publica solo `elo.json` con
  reintento y nunca pisa un registro más nuevo).
