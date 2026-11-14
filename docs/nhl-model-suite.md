# Modelo predictivo: contrato de ampliación y cierre

El título visible continúa siendo «Modelo predictivo». Se conservan las seis pestañas aprobadas y los siete bloques de la página. Esta ampliación no sustituye las predicciones v0.1 ni incorpora cuotas, picks, stakes o H2H.

## Salidas y resultados

| Versión | Proyección | Resultado que se evalúa |
| --- | --- | --- |
| nhl-final-score-enriched-v0.2 | Media de goles local, visitante y total; intervalos marginales; probabilidad de ganador final, puck line ±1.5, totales 4.5/5.5/6.5 y por equipo 1.5/2.5/3.5 | Marcador final oficial NHL, con OT y el único gol asignado al ganador del SO. No incluye una salida de victoria reglamentaria. |
| nhl-player-counts-usage-v0.1 | Conteos y probabilidades marginales de SOG 1.5/2.5/3.5, goles 0.5, asistencias 0.5 y puntos 0.5/1.5; intervalos marginales | Contadores oficiales del patinador con OT y sin SO, condicionales a participación con TOI mayor de cero. DNP y no observado permanecen ausentes. |

No hay probabilidad de participación ni reparto de los lanzamientos del SO entre jugadores. Goles, asistencias y puntos se ajustan con las mismas apariciones elegibles; la media de puntos es la suma de las medias de goles y asistencias. La distribución de puntos supone independencia condicional de esos dos conteos: es una hipótesis que debe contrastarse. No se producen probabilidades conjuntas de props o combinadas.

Alcance inicial: temporada regular, sedes no neutrales y misma temporada de entrenamiento. Se excluyen fases distintas, aplazamientos y cambios de identidad/horario que no puedan verificarse. Se conserva cada registro excluido y su motivo; no se eliminan encuentros para aparentar cobertura completa.

## Entradas del marcador ampliado

Cinco variables por equipo, estandarizadas solamente con entrenamiento:

1. Cruce 5v5 de temporada: media del xGF/60 propio y xGA/60 del rival.
2. Diferencia de días de descanso respecto al rival.
3. GSAx/60 5v5 del portero rival seleccionado, con identidad contrastada, resumen verificable y mínimo operativo de tres apariciones y 150 minutos. La falta del detalle por peligro no se transforma en un SV% inventado; su advertencia continúa vigente.
4. Contexto de PP/PK: media del xGF/60 propio en 5v4 y xGA/60 rival en 4v5, multiplicada por la media de sus segundos de PP/PK por partido y dividida entre 3600. Es una variable de contexto; no una predicción independiente de penalizaciones.
5. Composición de alineación: diferencia entre la producción oficial de puntos por minuto de los 18 jugadores proyectados y una referencia de 18 patinadores de la plantilla ordenados por uso reciente. Se usa la media de minutos de las últimas cinco apariciones disponibles, con mínimo tres. No mide el efecto causal de quitar a un jugador ni representa una alineación histórica realmente observada.

No se añaden manualmente xGF%, xGD, Corsi, Fenwick, PP%, disciplina y peligro como ventajas adicionales del mismo indicador. Los coeficientes se ajustan conjuntamente con regularización. La referencia reducida elimina porteros, PP/PK y composición para comprobar si esas incorporaciones aportan mejoras sobre los mismos casos.

Se verifican las referencias Git de las siete fuentes, identidades, ventanas, unidades, tasas frente a totales y ausencia del objetivo en el historial. Para porteros y alineaciones se exige consulta no anterior a 90 minutos al capturar. Las alineaciones siguen siendo proyectadas salvo confirmación explícita. Un jugador listado con ausencia o disponibilidad incierta no se trata como disponible porque otra fuente lo omita.

Si falta una variable, no se ajusta ni publica ese pronóstico. Las otras fuentes y los conteos individuales que sí sean verificables se conservan. Las ausencias de métricas avanzadas por discrepancias NHL/MoneyPuck no invalidan por sí mismas los contadores oficiales con cobertura propia completa.

## Método del marcador

