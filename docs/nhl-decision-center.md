# Centro de decisiones NHL

Séptimo bloque de Sports Analytics Pro; título visible «Centro de decisiones». Conserva los siete bloques, la ficha del partido y las seis pestañas de «Modelo predictivo». La navegación aprobada lo sitúa junto a «Jornada», en el inicio. «Mi seguimiento» enlaza a Seguimiento dentro del mismo centro.

## Maqueta y alcance

| Pestaña visible | Apartados de la maqueta guardada |
| --- | --- |
| Ranking | 7.1 Ranking de oportunidades, hasta tres candidatas de encuentros distintos |
| Análisis | 7.2 Análisis de valor y 7.7 Control de calidad |
| Props | 7.3 Props de jugadores |
| Combinadas | 7.4 Dos singles y una combinada |
| Seguimiento | 7.5 Banca y exposición; 7.6 Historial y rendimiento |

No se trasladan a producción las cifras ficticias de la demostración. Programar las vistas no aprueba estadísticamente el bloque 6. Sin una salida revisada, habilitada y publicada se muestran «—» o «Validación pendiente». El registro manual puede usarse sin modelos habilitados.

## Lectura de salidas, sin entrenar ni activar modelos

`scripts/decision_center.py` deriva alternativas únicamente de `published_forecast` en `model_core_score_status.json` y `published_forecasts` en `model_suite_status.json`. Cada canal tiene versión, muestras, revisión y publicación propias. No toma `p_home` de seguimientos anteriores, ni los cuerpos experimentales como probabilidades habilitadas. Los modelos de ganador, medias de goles y totales v0.1 continúan con su seguimiento original; no se convierten en un séptimo canal sin un contrato explícito de aprobación.

El marcador base y la ampliación se seleccionan por separado. No se sustituye una ausencia de la ampliación con valores del base ni con ceros. Una revisión de tiros no habilita goles, asistencias o puntos. No se promedian versiones, ni se elige retrospectivamente la de mejores resultados. Las líneas se cuentan como alternativas; los partidos se cuentan por ID distinto.

Antes de usar una salida se comprueba:

- Jornada actual de Caracas; calendario no más antiguo de tres horas y no más de cinco segundos en el futuro. Estados B6 no más antiguos de 90 minutos, con la misma jornada.
- Versión, fase y resultado definidos; flag de publicación, canal habilitado y revisión manual explícita con nota, huella de código y diagnóstico conservado. La muestra mínima por sí sola nunca activa una salida.
- Comprobante B6 correspondiente al código actual; muestra suficiente, métricas, referencias, calibración e intervalos consistentes y comparación no peor que las referencias. No se fabrican métricas ni confianza.
- Identidad, temporada, equipos y horario idénticos; temporada regular, sede no neutral, encuentro FUT/PRE, no aplazado y más de 90 segundos hasta el inicio. Los casos congelados, con resultado, revisión o discrepancia no generan precios.
- Cobertura y salida publicada de ese encuentro. Las extrapolaciones no generan un precio automático.
- Huellas de entrada, cuerpo y modelos; cortes de entrenamiento y predicción; exclusión del partido objetivo del entrenamiento; publicación real contrastada con el documento y la fecha del commit Git.

Solo tras superar la habilitación se abre el registro original para contrastar evidencia. Sus probabilidades no son una vía alternativa de lectura: la salida aprobada debe coincidir exactamente con su cuerpo original. No se reescribe ningún registro, cuerpo congelado, resultado ni comprobante B6.

`scripts/update_decisions.py` escribe exclusivamente `model_decisions.json` y diagnósticos propios. Sin comprobación de programación B7 para su huella actual, tampoco publica candidatas. `model_decisions_checks.json` se genera después de pasar las pruebas en Actions, no mediante el instalador.

El navegador vuelve a comprobar las huellas SHA-256 de los archivos de origen actuales. Un cambio de aprobación, estado o calendario deja la vista derivada bloqueada hasta la siguiente actualización coherente. Se relee cada minuto y al recuperar visibilidad, y se excluyen los encuentros que alcanzaron el corte de inicio. Esta protección es independiente de la sincronización automática existente de Codespaces.

## Cuotas propias en decimal

Método `nhl-binary-price-v1`, para eventos binarios sin devolución por empate/push:

- Cuota justa: `1 / p`; se muestra redondeada a dos decimales.
- Cuota mínima: `(1 + r) / p`, redondeada hacia arriba a dos decimales.
- `r = 0.08`, objetivo de valor esperado del 8% utilizado en la maqueta. Es una política de precio explícita; no es un edge observado, un nivel de confianza ni una garantía de rentabilidad. Cambiar esa política requiere versionarla y renovar sus pruebas.
- No hay ajuste cuantificado por incertidumbre. Las probabilidades exactamente 0 o 1 no generan precios. La cuota justa redondeada es informativa; la decisión de precio utiliza la mínima redondeada hacia arriba.
- El complemento `1-p` se utiliza solamente para el resultado binario opuesto bien definido: visitante ganador final o Under de la misma línea media. Nunca representa una probabilidad conjunta.

No se consultan ni integran casas de apuestas. El usuario compara el umbral manualmente. La salida dice «Comparar manualmente»; no declara BET, edge disponible, confianza o stake automático. Tampoco asigna prioridad alta/media sin la comparación del usuario.

