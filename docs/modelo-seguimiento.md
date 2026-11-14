# Seguimiento experimental prospectivo del modelo base

El modelo v0.1 ya puede ajustarse, pero su primer informe contiene cero
predicciones históricas fuera de muestra. La estimación de un artefacto
candidato no acredita precisión ni calibración.

## Registro prospectivo

`data/nhl/model_shadow.json` guarda pronósticos nuevos generados por este flujo.
No importa predicciones de artefactos anteriores. Cada pronóstico incluye:

- Victoria final local/visitante, incluida prórroga y shootout.
- Versión y parámetros del modelo, dependencias y hash del entrenamiento.
- Variables, referencias a sus fuentes y horas de disponibilidad.
- Corte de entrenamiento y hora de generación.
- Referencias 50/50 y solo localía, calculadas con el mismo pasado.
- Hash inmutable del cuerpo del pronóstico y referencia de publicación.

Los pronósticos se renuevan antes del inicio y con más de 90 segundos de
margen. Al iniciarse el partido se congela el último guardado. La ejecución
siguiente comprueba el commit que realmente publicó la versión anterior.
Un commit al inicio o posterior no cuenta como pronóstico prepartido válido.
Las fechas de Git tienen precisión de segundos y son evidencia temporal,
no una prueba criptográfica de la hora en que se hizo push al servidor.

El cuerpo congelado no se recalcula ni se sustituye tras conocer el resultado.
Los resultados se adjuntan por separado. Publicaciones tardías, cambios de
horario/identidad, inicios anticipados o resultados discrepantes se conservan
para revisión y se excluyen de la evaluación prospectiva.

El registro de entradas conserva referencias al archivo de pronósticos. No
se mezclan las capturas recuperadas de Git ni las simulaciones históricas con
las predicciones prospectivas de esta nueva fase. Otra versión del modelo
requiere migración explícita; no se mezclan versiones automáticamente.

## Evaluación y Estado/Vigencia

Se compara el modelo con las dos referencias sobre los mismos encuentros
congelados, publicados antes del inicio y con resultado verificado. Los
contadores de pronósticos registrados, congelados y evaluados son distintos.
Un cero en el número evaluado significa que todavía no hay casos elegibles;
las métricas ausentes siguen siendo `null` y se muestran como «—».

Los agregados Brier y calibración mantienen las condiciones operativas de
50 partidos y diez jornadas. Alcanzarlas permite revisar un diagnóstico,
no activa la etiqueta «modelo validado» ni recomendaciones. MAE no aplica al
clasificador de ganador; confianza e intervalos continúan ausentes.

La fila de Estado/Vigencia muestra la versión experimental y estos conteos,
manteniendo «Validación pendiente». Los porcentajes todavía no se muestran
en la ficha del partido. El modelo base solo usa matchup xG 5v5 y descanso;
porteros, PP/PK, bajas y alineaciones no se atribuyen a sus estimaciones.

## Operación

Se conserva el flujo existente de consultas cada 15 minutos. Después de
actualizar sus fuentes se preparan entradas, resultados y seguimiento, y se
publican juntos los tres documentos del modelo. Calendario, ejecución diaria,
reintentos, arranque y sincronización de Codespaces mantienen su funcionamiento.

La primera ejecución manual es «Activar seguimiento experimental del modelo
NHL». Las pruebas, entrenamiento y actualizaciones se hacen desde Actions.
El artefacto manual se llama `seguimiento-modelo-nhl`.

Se fijan las versiones del motor y sus dependencias numéricas observadas en
la ejecución candidata: scikit-learn 1.6.1, numpy 2.5.4 y scipy 1.18.1. La
caché de pip evita descargar todo de nuevo en cada consulta.

Esta fase no integra cuotas, realiza apuestas ni calcula stakes. El H2H y las
limitaciones de los bloques anteriores mantienen su alcance.
