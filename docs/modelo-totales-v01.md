# Totales finales NHL v0.1: candidato probabilístico

Versión: `nhl-totals-final-context-5v5-v0.1`. Estado: experimental, pendiente
de pruebas en Actions y validación predictiva. No activa porcentajes en la
ficha ni introduce cuotas de casas. Mantiene siete bloques y seis pestañas.

## Salidas y resultado

Líneas iniciales: over/under 4.5, 5.5 y 6.5 goles del partido completo.
El objetivo es la suma de goles del marcador oficial final NHL con OT/SO.
El gol asignado al ganador del SO ya está incluido; no se suma de nuevo ni
se añaden todos los lanzamientos de la tanda. No se calcula victoria
reglamentaria, totales por periodo, totales por equipo ni puck line.

| Línea | Over observado | Under observado |
| --- | --- | --- |
| 4.5 | 5 o más goles finales | 4 o menos |
| 5.5 | 6 o más goles finales | 5 o menos |
| 6.5 | 7 o más goles finales | 6 o menos |

Las líneas de medio gol no tienen devolución por igualdad. Las líneas enteras,
otras líneas y sus reglas de resultado requieren una ampliación explícita.
Temporada regular y sedes no neutrales: el resto se conserva en el registro
y se documenta como fuera del alcance de este candidato.

## Método y coherencia

Se ajusta una regresión logística multinomial regularizada sobre cuatro
categorías mutuamente excluyentes: 1–4 goles, exactamente 5, exactamente 6,
y 7 o más. Los totales extremos permanecen en 7 o más; no se recortan ni se
eliminan partidos con muchos goles. Un final sin empate tiene al menos un gol.

De las probabilidades de esas categorías se obtiene:

- P(over 4.5) = P(5) + P(6) + P(7 o más).
- P(over 5.5) = P(6) + P(7 o más).
- P(over 6.5) = P(7 o más).
- Cada under es la suma de las categorías restantes.

Esto mantiene P(over 4.5) ≥ P(over 5.5) ≥ P(over 6.5) y over + under = 1.
No supone independencia entre goles de los equipos, ni una distribución
Poisson del marcador, ni convierte una media o frecuencia histórica en
probabilidad del modelo. No produce marcador exacto ni media de goles;
el modelo de medias y su MAE conservan su propia definición y seguimiento.

El clasificador no impone que el efecto del xG tenga un signo determinado.
La coherencia entre líneas no demuestra una relación causal de sus entradas
con los goles ni valida el modelo.

## Variables, ajuste y muestra

| Variable | Definición |
| --- | --- |
| Matchup xG total 5v5 | 0,5 × (xGF/60 local + xGA/60 visitante + xGF/60 visitante + xGA/60 local) |
| Descanso conjunto | Días completos de descanso del local más visitante |

Se usan tasas de temporada, MoneyPuck 5v5 sin ajustes, y contexto NHL.
Estas son variables explicativas, no goles proyectados. Se estandarizan
con media/desviación del entrenamiento; las constantes tienen escala 1.
No se añaden xGD, xGF%, Corsi/Fenwick o ventanas relacionadas para repetir
la señal. No incorpora todavía porteros, PP/PK, bajas, alineaciones ni roles.

scikit-learn 1.6.1 y dependencias ya fijadas. Penalización L2, C=1, interceptos,
solver L-BFGS, máximo 1000 iteraciones y tolerancia 1e-8. Con cuatro clases,
L-BFGS usa la pérdida multinomial. No se escogen hiperparámetros con la prueba.
Se guardan parámetros, medias, escalas, rangos, IDs/hashes de entrenamiento,
conteos de categorías, configuración y versiones. La inferencia restaurada
de los parámetros se contrasta con la del motor antes de emitir candidatos.

Mínimo operativo fijado para intentar el ajuste: 40 partidos y al menos cinco
en cada categoría, dentro del pasado elegible del mismo corte/temporada.
Es una protección de arranque, no un criterio estadístico de suficiencia.
Sin ella no se ajusta ni se asigna probabilidad cero a categorías no observadas.
La cobertura de etiquetas del dataset se distingue de la disponible para
cada entrenamiento. Una saturación numérica no se oculta recortando porcentajes.

