# NBA — Contexto del partido

Implementación del primer bloque siguiendo `nba-bloque-1-contexto.html` y la ampliación aprobada de 3 partidos en 4 días / 4 en 6.

## Pantallas

- Inicio NHL: el botón NBA abre `nba.html`.
- Jornada NBA: tarjetas, horario Caracas, estado, seguimiento local y estado de fuentes.
- `nba-partido.html?id=...`: Resumen, Calendario y viajes, Forma y clasificación, Disponibilidad.
- Títulos visibles sin numeración de bloque. Los siete bloques NBA se mantienen; este cambio implementa el primero.

## Fuentes y cálculo

ESPN: jornada, listado de 30 equipos, calendarios de temporada por equipo, clasificación y avisos actuales de lesiones. Son feeds del proveedor, no una API con contrato garantizado. El calendario NBA CDN no respondió de forma utilizable en la prueba; no se declara conectado.

Los calendarios de los 30 equipos se descargan y normalizan, comprobando equipo, temporada y competición. Se unen por ID; la jornada se filtra por el día en Caracas. La forma usa resultados finales de la competición del encuentro y anteriores a su inicio. El resultado del encuentro analizado y los posteriores se excluyen aunque ya estén disponibles al descargar. El récord positivo de cada rival se reconstruye antes de aquel partido, no desde la clasificación actual.

Las ventanas Temporada / Últimos 10 / Últimos 5 muestran su muestra real. Porcentaje con cero partidos: `—`. Un partido pospuesto/cancelado no cuenta como carga jugada. Partidos anteriores sin finalizar: carga/descanso `—` con aviso. No se infiere la motivación deportiva desde un récord.

La clasificación es una fotografía actual de ESPN. Su posición publicada y récord no se ofrecen como clasificación histórica prepartido; no cambian con la ventana. En playoffs la forma corresponde a playoffs y la clasificación se identifica como de temporada.

Descanso y carga se calculan usando el día civil de la sede actual para ambos equipos. Carga 7/14: intervalos previos que excluyen hoy. 3 en 4: hoy + los 3 días anteriores. 4 en 6: hoy + los 5 anteriores. También se muestra el número de partidos dentro de ambas ventanas. Los viajes se estiman entre sedes consecutivas; no son itinerarios aéreos. La diferencia horaria usa las zonas IANA de las ciudades y el offset en la fecha del encuentro, incluido horario de verano. Ciudad desconocida: desplazamiento horario `—`, recuento por Caracas explícitamente señalado.

Disponibilidad es un resumen provisional de ESPN con fechas de cada aviso. Una lista vacía/ausente no confirma plantilla completa disponible. Los avisos actuales no reconstruyen las lesiones históricas antes de encuentros ya iniciados. El reporte oficial NBA, quintetos y límites de minutos siguen pendientes del bloque de rotaciones; aparecen como pendientes en Estado de los datos.

## Actualización y publicación

Workflow: **Actualizar y probar NBA - Contexto**. Manual y cada dos horas (minuto 43 UTC). Descarga con reintentos y un máximo de cuatro consultas concurrentes. Sin paquetes Python adicionales para la descarga.

`data/nba/context.json`: última fotografía válida. `data/nba/status.json`: último intento. Se comprueba la respuesta antes de sustituir el contexto y se escribe atómicamente. Un fallo del calendario conserva el contexto anterior y registra el fallo. Una fuente secundaria fallida se muestra como `—` y con su estado de error, sin actualizar falsamente esa fuente. Avisos oficiales pendientes no equivalen a error de descarga.

La publicación comparte la exclusión de workflows que escriben a main. Solo se publica el contexto nuevo tras superar las pruebas de datos e interfaz. En un fallo de descarga puede publicarse el estado del intento fallido. La sincronización del servidor del puerto 8001 incluye `data/nhl` y `data/nba`, sin leer carpetas de otros deportes y manteniendo la revisión automática de la página.

El estado del sistema NBA muestra fuente, fecha, cobertura, fallos y reporte oficial pendiente. Datos de otra fecha o de más de cuatro horas generan aviso. Marcadores guardados cada dos horas no son un servicio en vivo.

## Validación

```bash
python -m unittest discover -s tests -p test_nba_context.py -v
python -m unittest discover -s tests -p test_nba_sync.py -v
python scripts/update_nba_context.py
python scripts/update_nba_context.py --validate data/nba/context.json
```

El workflow también prueba la jornada descargada y la interfaz en 390, 768 y 1280 px: pestañas, selección de equipo/ventana, seguimiento tras recargar, datos ausentes y desbordamiento. Guarda capturas e informe como `nba-contexto-pruebas`. La integración solo se da por validada en GitHub tras su ejecución verde.

## Ampliaciones restantes — conservar para los siguientes bloques

1. Equipos: puntos anotados/recibidos, FGM/FGA, 3PM/3PA, FTM/FTA propios y permitidos; separar volumen y eficiencia.
2. Rotaciones: últimos 10, selector con/sin cualquier jugador, minutos y posesiones de ambas muestras; no atribuir causalidad aislada al on/off.
3. Matchup: pintura fuera del área restringida, media distancia, triples de esquina y por encima del arco; definiciones idénticas a favor y permitidas.
4. Jugadores/props: STL/BLK/PF, OREB/DREB, P+R, P+A, R+A además de PRA, líneas ampliadas y personalizadas; coma/punto, enteras/medias e igualdad separada. Ausencias no cuentan como cero.
5. Modelo: totales por equipo coherentes con ganador/margen/total, MAE individual y calibración/Brier de eventos sobre líneas comparados con referencias simples.
6. Avanzado sujeto a cobertura: drives, catch-and-shoot, pull-up, toques/tiempo de posesión, asistencias potenciales y oportunidades de rebote; verificar transición/PnR/aislamiento/poste y ventanas antes de prometerlas.
7. Centro de decisiones: respetar su maqueta aprobada y separar probabilidad, histórico y valor de mercado.

Registrar toda fuente nueva en Estado de los datos, evitar duplicaciones y señales correlacionadas, mantener los siete bloques y validar las descargas desde Actions.