Se ajustan dos intensidades con enlace logarítmico y una verosimilitud conjunta de factores Poisson condicionada a que los marcadores sean distintos. La probabilidad del par (h,a) es proporcional a Poisson(h;λH)×Poisson(a;λA) para h≠a y cero para empate. Se incluye la normalización en el ajuste y en las medias; no se borran empates después de ajustar un modelo distinto.

Este es un modelo directo del marcador final, no una simulación de los periodos reglamentarios, OT y SO. Que sea coherente con un resultado final sin empate no demuestra que describa bien la NHL. La dependencia inducida por excluir el empate y la dispersión paramétrica son hipótesis pendientes de validación fuera de muestra.

Optimización L-BFGS-B, L2=0.1 en pendientes, interceptos sin penalizar; límites numéricos documentados en el modelo guardado. Un ajuste que no converge o alcanza un límite se rechaza. Las intensidades de inferencia se limitan por alcance a [0.001,30]; las que queden fuera no se recortan para inventar una estimación. La suma numérica del marcador tiene cota de cola ≤1e-10, informada en cada salida. Las medias se calculan con la distribución condicionada. Mínimo operativo: 60 partidos distintos, con al menos cinco victorias de cada lado.

Referencias sobre exactamente los mismos partidos de entrenamiento y evaluación: distribución constante de marcador sin variables y versión reducida de contexto 5v5/descanso. Las versiones v0.1 conservan sus comparadores propios y su seguimiento separado; no se mezclan sus resultados como si fueran una sola versión.

## Método de jugadores

Modelos Poisson regularizados para conteos marginales de SOG, goles y asistencias. Variables: tasa oficial por 60 del propio jugador en temporada y SOG/60 permitidos por el rival en 5v5. Este contexto rival 5v5 es una variable explicativa; no se presenta como una tasa de todas las situaciones. La exposición es el TOI medio de las últimas cinco apariciones disponibles, mínimo tres.

Se ajusta conteo/exposición con ponderación por exposición. Esta formulación corresponde al enlace logarítmico con offset de minutos para la pérdida Poisson; se conserva explícitamente la convención de penalización de scikit-learn. Estándares de entrenamiento propios, L2=1 y dependencias fijadas en requirements-model.txt. Puntos suma los modelos de goles y asistencias, con distribución Poisson de media sumada bajo la hipótesis de independencia condicional indicada arriba.

Referencias: tasa constante por minuto ajustada con el mismo pasado y tasa anterior del jugador por su TOI de referencia, ambas convertidas mediante el modelo de conteos. Ninguna referencia usa la frecuencia de superar una línea como probabilidad del modelo.

Mínimos operativos por variable: 80 apariciones en 20 encuentros distintos y conteos positivos para ajustar una tasa. Se informan apariciones, partidos y jornadas por separado. Los resultados oficiales se consultan por partido en NHL, con máximo de cuatro consultas por ejecución y reintento tras dos horas si faltan. Se contrasta la suma de SOG y goles de patinadores con el marcador sin el gol asignado por SO. Una discrepancia no se resuelve quitando jugadores ni rellenando ceros. Los resultados ya guardados no se sobrescriben con una corrección posterior sin revisión.

## Registro, corte y disponibilidad

Los nuevos modelos comienzan con sus propias capturas prospectivas. No se reconstruyen alineaciones históricas a partir de los datos de hoy ni se importan diagnósticos posteriores al inicio como pronósticos publicados. La primera entrada elegible de cada componente queda guardada aunque todavía no pueda ajustarse un modelo. La primera predicción elegible por encuentro, canal y versión se conserva sin reemplazarla. Cada cuerpo, entrada, modelo y entrenamiento tiene huella; se verifica su reproducción y se conserva el commit exacto de publicación.

Se reservan 90 segundos antes del inicio. Tras el inicio las capturas quedan congeladas. Cambios de horario, comienzo anticipado, publicación tardía o resultados discrepantes generan revisión. Las etiquetas deben existir y estar publicadas antes del corte de entrenamiento; consultar hoy un resultado antiguo no hace que esa etiqueta haya estado disponible en la fecha del partido.

Entrenamiento y validación separan jornadas completas de Caracas y temporadas. Se usan solamente jornadas anteriores y etiquetas efectivamente disponibles antes del corte. La simulación temporal del workflow manual se rotula retrospectiva y nunca se suma a los casos prospectivos congelados. No se calculan métricas de entrenamiento como validación.

