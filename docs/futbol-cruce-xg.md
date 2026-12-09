# Cruce de xG de PitchAPI con fútbol (prueba privada)

No se modifica la rama principal ni se activa un cron. El workflow **Verificar cruce de xG con los partidos de fútbol** guarda un artefacto privado para revisar antes de publicar.

Solo se considera una ficha que ya tenía goles verificados a 90 minutos. PitchAPI debe devolver el partido terminado, los equipos local y visitante en ese orden (normalización y alias explícitos, nunca similitud difusa), hora en UTC con diferencia máxima de 30 minutos y el mismo marcador. Se descartan duplicados y discrepancias. Se suman los tiros de los dos tiempos reglamentarios, sin autogoles, prórroga ni penales de desempate. Para la calidad por tiro se usa el conteo de tiros de PitchAPI, no el de ESPN.

Cada entrada de xG conserva el ID ESPN, el ID PitchAPI, los clubes, el inicio y el marcador. La vista vuelve a validar estos campos antes de consumirla. Un dato sin cruce se muestra como ausente, no como cero. Goles y tiros observados continúan usando ESPN; los promedios explicitan el tamaño de muestra por fila.
