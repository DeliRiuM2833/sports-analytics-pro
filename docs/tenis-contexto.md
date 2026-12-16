# Tenis · jornada y contexto (fase 1)

Primera fase de la sección de tenis, según la maqueta aprobada por
Jesus el 2026-12-15. Este bloque trae la jornada de singles ATP/WTA.
La forma, la superficie y el saque/resto llegaron en la fase 2 (ver
`docs/tenis-rendimiento.md`); cruce de estilos, enfrentamiento
directo en la fase 3 y el modelo Elo en evaluación en la fase 4,
cada uno con su OK antes de fusionar.

## Fuente

ESPN sin clave (la misma vía no oficial que ya usa el repo):

- `site.api.espn.com/apis/site/v2/sports/tennis/{atp|wta}/scoreboard`
  para el torneo en curso y las tres semanas siguientes. Los cuadros
  futuros sin sortear vienen rellenos de competidores `TBD` y se
  excluyen: no son partidos de la jornada. Dobles también se excluye
  en esta fase y queda contado en `coverage`.
- `.../rankings` para el ranking top 150, cruzado por id ESPN. La
  fuente no trae fecha del ranking: la página declara la hora de
  captura. Fuera del top 150 se muestra «sin ranking en la captura».
  La siembra (`curatedRank`) no es el ranking y se muestra aparte.

## Superficie

ESPN no la trae. Sale de una tabla propia torneo → superficie en
`scripts/update_tenis_context.py` (grandes, Masters/WTA 1000,
finales y torneos menores verificados uno a uno, como el Open BLS
de Limoges WTA 125: dura bajo techo según la ficha oficial WTA,
verificado el 2026-12-16). Torneo desconocido = «superficie sin
confirmar», nunca adivinada.

## Foto del jugador

Confirmado en la construcción (2026-12-15): el scoreboard no trae
foto; el payload de rankings trae `headshot` solo para parte del
top 150 (50/150 ATP y 31/150 WTA en la sonda). Se guarda solo si
cumple el patrón `a.espncdn.com/i/headshots/tennis/players/full/…`;
sin foto, la página muestra iniciales, como el respaldo de NBA/NHL.

## Actualización

`scripts/update_tenis_context.py` genera `data/tenis/context.json`
con `updated_at`; `--verify` valida una captura sin consultar la
fuente. La publicación sigue el patrón de fútbol
(`scripts/publish_tenis_context.sh`: solo `main`, reintento ante
choques, nunca pisa una captura más nueva). El workflow de Actions
(`update-tenis-context.yml`, nombre visible «Actualizar jornada y
contexto de tenis») se crea por la web de GitHub porque el conector
no puede escribir `.github/workflows/*`; entra al disparo externo
solo tras el OK de fusión de Jesus.

La frescura en la página es por edad (fresco ≤30 h, con rezago
≤72 h, viejo después), como en fútbol. En temporada baja una rama
puede quedar sin partidos definidos: se declara, no parece rota.
