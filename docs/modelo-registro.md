# Registro de entradas y resultados del modelo NHL

Esta fase conserva el historial. Todavía no entrena ni publica un modelo.
Objetivo principal: victoria final, incluida prórroga y shootout. La victoria
reglamentaria no aparece como salida visible.

## Qué se guarda

`data/nhl/model_registry.json` contiene un registro por encuentro, conservado
entre jornadas. Las capturas nuevas guardan hora de captura, inicio, equipos,
temporada/fase y referencias exactas a los siete documentos existentes:
commit, ruta, SHA-256 y clave del encuentro. Los valores originales permanecen
en esos commits de Git; no se copian los grandes documentos en cada consulta.
Esto requiere conservar el historial de main, sin reescribirlo.

Las capturas recuperadas del historial se identifican como `recovered_inputs`.
No se presentan como predicciones pasadas ni como capturas nuevas de este
registro. La recuperación no sobrescribe registros ya existentes.

Las capturas nuevas se actualizan antes del inicio. Durante los últimos
90 segundos se conserva la anterior. La ejecución siguiente verifica el
commit que realmente publicó la captura. Si fue posterior al inicio, el caso
se conserva con una advertencia y no se cuenta como captura publicada antes
del partido. La congelación conserva las referencias y la hora originales.
Si el calendario ya indica LIVE, no se crea una captura nueva.

Los resultados se adjuntan por separado. Se usa el calendario guardado y,
para encuentros pendientes con dos horas transcurridas desde su inicio, se
consulta el boxscore oficial NHL. Se limita a diez consultas por ejecución
y a una por encuentro cada dos horas. Los errores y los marcadores ausentes
permanecen pendientes; no se convierten en ceros. Cambios de identidad/horario
y discrepancias de resultados requieren revisión; no se sobrescriben a ciegas.

## Ejecución y Estado/Vigencia

La primera ejecución manual de «Conservar capturas y resultados del modelo
NHL» permite recuperar el historial de Git. Después el registro se ejecuta
al final del workflow existente de titulares/alineaciones, conservando su
cron de 15 minutos. Se amplía ese checkout a historial completo. Calendario,
actualización diaria y reintentos existentes mantienen sus horarios.

`data/nhl/model_status.json` alimenta una fila de Estado/Vigencia. Muestra
conteos reales, vigencia del registro y «Validación pendiente». Contar siete
referencias no certifica que todas las variables estén disponibles o que
sean compatibles. Las diferencias, fuentes, cobertura y muestras se conservan
en los documentos originales. La calidad por variable se revisará al crear
el dataset para cada modelo.

## Lo que sigue pendiente

Hay que construir el dataset por versión y fecha, elegir variables evitando
duplicar señales, documentar el método, compararlo con referencias sencillas
y evaluar fuera de muestra. La calibración no puede usar resultados futuros.
Brier, MAE, confianza y calibración son `null` en esta fase. También lo es el
número de predicciones evaluadas: no hay un registro predictivo implementado.
Cada entrada conserva `prediction: null`; las futuras predicciones requerirán
su propio formato inmutable, versión y comprobaciones de publicación.

Las métricas de entrenamiento no se publicarán como validación. No se añade
H2H, cuotas externas ni se modifica el tratamiento de Howden, xA o porteros.