El usuario puede marcar prioridad Alta, Media o Descartada tras su comparación manual. Es una preferencia local vinculada al ID y huella exacta del pronóstico; no se hereda si cambia el cuerpo o la versión y no aprueba el modelo. Sin intervención permanece «Sin clasificar». El ranking ordena primero esa prioridad manual, después cuota mínima ascendente, con desempate por ID estable. Las primeras tres candidatas corresponden a encuentros distintos. Es un orden de revisión por precio, no un ranking de edge o calidad predictiva. Todas las alternativas se pueden consultar por mercado, prioridad y versión.

## Resultados deportivos y dependencias

Ganador, puck line y totales usan el marcador final oficial con OT y el único gol asignado al ganador del SO. No existe salida de victoria reglamentaria. Los conteos de jugadores incluyen OT y excluyen SO, condicionales a participar. DNP/no observado no es un cero.

Los dos singles se eligen manualmente entre salidas disponibles. Si corresponden al mismo encuentro se señala la exposición repetida. No se afirma independencia por pertenecer a partidos distintos. La combinada mantiene probabilidad y cuota conjunta «—»: falta un modelo conjunto publicado. No se multiplican marginales.

Las frecuencias descriptivas del bloque 5, las discrepancias NHL/MoneyPuck, la limitación de xA, la diferencia entre on/off y con/sin un compañero y la falta de una serie verificada de cambios históricos de línea permanecen visibles. H2H sigue pendiente y no se desarrolla. No se alteran las consultas NHL individuales ni su contraste con referencia por equipo frente al truncamiento global de 10.000 registros.

## Seguimiento manual y banca

Se conserva en este navegador, bajo una clave independiente de «Partidos guardados». No sincroniza entre dispositivos. Exportar una copia JSON permite trasladarlo o conservarlo; importar solo se permite con historial vacío. Un registro ilegible no se sobrescribe automáticamente.

El usuario introduce banca inicial, límite diario, selección, fecha, importe real, cuota decimal y, opcionalmente, IDs NHL de los encuentros. Una cuota escrita en un registro ya realizado no es una integración con casas ni se utiliza para activar o entrenar modelos. Se pueden anotar combinadas realizadas externamente; eso no habilita una recomendación ni probabilidad conjunta.

Cada entrada original es inmutable. La liquidación manual se añade una sola vez y conserva fecha: ganada, perdida, anulada o DNP. No hay liquidación automática desde el marcador de equipo. DNP en este registro significa importe devuelto por liquidación manual; no una observación individual de cero, ni una regla universal de las casas.

El resultado del modelo se evalúa exclusivamente en B6 con resultados oficiales; los registros manuales no se incorporan a Brier, MAE, calibración ni validación. Si se vincula una candidata, se conserva su versión en el registro manual, sin combinar estadísticas de modelos.

Saldo contable = banca inicial + beneficio liquidado. Beneficio: importe × (cuota − 1) si gana, −importe si pierde; anulada/DNP, cero. Yield = beneficio / importe de ganadas y perdidas liquidadas; anuladas/DNP no se incluyen en el denominador. ROI = beneficio / banca inicial. Drawdown: máximo descenso desde un máximo previo del saldo, en orden de liquidación. Sin registros liquidados, las métricas de rendimiento se muestran «—».

La exposición suma importes pendientes. El límite diario es un porcentaje configurado por el usuario del saldo contable; no produce un stake recomendado. Se señalan los importes vinculados al mismo encuentro. Una combinada se atribuye íntegra a cada encuentro vinculado para hacer visible la repetición, sin sumar esas filas como exposición total. Entradas sin ID no permiten contrastar esa dependencia. Un exceso se señala y no se oculta una operación real ya realizada.

No se modelan depósitos/retiros ni cambios de moneda. Todos los importes del registro deben usar la misma unidad monetaria. Tras registrar operaciones y configurar una banca inicial, esa base queda fija para no reescribir el ROI histórico.

## Estado/Vigencia, pruebas y actualización

Estado/Vigencia añade una fila independiente para Centro de decisiones, sus alternativas y partidos distintos, procedencia, bloqueos y limitaciones. La pestaña Análisis expone canales y evidencia. Los datos nuevos son `model_decisions.json` y su comprobante de programación `model_decisions_checks.json`; ambos quedan supervisados mediante coincidencia de huellas. No se crea un certificado estadístico.

Las pruebas de contratos, temporalidad, conservación, precios, contabilidad manual y cinco vistas a 320/375/768/1100 px se ejecutan en «Completar y comprobar modelos NHL», con `review_channel=none`. Las cifras y aprobaciones sintéticas de las pruebas viven solo en memoria/diagnostics, nunca en `data/nhl`. Ese workflow renueva las pruebas B6 afectadas por cambios de health.js y del propio workflow, ejecuta las pruebas B7 y genera sus comprobantes después de pasar. Las capturas e informes se añaden al artefacto existente.

El seguimiento del Centro de decisiones se añade al workflow existente de 15 minutos, usando las dependencias fijadas y el grupo de concurrencia `nhl-data-update`. Calendario cada dos horas, actualización diaria a las 06:00 de Caracas, reintentos de cobertura y arranque/sincronización de Codespaces no cambian. No se configura Cloudflare ni se publica la página.

Una instalación sin ejecución verde de Actions queda pendiente de comprobación de programación. Una ejecución verde con revisiones estadísticas vacías sigue mostrando «Validación pendiente». Cualquier futura revisión o ajuste estadístico se realiza por el procedimiento propio de B6.
