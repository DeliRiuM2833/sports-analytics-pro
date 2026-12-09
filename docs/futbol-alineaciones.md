# Bloque 3: Alineaciones y bajas (prueba privada)

PitchAPI es la única fuente nueva. El contexto/histórico ya guardado solo se usa para encontrar el partido por competición, ambos IDs de equipos, local/visitante y hora. No se hacen consultas nuevas a ESPN ni a páginas de clubes. No se usan marcadores como sustituto de identidades; para finales también se exige el mismo marcador.

Confirmado = la API marca el once como confirmado y entrega 11 titulares distintos. Proyectado = la API entrega 11 titulares, pero los marca como no confirmados. Sin datos = no existe un once íntegro o no se pudo verificar. Una captura de un final se etiqueta como posterior al inicio y nunca se toma como evidencia prepartido. La formación solo se dibuja si tiene 10 jugadores de campo y posiciones únicas; en caso contrario se muestran los nombres en lista.

En la API probada no se encontró un reporte explícito de lesiones/sanciones. No se infiere ninguna baja por no figurar en la alineación. El panel dice «Sin datos de bajas».

La captura `data/futbol/lineups.json` pertenece a una prueba de lectura en rama privada. El workflow de prueba no programa ni publica nada. La captura contiene una muestra de hasta cuatro partidos por competición para cada fase; no es cobertura total. Antes de activar producción se debe validar una captura cerca del inicio y elegir un horario de actualización.