## Tiempo, datos y referencias

Se reutiliza goal_dataset con las mismas referencias inmutables, cobertura,
unidades, muestras y disponibilidad de entradas y etiquetas. Un marcador
recuperado tarde conserva su disponibilidad tardía. No se reconstruyen xG,
titulares o bajas con datos actuales para encuentros anteriores. Se preservan
ceros reales de goles por equipo y descanso, ausencias y discrepancias.
Un caso excluido del dataset sigue íntegro en el registro original.

Cortes por jornada de Caracas y temporada. Cada ajuste usa jornadas anteriores
y etiquetas/entradas conocidas antes del primer inicio de la jornada objetivo
menos 90 segundos. Las variables del objetivo se comprueban en su propio corte
prepartido. Se retienen modelos y entrenamiento por corte. Las simulaciones se
identifican como retrospectivas y no como pronósticos publicados/congelados.
La evidencia temporal de Git tiene precisión de segundos y no prueba el push.

Referencias sobre exactamente los mismos casos fuera de muestra:

1. Distribución uniforme entre las cuatro categorías: 0,25 por categoría.
   Produce probabilidades de over 0,75 / 0,50 / 0,25 para las tres líneas.
   Son una referencia simétrica sin información deportiva, no estimaciones
   publicadas ni porcentajes del modelo en la página.
2. Clasificador multinomial de solo constante, con L2, C=1, sin intercepto
   separado, entrenado con el mismo pasado. Sus coeficientes regularizados
   y probabilidades se guardan; no se sustituye por frecuencias de props.

## Brier, calibración y riesgo

Por cada línea: Brier = promedio de (P(over) − resultado over)², escala 0–1.
Una observación por partido y línea. No se vuelve a sumar el under y no se
agrupan las tres líneas como 3 × partidos independientes. Se informa el
número de partidos, jornadas y resultados over/under de cada línea.

Los agregados permanecen ausentes hasta 50 partidos fuera de muestra y diez
jornadas. Después solo se habilitan diagnósticos que requieren revisión.
No se informa rendimiento de entrenamiento como validación.

La calibración compara probabilidad media y proporción observada de overs
en cinco intervalos fijos de 0,2 por línea. Las celdas con menos de diez casos
permanecen ausentes. Es un diagnóstico; no se recalibra con la muestra de prueba.
MAE no aplica a este clasificador; el MAE de magnitudes pertenece a goles.

Confianza, intervalos y sensibilidad a titulares/bajas siguen ausentes.
Se informa extrapolación respecto de rangos de entrenamiento y cobertura por
categoría. No se atribuye causalidad a coeficientes de una muestra pequeña.

## Ejecución y Estado/Vigencia

Actions → Preparar y probar probabilidades de totales NHL → main.
Permisos de lectura, sin nuevos cron. El artefacto probabilidades-totales-nhl
contiene dataset, exclusiones, cobertura, modelos, candidatos, simulación y
capturas. Todas las pruebas y ejecuciones se hacen desde Actions.

Mercados identifica las tres líneas con «—» y candidato experimental.
Fiabilidad y Estado/Vigencia explicitan Brier/calibración pendientes de totales.
El texto de Estado describe el candidato instalado; no afirma que el último
entrenamiento se haya ejecutado ni publica métricas de un artefacto manual.
El seguimiento prospectivo existente de ganador y medias sigue funcionando.
El registro de probabilidades de totales y su congelación se incorporarán
después de revisar este candidato; no se importarán artefactos antiguos tras
el inicio como si fueran predicciones publicadas.

Referencias primarias:

- https://scikit-learn.org/1.6/modules/generated/sklearn.linear_model.LogisticRegression.html
- https://scikit-learn.org/1.6/modules/generated/sklearn.metrics.brier_score_loss.html
- https://scikit-learn.org/1.6/auto_examples/calibration/plot_calibration_curve.html
