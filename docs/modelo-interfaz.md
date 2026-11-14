# Interfaz de Modelo predictivo

El título visible es «Modelo predictivo», sin número de bloque. Se conservan
las seis pestañas de la maqueta aprobada: Resumen, Goles, Mercados, Jugadores,
Escenarios y Fiabilidad. El módulo se añade después del análisis individual,
sin cambiar los módulos de los cinco bloques anteriores.

## Salidas actuales

Resumen muestra el alcance de victoria final, incluida prórroga y shootout,
estado de la captura del encuentro y conteos reales del seguimiento.
Los porcentajes experimentales permanecen ocultos hasta un paso explícito
de activación posterior a la revisión de la validación. No hay barras ni
valores de ejemplo que puedan confundirse con una probabilidad publicada.

Goles, totales/puck line, jugadores y escenarios señalan sus modelos pendientes.
Las frecuencias individuales no se convierten en probabilidades. No se añaden
cuotas de casas, victoria reglamentaria ni efectos numéricos de porteros/bajas
que el clasificador base no haya estimado.

Fiabilidad distingue encuentros del registro, resultados, pronósticos y
evaluaciones prospectivas. Muestra Brier y referencias cuando el estado
publicado los contenga y cumpla sus comprobaciones. Con muestra insuficiente
se muestran «—» y «Validación pendiente». MAE aparece como no aplicable al
clasificador de ganador. La calibración utiliza únicamente los agregados
fuera de muestra existentes; los intervalos con muestra insuficiente siguen
ausentes. Confianza e intervalos de incertidumbre permanecen sin estimar.

## Lectura y coherencia

La interfaz reutiliza `model_status.json`, `model_shadow.json` y el inspector
de Estado/Vigencia. No ejecuta entrenamiento ni descargas deportivas desde
el navegador. Un archivo ausente no se confunde con un registro vacío válido.
Una diferencia de conteos, versión o marcas de actualización se señala en
la ficha; no se fabrican ceros para completar el panel. La lectura puede
reintentarse conservando el resto de los análisis.

Los horarios se muestran en Caracas y la etiqueta de actualización permanece
abajo a la izquierda, coherente con los demás módulos.

## Validación de interfaz

Ejecutar desde Actions «Probar interfaz del modelo predictivo NHL».
El workflow tiene permiso de lectura y genera `interfaz-modelo-nhl`, con
informe y capturas. Comprueba navegación, teclado, ceros reales, ausencias,
incoherencias, ocultación de porcentajes experimentales, integración en la
ficha y las seis vistas a 320, 375, 768 y 1100 píxeles.

La fixture de referencia usa el informe de seguimiento recibido. El valor
porcentual sintético añadido por la prueba sirve exclusivamente para demostrar
que no se filtra a la ficha; no es un pronóstico de producción.

Este paso añade la interfaz. No da por terminados los modelos pendientes ni
convierte una prueba técnica de navegador en validación predictiva.