El índice model_label_proofs.json evita un bloqueo artificial al acumular más de 1000 revisiones: conserva referencias contrastadas del resultado y las comprueba contra su documento Git. Los seguimientos de goles y totales v0.1 localizan el SHA exacto del cuerpo sin depender de la última edición de metadatos. El lector de jugadores mantiene su límite específico de 200 MB; el registro ampliado tiene un límite explícito de 500 MB y no se trunca ni purga automáticamente. Las consultas NHL por jugador y su contraste por equipo permanecen intactos.

## Validación y riesgo

Brier por resultado binario, MAE por magnitud, calibración en cinco intervalos y cobertura/anchura de intervalos marginales centrales de masa nominal 0.9. Un partido con varias líneas sigue siendo un partido. En jugadores se promedian apariciones pero también se informa su agrupación por partido; no se afirma independencia entre patinadores del mismo encuentro. Las celdas de calibración necesitan al menos diez observaciones en diez partidos distintos.

Agregados visibles: mínimo 50 encuentros distintos y diez jornadas; jugadores requieren además 200 apariciones evaluadas por variable. Hasta entonces: «—» o «Validación pendiente». Son mínimos operativos, no garantías de calibración, precisión o rentabilidad. Los intervalos son del resultado bajo el modelo, no intervalos de los parámetros ni una nota de confianza. Su cobertura real se comprueba fuera de muestra. No se inventa confianza numérica.

Escenarios: cambiar a otro portero con resumen verificado; sustituir un jugador por un patinador identificado de tipo defensivo/ofensivo compatible; modificar hipotéticamente dos minutos de TOI. Se guardan respuesta, versión y extrapolación. No se atribuye causalidad ni se predice la probabilidad del cambio. No se simula una promoción específica a PP1 sin historial de roles verificado. Las fuentes insuficientes y escenarios imposibles quedan pendientes con motivo.

## Condiciones de cierre

| Área | Requisito |
| --- | --- |
| Programación | Pruebas numéricas, temporales, conservación, validadores, seis vistas y Estado/Vigencia pasan en Actions. La evidencia identifica el código revisado y la ejecución. |
| Datos | Capturas anteriores al partido, resultados oficiales, publicación y cobertura suficiente para cada versión y salida. |
| Validación | Muestra temporal suficiente; comparación con referencias sobre los mismos casos; revisión de Brier, MAE, calibración, cobertura y limitaciones. Si no mejora o falla la dispersión, hay que revisar el modelo: no basta esperar un número fijo de partidos. |
| Presentación | Una revisión manual explícita por canal puede activar las salidas únicamente con muestra suficiente, pruebas correspondientes a esa versión y resultados que no sean peores que sus referencias en Brier y MAE. Un deterioro posterior o cambio de código suspende la activación. Alcanzar el mínimo por sí solo no activa nada. |

El workflow «Completar y comprobar modelos NHL» deja review_channel=none por defecto. Esa es la opción para preparar y comprobar ahora. No se debe elegir una salida para activarla mientras la validación siga pendiente. Una eventual revisión conserva nota, métricas, versión y ejecución. El calendario, actualización diaria y consultas cada 15 minutos mantienen su frecuencia; el seguimiento ampliado se incorpora al workflow ya existente, con el mismo control de concurrencia.

Las limitaciones verificadas de xA, con/sin compañeros, cambios históricos de línea, fuentes de alineaciones y discrepancias de tiros continúan visibles. Forman parte del alcance y no se resuelven inventando datos.

## Referencias técnicas primarias

- scikit-learn, modelos lineales generalizados y exposición: https://scikit-learn.org/stable/modules/linear_model.html#generalized-linear-models
- SciPy, distribución Poisson, función de supervivencia y cuantiles: https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.poisson.html
- SciPy, función de Bessel escalada usada en la normalización estable: https://docs.scipy.org/doc/scipy/reference/generated/scipy.special.i0e.html

La elección del modelo, de sus variables y de los umbrales es una decisión de esta implementación. Las referencias de software no avalan su rendimiento deportivo.
