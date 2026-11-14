# Goles finales NHL v0.1: candidato de medias

Estado: experimental, pendiente de pruebas en Actions y validación predictiva.
El workflow manual «Preparar y probar modelo de goles NHL» tiene permiso de
lectura. Genera `modelo-goles-nhl` para revisión. No activa cifras en la página
ni agrega candidatos a registros de predicciones publicados o congelados.

## Salidas acordadas

- Media proyectada de goles finales del local.
- Media proyectada de goles finales del visitante.
- Media proyectada del total, igual a la suma de las dos anteriores.

Se usa el marcador final oficial NHL, incluyendo goles de OT y el gol asignado
al ganador del SO. El marcador ya contiene ese gol: no se vuelve a añadir.
No se suman los lanzamientos de la tanda. Esta definición es para goles de
equipos y total; no cambia la definición de las estadísticas individuales.
No se presenta una salida de victoria reglamentaria.

Primera versión: temporada regular, sedes no neutrales. El total esperado no
es un marcador exacto, ni la mediana, ni una probabilidad de superar una línea.
Puck line y probabilidades de totales necesitan un desarrollo posterior.

## Entradas y método

Se reutilizan los lectores, referencias Git y verificaciones de cobertura de
`build_model_candidate.py`. Para cada equipo se usan solo dos variables:

| Entrada | Definición |
| --- | --- |
| Matchup xG propio 5v5 | 0,5 × (xGF/60 del equipo + xGA/60 del rival), temporada, sin ajustes |
| Ventaja de descanso | Días completos de descanso del equipo menos los del rival |

El promedio cruzado es una variable explicativa, no la proyección de goles.
Se ajustan dos regresores de media Poisson con enlace log, uno para local y
otro para visitante. Estandarización solo con entrenamiento; L2 `alpha=1`,
intercepto, L-BFGS, máximo 1000 iteraciones y tolerancia 1e-8. Estos parámetros
se fijan antes de conocer los resultados fuera de muestra; no se optimizan
con la prueba. Se conservan las dependencias ya fijadas en requirements-model.

El uso de pérdida Poisson para ajustar medias no demuestra que los marcadores
sigan una distribución Poisson. No se construye una distribución conjunta ni
se supone independencia entre goles de ambos equipos. Los finales OT/SO y
la imposibilidad de empate requieren especial cuidado antes de generar
probabilidades. Brier y calibración de totales permanecen ausentes.

No se añaden Corsi, Fenwick, xGF%, xGD/60 o varias ventanas para repetir la
misma señal. No se incluyen todavía porteros, PP/PK, lesiones, alineaciones,
roles ni props. Su mera presencia en los bloques anteriores no demuestra
que este modelo los utilice.

## Datos y tiempo

Se conservan ceros reales, ausencias y discrepancias. Un caso no verificable
se documenta como pendiente; no se elimina del registro original ni se
completa con ceros. Deben coincidir identidad, fase, temporada, unidades,
totales, minutos e historial de equipo entre contexto y 5v5. Las variables
deben estar disponibles más de 90 segundos antes del inicio.

Las etiquetas son goles finales enteros no negativos, sin empate. Los
partidos identificados como OT/SO deben terminar con un gol de diferencia.
Un final sin descriptor conservado puede usar su marcador final verificado;
se informa como `unknown`, sin inventar el modo de resolución.

Para etiquetas recuperadas del calendario se conserva su commit verificado.
Para resultados consultados por API se busca la primera versión exacta del
resultado en el historial del registro y se usa como disponibilidad la más
tardía entre observación, documento y publicación Git. No se retrofecha al
momento del partido un marcador recuperado después. El escaneo admite hasta
1000 versiones del registro; si excede el límite falla de forma explícita.
La precisión Git es de segundos y no equivale a prueba criptográfica del push.

Los cortes son por jornada de Caracas y temporada. Cada ajuste usa jornadas
anteriores y etiquetas/entradas disponibles antes del primer inicio del día
objetivo menos 90 segundos. Las variables del objetivo se verifican en su
propio corte prepartido. No hay particiones aleatorias ni evaluación dentro
del entrenamiento. Se guardan modelos, IDs y hashes de entrenamiento por
corte. La simulación retrospectiva se distingue del seguimiento prospectivo.

## Referencias y MAE

En exactamente los mismos encuentros se comparan:

1. Medias proyectadas por los regresores de xG/descanso.
2. Media anterior de goles del local y del visitante; total medio anterior.
3. Mediana anterior de goles del local y del visitante; mediana del total.

Las dos referencias se calculan solo con el mismo entrenamiento disponible.
La media es una referencia para el objetivo de media; la mediana añade una
referencia específica para el error absoluto. La mediana del total se calcula
directamente y no se sustituye por la suma de medianas por equipo.

MAE = promedio de |goles proyectados − goles finales oficiales|, en goles.
Se informa para local, visitante, ambos equipos y total. Para ambos equipos
el denominador es 2 × partidos; para total es partidos. No se evalúa una media
como si fuera un marcador exacto redondeado. No se combinan estos MAE con
el Brier del clasificador de ganador.

Mínimo operativo para intentar el ajuste: 20 partidos, con goles positivos
en ambos lados del conjunto. No certifica muestra suficiente. Los agregados
permanecen `null` hasta 50 casos fuera de muestra y diez jornadas. Alcanzar
esos límites solo permite mostrar diagnósticos; no activa el modelo como
validado ni demuestra mejoras frente a las referencias.

## Incertidumbre, estado y conservación

No hay confianza, intervalos ni sensibilidad numérica a titulares/bajas.
Se informa extrapolación si una entrada sale del rango observado en el
entrenamiento. Ese aviso no equivale a un intervalo de incertidumbre.
No se recortan predicciones no finitas para producir una cifra aparente.

Goles continúa con «—» y definición OT/SO en la interfaz. Estado/Vigencia
incluye goles finales y MAE pendientes; las cifras del candidato quedan en
el artefacto. La incorporación del seguimiento de goles requerirá su propio
registro de predicciones prepartido, versiones y congelación. No se importan
después de iniciados candidatos de este diagnóstico como si fueran publicados.

Se conserva el seguimiento actual de victoria final, los cinco bloques
anteriores, todas las programaciones y reintentos, y Codespaces automático.
No se integran cuotas externas ni se desarrolla el H2H pendiente.

Referencias primarias:

- https://scikit-learn.org/1.6/modules/generated/sklearn.linear_model.PoissonRegressor.html
- https://scikit-learn.org/1.6/modules/model_evaluation.html#mean-absolute-error
- https://www.nhl.com/info/video-rulebook
- https://www.nhl.com/info/standings-info/tie-breaking-procedure
