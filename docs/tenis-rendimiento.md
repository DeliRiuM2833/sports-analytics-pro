# Tenis · forma, superficie y saque/resto (fase 2)

Segunda fase de la sección de tenis, según la maqueta aprobada por
Jesus el 2026-12-15. La ficha suma la comparativa de temporada con
columna de lectura y «Cómo leerlo», saque y resto por periodo, forma
últimos 10, récord por superficie, rendimiento contra tipos de rival
y carga/descanso aproximado. Cruce de estilos y enfrentamiento
directo (fase 3) y modelo Elo en evaluación (fase 4) siguen como
próximos bloques declarados.

## Fuente y licencia

TennisMyLife (`stats.tennismylife.org`), sin clave. Del manifiesto
`/api/data-files` se toman, por rama, el año en curso y el anterior
más el archivo de torneos en curso (ATP: `{año}.csv` +
`ongoing_tourneys.csv`; WTA: `{año}_wta.csv` +
`wta_ongoing_tourneys.csv`). La licencia es de uso personal no
comercial con atribución visible: en el repo público se guardan
**solo agregados derivados por jugador** en
`data/tenis/performance.json`, nunca la base cruda. La atribución se
muestra en la ficha y en la pestaña Datos.

## Qué se calcula

Por jugador (todos los que jugaron en la temporada en curso o la
anterior; la captura queda en ~1,5 MB):

- Forma últimos 10: torneo, superficie, ronda, rival, marcador desde
  su perspectiva, V/D y minutos.
- Récord de temporada y por superficie (dura/arcilla/grama).
- Saque y resto en tres periodos —temporada, últimos 10 y superficie
  del partido en temporada— con muestra de partidos: % primer saque,
  % ganados con 1er/2do saque, % puntos de saque/resto ganados,
  juegos de saque ganados (hold) y de resto ganados (break), ases y
  dobles faltas por partido, break points salvados/convertidos y
  resto contra 1er/2do saque rival.
- Contra tipos de rival (temporada): top 10, zurdos, tiebreaks, set
  decisivo, remontar tras perder el primer set y cerrar tras ganarlo.
- Carga/descanso aproximado: días desde el último torneo, partidos y
  minutos de los últimos 14 días.

Limpieza: duplicados entre archivos se fusionan por
(torneo, nº de partido, ganador, perdedor) quedándose con la fila
más completa; los W/O se excluyen de todo; RET/DEF cuentan en forma
y récord pero sus estadísticas solo si vienen pobladas y coherentes;
una fila con quiebres imposibles (`bpFaced - bpSaved > SvGms`) se
descarta solo para hold/break de ese partido.

## Advertencias honestas

- **Fecha aproximada**: la fuente fecha cada partido con el inicio de
  su torneo, no con el día jugado. Forma, carga y descanso son
  aproximados y la página lo declara; `source_through` es el inicio
  del último torneo con partidos.
- **Rezago WTA**: el archivo WTA puede venir semanas atrás (en la
  primera captura, 2026-12-15: ATP hasta el 13-dic, WTA hasta el
  22-nov). La página muestra la fecha real por rama en el panel
  «Estado de los datos · Tenis» y en Datos; nunca lo presenta fresco.
- **Cruce por nombre**: la jornada es de ESPN y no hay id común. Se
  cruza por nombre normalizado (sin acentos) con respaldo por
  conjunto de tokens único (ESPN «Zhang Shuai» vs fuente «Shuai
  Zhang»). Sin cruce único: «sin datos guardados», nunca inventado.
  Torneos menores pueden no estar en la fuente.
- **Superficie sin confirmar**: si el torneo no está en la tabla
  propia, el periodo «en la superficie del partido» se declara no
  disponible en vez de adivinar la superficie.
- **Temporada**: es el año en curso al generar la captura; a principios
  de enero la muestra de temporada será corta y los últimos 10
  mezclan el cierre del año anterior. Si el archivo del año nuevo aún
  no existe en el manifiesto, la actualización falla y se conserva la
  captura anterior con sus fechas reales.

## Actualización

`scripts/update_tenis_performance.py` genera la captura;
`--verify` la valida sin red. La publicación sigue el patrón de
contexto (`scripts/publish_tenis_performance.sh`: solo `main`,
reintento ×3 ante choques, nunca pisa una captura más nueva, verify
antes de publicar). El workflow de Actions
(`update-tenis-performance.yml`, nombre visible «Actualizar forma y
saque/resto de tenis», diario ~10:37 UTC) se crea por la web de
GitHub porque el conector no puede escribir `.github/workflows/*`;
entra al disparo externo solo tras el OK de fusión de Jesus.

La página carga `performance.json` con `no-store` y degrada honesto
si falla: la jornada sigue y los bloques declaran «sin datos
guardados». La frescura de este bloque es por fecha del último torneo
con datos (fresco ≤7 días, con rezago ≤45, viejo después).
