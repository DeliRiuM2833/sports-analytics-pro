# Fútbol: contexto y calendario (prueba)

La entrada es `futbol.html`. No existe una tarea automática de actualización ni se generan pronósticos. `data/futbol/context.json` es una captura manual de ESPN con tres competiciones piloto. El selector incluye las nueve; las seis restantes indican que aún no están conectadas y no sustituyen datos ausentes por ceros.

Actualizar una captura en local: `python scripts/update_futbol_context.py --date AAAA-MM-DD --pilot` (fecha de Caracas). Sin `--pilot`, el script intenta consultar las nueve competiciones. Se necesita validar por competición el historial, fases, escudos y límites de la fuente antes de activar ninguna actualización. La captura se reemplaza de forma atómica solo si todas las competiciones solicitadas devuelven partidos. No se guardan credenciales.

Los últimos 5/10 y las victorias/empates/derrotas de local o visitante se cuentan solo con finales previos al partido de esa misma competición y se muestra el tamaño de muestra. Descanso y carga se calculan con todos los finales previos disponibles en la captura. No son un historial exhaustivo. Viajes pendientes. Las tablas reflejan el momento de captura, no la tabla histórica a la fecha de un partido previo. Los datos de fase, hora, sede, global y escudos no se completan con conjeturas. Los marcadores no son en vivo.

Comprobaciones: `node --test tests/futbol_context.test.mjs`.
