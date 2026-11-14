# Lectura acotada de entradas del modelo

El JSON de jugadores del 14 de noviembre de 2026 ocupa 56.615.284 bytes.
La actualización del registro fallaba antes de preparar sus referencias,
porque su lector genérico rechazaba todo documento de más de 50 MB.

Se conserva el límite general de 50.000.000 bytes. Para `players` se fija
explícitamente un máximo de 200.000.000 bytes, sin eliminar campos ni reducir
la muestra. El lector se comparte entre inventario histórico, inventario de
archivos actuales y captura de referencias. Se conserva el SHA-256 del archivo
original completo, así como validación de objeto raíz y rechazo de NaN/Infinity.

Si una fuente publicada no puede decodificarse o excede su límite, el registro
conserva `unreadable_published_input: <fuente>: <motivo>` en sus rechazos.
Las referencias de las demás fuentes se siguen preparando. Un archivo ausente
conserva su estado de ausencia; no se transforma en un documento vacío ni en
ceros. Las capturas congeladas no se reconstruyen después del inicio.

Estado/Vigencia cuenta las capturas con entradas no legibles y muestra un aviso.
El contador no es cobertura completa ni una métrica predictiva. Las versiones
anteriores sin ese contador conservan «—». Las políticas de lectura se incluyen
en el estado publicado. Los modelos actuales solo usan contexto y 5v5; una
incidencia en jugadores no certifica que esos datos sean utilizables ni los
incorpora al entrenamiento.

Se conservan identidad, fecha, equipos, cortes, publicación prepartido, rechazo
del partido objetivo en la ventana, ventanas individuales por apariciones,
discrepancias NHL/MoneyPuck y todos los registros anteriores. No se cambian
definiciones de ganador, goles ni probabilidades, ni las programaciones.

Las pruebas se añaden a los workflows de seguimiento manual y de 15 minutos.
Comprueban un JSON de más de 50 MB, límites por fuente, errores explícitos,
rechazo de JSON inválido, conservación de otras referencias y de capturas
congeladas. Las pruebas y actualización real se ejecutan desde Actions.

Para comprobar la recuperación: ejecutar «Activar seguimiento experimental de
goles NHL» en main. El artefacto seguimiento-goles-nhl incluye ahora también
model_registry.json y su diagnóstico, para revisar referencias y rechazos.
La validación predictiva continúa pendiente.
