# Tenis · cruce de estilos y cara a cara (fase 3)

Tercera fase de la sección de tenis, según la maqueta aprobada por
Jesus el 2026-12-15 (con el bloque «Cruce de estilos: dónde puede
hacer daño cada jugador» que pidió agregar). En el Resumen de la
ficha, tras el «Cómo leerlo» general y antes de carga/descanso:
tarjetas «Dónde puede dañar cada uno», tabla arma vs debilidad con
columna de lectura, enfrentamiento directo (serie total y por
superficie, últimos 3 cruces con fecha, torneo, ronda y marcador) y
«Cómo leerlo · cruce de estilos» incorporando el cara a cara como
contexto. El modelo Elo en evaluación (fase 4) sigue como próximo
bloque declarado.

## Fuentes y licencias

- **Cruce de estilos**: se calcula en la página desde los agregados
  de temporada de `performance.json` (fase 2, TennisMyLife). No hay
  fuente nueva: resto contra 2do saque rival vs protección del 2do
  saque, saque gratis (ases, % con el primero, hold) vs resto contra
  el primero, presión en break points, peloteo largo (sets
  decisivos), tiebreaks, remontar y cerrar tras el primer set.
- **Cara a cara**: historia desde el archivo de Jeff Sackmann
  (espejo `Aneeshers/tennis-sackmann-archive`, snapshot de junio de
  2026 con techo 2026-05-25) más lo reciente de TennisMyLife (año en
  curso y anterior + torneos en curso, como la fase 2), que suma los
  cruces posteriores al techo del archivo. Licencia del archivo:
  **CC BY-NC-SA 4.0** (atribución visible en la ficha y en Datos, uso
  no comercial, derivados con la misma licencia). En el repo público
  se guardan **solo agregados derivados por pareja** en
  `data/tenis/matchup-{atp,wta}.json` (~2 MB por rama), nunca la base cruda.

## Qué se guarda

Solo parejas donde ambos jugadores aparecen en TennisMyLife en la
temporada en curso o la anterior (jugadores actuales; primera
captura 2026-12-15: ATP 576 jugadores / 9.303 parejas / 17.276
cruces, WTA 452 / 10.049 / 17.778). El archivo se lee desde 2005:
un cruce anterior no aparece y la página lo declara. Por pareja:
serie total, serie por superficie (dura/arcilla/grama) y últimos 3
cruces. Los W/O se excluyen; RET/DEF cuentan con marcador parcial.

Archivo y TennisMyLife fechan el mismo torneo con días y nombres
distintos («Monte Carlo» vs «Monte Carlo Masters»): además del
dedupe por (torneo, nº de partido, ganador, perdedor), mismo
ganador, perdedor, marcador y ronda dentro de 21 días se fusiona
como un solo cruce.

## Advertencias honestas

- **Fecha aproximada**: cada cruce se fecha con el inicio de su
  torneo, no con el día jugado; la página lo declara.
- **Techo del archivo y rezago WTA**: el panel «Estado de los datos
  · Tenis» muestra por rama la fecha del archivo Sackmann y la de lo
  reciente (WTA puede venir semanas atrás); nunca se presenta fresco
  lo que no lo es.
- **Cruce por nombre**: la jornada es de ESPN y no hay id común. Se
  cruza por nombre normalizado con respaldo por conjunto de tokens
  único. Sin cruce: «sin datos guardados»; ambos conocidos sin
  cruces: «sin cruces guardados», que sería su primer enfrentamiento
  en el historial guardado. Nunca se inventa un historial.
- **El cara a cara no manda**: con pocos partidos en la superficie
  del partido (menos de 6), el «Cómo leerlo · cruce de estilos» lo
  dice de frente y pesa el cruce de estilos.

## Actualización

`scripts/update_tenis_matchup.py` genera la captura (descarga el
archivo 2005→año en curso de ambas ramas; tarda ~1 minuto);
`--verify` la valida sin red. La publicación sigue el patrón de las
fases anteriores (`scripts/publish_tenis_matchup.sh`: solo `main`,
reintento ×3, nunca pisa una captura más nueva, verify antes de
publicar). El workflow de Actions (`update-tenis-matchup.yml`,
nombre visible «Actualizar cara a cara de tenis», diario ~10:47 UTC)
se crea por la web de GitHub porque el conector no puede escribir
`.github/workflows/*`; entra al disparo externo solo tras el OK de
fusión de Jesus.

La página carga `matchup-{atp,wta}.json` con `no-store` y degrada honesto si
falla: la jornada y el resto de bloques siguen y el cara a cara
declara «sin datos guardados».
