# Sports Analytics Pro

Plataforma de análisis deportivo. Reúne en una sola página la
jornada, el contexto y las estadísticas de cada partido para revisarlos con
calma antes de que empiece, con la hora de Caracas como referencia.

Es una herramienta de análisis personal: no es una casa de apuestas y no
recomienda apostar.

## Secciones

### NHL (`index.html` y `partido.html`)

- Jornada del día con horario, sede y estado de cada partido.
- Ficha del partido: descanso y carga (back-to-back, 3 en 4, 4 en 6),
  clasificación y distancia a playoffs, rendimiento local/visitante,
  últimos resultados, viajes y cambio de huso horario.
- Estadísticas avanzadas y equipos especiales (power play y penalty kill).
- Porteros: titulares proyectados o confirmados y sus métricas.
- Matchup táctico, alineaciones y bajas.
- Centro de decisiones: hoy se ve vacío a propósito, porque ningún modelo
  ha superado todavía su validación (ver «Proyecciones»).

### NBA (`nba.html` y `nba-partido.html`)

- Jornada del día y ficha del partido.
- Rendimiento de equipo: ritmo, eficiencia ofensiva y defensiva, eFG%,
  TS%, triples, tiros libres, pérdidas y rebotes, en temporada, últimos 10
  y últimos 5 partidos, con corte local/visitante.
- Contexto: descanso, back-to-back, viajes, forma, clasificación y bajas.
- Quintetos titulares, rotación y minutos, impacto con/sin cada jugador,
  zonas de tiro y estilos de juego (transición, pick-and-roll, aislamiento,
  poste).

### Fútbol (`futbol.html`)

- Jornada por competición y ficha del partido, con actualización diaria
  (no es un marcador en vivo).
- Contexto, alineaciones, forma de jugadores y porteros, cruce táctico y
  pronósticos experimentales.

### Tenis (`tenis.html`)

- Jornada de singles ATP y WTA con selector de rama, torneo,
  superficie (tabla propia; sin confirmar cuando el torneo no está en
  la tabla), ronda, hora Caracas, ranking top 150 y foto parcial con
  iniciales de respaldo.
- Ficha con comparativa de temporada (columna de lectura y «Cómo
  leerlo»), saque y resto por periodo y superficie, forma últimos 10,
  récord por superficie, rendimiento contra tipos de rival y
  carga/descanso aproximado, desde agregados derivados de
  TennisMyLife (atribución visible; WTA con rezago declarado y fecha
  real), más cruce de estilos «dónde puede hacer daño cada jugador»
  y enfrentamiento directo histórico (archivo de Jeff Sackmann,
  CC BY-NC-SA 4.0, más lo reciente de TennisMyLife; solo agregados
  derivados), más el modelo Elo general y por superficie en
  evaluación, con pronóstico capturado antes del partido y Brier
  contra la moneda y el favorito por ranking, sin recomendaciones.
  Ver `docs/tenis-contexto.md`, `docs/tenis-rendimiento.md`,
  `docs/tenis-cruce-cara-a-cara.md` y `docs/tenis-elo.md`.

### Registro de apuestas (`registro-apuestas.html`)

- Registro manual de apuestas con su resultado y el cálculo de ganancia
  neta y ROI. Es solo un cuaderno de seguimiento: no coloca apuestas.

MLB y NFL aparecen en el menú como «Próximamente»: todavía no
existen en la página.

## Proyecciones

Cada deporte tiene un bloque de proyecciones con modelos propios:

- **NHL:** probabilidad de ganador, goles, totales y props de jugadores
  (tiros, goles, asistencias y puntos), en varias versiones que conviven
  para poder compararlas, incluida una versión recalibrada del ganador.
- **NBA:** probabilidad de ganador, puntos por equipo y total, en una
  versión base (eficiencia y ritmo) y una versión nueva que además usa
  bajas, descanso y viaje.
- **Fútbol:** distribución de marcadores (1X2, totales, ambos marcan),
  todavía experimental.
- **Tenis:** probabilidad de victoria por Elo general y por
  superficie, en evaluación contra la moneda y el favorito por
  ranking.

Reglas de la casa para todos los modelos:

- Cada pronóstico se **captura antes del partido** y queda guardado tal
  cual; no se reescribe después de conocer el resultado.
- Cada versión se **evalúa contra referencias simples** (por ejemplo, el
  50/50 en ganador o el promedio de la liga en puntos) usando solo
  partidos posteriores a su captura.
- Mientras un modelo no le gane a su referencia de forma consistente,
  se muestra como **experimental / en validación** y el centro de
  decisiones permanece vacío. No hay recomendaciones de apuestas, cuotas
  «con valor» ni combinadas generadas por la página.

La documentación de cada modelo está en la carpeta `docs/`.

## Cómo se actualizan los datos

Los datos viven en la carpeta `data/` como archivos JSON y los publican
bots de **GitHub Actions** (carpeta `.github/workflows/`):

- Cada fuente tiene su propio flujo programado: calendario, estadísticas,
  alineaciones, quintetos, porteros, contexto y captura de pronósticos,
  entre otros.
- Cada archivo guarda su hora de actualización, y la página muestra la
  vigencia de los datos; si algo está vencido, lo dice en vez de
  disimularlo.
- Los bots solo publican datos. Los cambios de código pasan por pull
  request.

## Integración continua (CI)

Cada pull request hacia `main` corre la CI general
(`.github/workflows/ci.yml`):

- Tests de Python (`unittest`).
- Tests de Node (`node:test` y checks de vigencia).
- Checks de interfaz con Playwright (informativos).

Además, muchos flujos de datos corren sus propias pruebas antes de
publicar. Ningún cambio se fusiona a `main` sin revisar estos resultados.

## Versión de estilos y scripts (anti-caché)

Para que el teléfono no se quede con una copia vieja de un CSS o un JS
ya arreglado, cada referencia a `assets/` lleva la misma versión:
`?v=<hash>`, calculada del contenido de todos los estilos y scripts.
Si cambia cualquier asset, cambia la versión y el navegador descarga
todo de nuevo.

Al tocar algo de `assets/css/` o `assets/js/`, antes de subir el cambio
corre:

```bash
python3 scripts/stamp_asset_versions.py
```

y suma los archivos que actualice (las páginas y los imports entre
módulos) al mismo cambio. No edites ningún `?v=` a mano: si se olvida
sellar, el test `tests/test_asset_versions.py` hace fallar la CI y dice
qué correr. Los datos JSON no usan este mecanismo; la página ya los
pide sin caché.

## Cómo ver la página

Es una página estática: HTML, CSS y JavaScript sin paso de compilación,
que lee los JSON de `data/`. Para verla en local basta servir la carpeta
del repositorio con cualquier servidor estático, por ejemplo:

```bash
python3 -m http.server 8000
```

y abrir `http://localhost:8000/` en el navegador.

## Estructura del repositorio

- `index.html`, `partido.html`: NHL.
- `nba.html`, `nba-partido.html`: NBA.
- `futbol.html`: fútbol.
- `tenis.html`: tenis.
- `registro-apuestas.html`: registro manual de apuestas.
- `assets/`: estilos y JavaScript de la interfaz.
- `data/`: datos publicados por los bots, por deporte.
- `scripts/`: programas que descargan, calculan y publican los datos y
  los modelos.
- `tests/`: pruebas unitarias y checks de interfaz.
- `docs/`: documentación de modelos y fuentes de datos.
- `.github/workflows/`: bots de actualización y CI.
