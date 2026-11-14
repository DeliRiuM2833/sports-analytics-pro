# Modelo base NHL v0.1: victoria final

Estado: candidato experimental, pendiente de validación. No se activa en la
página ni se conecta a apuestas. Se mantienen las seis pestañas de la maqueta
y la estructura general de siete bloques para la implementación posterior.

## Resultado y alcance

Se estima P(victoria final del local), incluida prórroga y shootout. La etiqueta
es 1 cuando el marcador oficial final del local supera al visitante, y 0 en el
caso contrario. P(victoria final del visitante) = 1 − P(local). No se ofrece
victoria reglamentaria. La etiqueta incluye la resolución OT/SO directamente;
no se introduce un reparto hipotético 55/45 para los empates.

Esta primera versión cubre temporada regular y sedes no neutrales. Los playoffs
requieren otro alcance y evaluación. No incluye todavía porteros, PP/PK,
alineaciones, bajas ni jugadores. Esos componentes no se dan por incorporados
porque existan en la página.

## Variables

| Variable | Definición | Origen |
| --- | --- | --- |
| Índice neto de matchup xG | 0,5 × (xGF/60 local + xGA/60 visitante − xGF/60 visitante − xGA/60 local) | MoneyPuck, 5v5 sin ajustes, temporada previa al encuentro |
| Diferencia de descanso | Días completos de descanso del local menos visitante | Contexto del calendario NHL guardado antes del partido |

El índice de xG es una variable del clasificador: no es una proyección de goles.
Su fórmula es una decisión inicial documentada, pendiente de comparación.
No se añaden xGF%, xGD/60, Corsi, Fenwick, ritmo o ventanas 5/10 como nuevas
entradas de este modelo para repetir señales relacionadas.

La cobertura, los IDs de la muestra, minutos, unidad y tasas frente a totales
se comprueban en cada caso. Los ceros reales son válidos. Los campos ausentes
no se completan con cero. Cada caso no verificable queda en la lista de
pendientes del dataset; se conservan íntegros los registros originales.

## Método

Regresión logística con penalización L2 de pendientes, C=1, intercepto libre,
solver L-BFGS, tolerancia 1e-8 y máximo 1000 iteraciones. Equivale a minimizar
la suma de pérdidas logísticas más 0,5 × suma de cuadrados de las pendientes
en la parametrización de esta versión. Los coeficientes se estiman de los
datos; no se asignan porcentajes de importancia a los bloques.

Las dos variables se estandarizan con media y desviación de entrenamiento.
Una variable constante usa escala 1 y se identifica como constante. Se
registran coeficientes, intercepto, configuración, versión del motor, numpy,
scipy, juegos de entrenamiento y hash de los datos y referencias utilizados.
Se fija scikit-learn 1.6.1 en el workflow.

Se exige un mínimo operativo de 20 partidos de entrenamiento y ambas clases
de resultado para intentar el ajuste. No significa que 20 partidos basten
para confiar en el modelo. C=1 y estos umbrales se fijan antes de observar el
rendimiento; no se han optimizado con los resultados evaluados.

## Disponibilidad temporal y comparación

Las variables se leen de sus commits originales y se verifica su SHA-256,
equipos, horario, fase, fecha y corte. No se descargan xG actuales para
reemplazar las versiones históricas. Las fechas de Git son evidencia temporal
con precisión de segundos, no una prueba criptográfica de publicación.

La evaluación se organiza por jornada de Caracas y temporada. El ajuste de
cada jornada usa únicamente partidos de jornadas anteriores cuyas entradas
y etiquetas estaban registradas antes del primer inicio del día menos 90
segundos. La hora de consulta tardía de un resultado se conserva: no se
presupone que el sistema lo conociera antes por haber ocurrido ya el partido.
Las variables de los objetivos se comprueban en su propio corte prepartido.

Se comparan tres estimaciones en los mismos encuentros fuera de muestra:

- Modelo con matchup xG y descanso.
- Referencia constante 50/50, sin información deportiva.
- Referencia de solo localía: ajuste logístico de una constante, L2 y C=1,
  entrenado con el mismo pasado disponible. No es la frecuencia de un prop.

No se mezclan métricas de entrenamiento con validación. Las simulaciones
históricas se identifican como retrospectivas y no como pronósticos publicados
antes de esos partidos. Los candidatos actuales solo se generan para juegos
vigentes que aún no empezaron y con más de 90 segundos de margen.

## Métricas, calibración e incertidumbre

Brier binario = promedio de (P(local) − resultado local)², una observación por
partido, escala 0–1. No se suman por duplicado local y visitante. Se retienen
como `null` los agregados hasta reunir 50 partidos fuera de muestra y diez
jornadas. Estos son límites operativos para mostrar un diagnóstico, no una
certificación de fiabilidad; incluso al alcanzarlos hace falta revisión.

La calibración compara estimación media y frecuencia observada por intervalos
fijos de probabilidad, sin recalibrar con los objetivos de prueba. Las celdas
con menos de diez casos permanecen ausentes. No se elige el método de ajuste
de calibración con los resultados de prueba.

MAE no aplica a este clasificador: todavía no proyecta goles ni tiros. No se
calculan confianza, intervalos ni efectos numéricos de cambios de portero,
bajas o roles en esta versión. Las muestras y las exclusiones quedan visibles
en el artefacto; los coeficientes no se presentan como relaciones causales.

## Activación y siguientes pasos

El workflow manual «Preparar y probar primer modelo base NHL» tiene solo
permiso de lectura. Escribe el dataset, pendientes, modelo, simulación temporal
y candidatos en el artefacto `primer-modelo-base-nhl`. No altera datos de
producción ni los cron existentes. Las pruebas se ejecutan en Actions.

Estado/Vigencia conserva «Validación pendiente». La activación del modelo,
la integración de sus salidas y las predicciones congeladas requieren un
paso posterior: el registro actual conserva entradas y resultados, mientras
que el campo de predicción de producción sigue siendo `null`.

Fuentes metodológicas primarias:

- https://scikit-learn.org/1.6/modules/linear_model.html#logistic-regression
- https://scikit-learn.org/1.6/modules/generated/sklearn.metrics.brier_score_loss.html
- https://scikit-learn.org/1.6/modules/cross_validation.html#time-series-split
