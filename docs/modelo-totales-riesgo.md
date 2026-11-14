# Seguimiento de totales y contexto de riesgo

Se mantiene el título «Modelo predictivo», siete bloques y seis pestañas.
Este paso integra el candidato nhl-totals-final-context-5v5-v0.1 en el registro
automático y añade contexto de riesgo. No valida estadísticamente los modelos
ni activa sus porcentajes en la ficha.

## Registro de totales

Se reutilizan el candidato multinomial, las cuatro categorías, las líneas
4.5/5.5/6.5 y el marcador final oficial con OT/SO de modelo-totales-v01.md.
Se intenta ajustar con el pasado elegible de la misma temporada y jornadas
anteriores: mínimo operativo de 40 partidos y cinco casos por categoría.
No alcanzar esos mínimos es un estado pendiente, no una predicción de cero.

El workflow de 15 minutos intenta el ajuste y guarda únicamente la primera
predicción elegible por encuentro y versión. model_totals_shadow.json conserva
el cuerpo y su SHA-256, parámetros/versión/hash e IDs del entrenamiento,
entradas y referencias prepartido, muestras, extrapolación, las tres líneas
coherentes, sus complementos y referencias comparativas. Las probabilidades
guardadas se contrastan con la inferencia desde los parámetros.

Se exige margen de más de 90 segundos hasta el inicio, calendario vigente,
misma identidad, temporada regular y sede no neutral. El objetivo no entra
en el entrenamiento. No se importan candidatos de artefactos anteriores.
La siguiente ejecución busca la primera publicación exacta del cuerpo en Git,
con su precisión de un segundo. No se utiliza la última edición administrativa
del archivo como si fuera la publicación original. Se mantiene el límite de
1000 versiones por comprobar y se informa explícitamente si se supera.

Al llegar el inicio se marca congelada. El cuerpo nunca se reemplaza, tampoco
antes de ese inicio. Publicación y resultado se guardan aparte. Cambios de
horario, aplazamientos, inicios adelantados, marcadores discrepantes o fechas
de resultado futuras se conservan para revisión y no pasan a la evaluación.
La evidencia Git no equivale a prueba criptográfica de la llegada del push.

Solo los casos congelados, publicados antes del inicio, reproducibles y con
resultado final válido se evalúan prospectivamente. Se conservan Brier por
línea, referencias y calibración. Las tres líneas no triplican los partidos.
Los agregados siguen ausentes hasta 50 partidos evaluados y diez jornadas;
las celdas de calibración de menos de diez casos quedan ausentes. Cumplir
esos límites solo permite mostrar diagnósticos, no certificar fiabilidad.

model_totals_status.json distingue el entrenamiento disponible por categoría
del último modelo realmente ajustado y de predicciones registradas/evaluadas.
Los datos ausentes no se sustituyen por cero. MAE corresponde al modelo de
medias de goles; no se atribuye a este clasificador de probabilidades.

## Contexto de riesgo

model_risk.json es una fotografía operativa actual, identificada como
context_only. No es un pronóstico ni una nota de confianza. No sustituye las
entradas inmutables de las predicciones ni reconstruye capturas tras el inicio.

Por encuentro y modelo se muestran:

- Referencias temporales disponibles y rechazos del registro.
- Muestra del ajuste y muestras 5v5 de temporada por equipo, con minutos,
  tomadas del cuerpo guardado del pronóstico cuando existen.
- Estado de publicación, congelación e incidencias del pronóstico.
- Extrapolación respecto de variables/rangos guardados, cuando ese modelo la
  calcula. Para el ganador actual no se estima y permanece desconocida.
- Porteros y alineaciones según el estado explícito de las fuentes actuales,
  con identidad, fecha y vigencia. Dos proyecciones no se convierten en confirmación.

El panel distingue las fuentes de contexto actuales de las variables usadas
por el pronóstico guardado. Los modelos actuales usan xG 5v5 y descanso;
porteros, PP/PK, bajas y roles todavía no intervienen. Sus efectos numéricos,
confianza e intervalos siguen ausentes. Una lista sin lesionados no demuestra
disponibilidad. Siete referencias temporales no certifican todas las métricas.
Las frecuencias de props permanecen descriptivas; las discrepancias NHL/MoneyPuck
y advertencias de porteros conservan su validez.

## Interfaz y operación

Mercados muestra conteos del seguimiento, cobertura del pasado y último ajuste
de totales. Fiabilidad separa Brier y calibración de totales del Brier de ganador
y MAE de goles. Escenarios incorpora Riesgo y cobertura sin efectos inventados.
Estado/Vigencia tiene filas independientes de Totales de goles y Riesgo del
modelo. Hay avisos de archivos ausentes, versiones, fechas e identidades.
Los porcentajes individuales permanecen ocultos hasta una revisión posterior.

La integración conserva los archivos y cuerpos de ganador y medias de goles.
Mantiene el workflow de 15 minutos, calendario cada dos horas, actualización
diaria a las 06:00 Caracas, consultas y reintentos, y Codespaces automático.
No añade cuotas de casas ni modifica los cinco bloques anteriores.

Ejecutar en Actions «Activar seguimiento de totales y riesgo NHL», en main.
El artefacto seguimiento-totales-riesgo-nhl incluye los tres seguimientos,
riesgo, referencias, estado y capturas. Todas las pruebas y actualizaciones
se ejecutan desde Actions. El workflow manual anterior de goles también
se actualiza para mantener los tres seguimientos sincronizados.
