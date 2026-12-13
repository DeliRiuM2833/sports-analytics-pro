# Modelo NBA v0.2 con contexto (experimental)

Versión `nba-team-context-v0.2`. No reemplaza a la v0.1
(`nba-team-pace-efficiency-v0.1`) ni toca su historial: tiene su propio
registro inmutable (`data/nba/model_v02_registry/`), sus resultados
(`data/nba/model_v02_results/`) y su estado
(`data/nba/model_v02_status.json`). Cada registro guarda también el
pronóstico v0.1 calculado con los mismos insumos, para evaluar ambas
versiones en los mismos partidos, de forma prospectiva.

## Qué ajusta (en puntos esperados, ajustes pequeños y separados)

- **Bajas oficiales** (informe oficial NBA en `data/nba/context.json`):
  brecha on/off de temporada del jugador (ataque y defensa por separado,
  `data/nba/onoff.json`), escalada por:
  - la fracción de minutos que absorbe el reemplazo (minutos esperados de
    `data/nba/rotation.json` / 48; el rating "off" ya es el de las
    alineaciones sin él),
  - cuánto jugó en los partidos que forman la base v0.1 (55 % temporada +
    45 % últimos 10): una baja larga ya está dentro de la base y no se
    descuenta dos veces,
  - la probabilidad de faltar según el estado oficial: Out 100 %,
    Doubtful 75 %, Questionable 50 %, Probable 15 %,
  - un encogimiento de 0,25 porque el on/off crudo es ruidoso y está
    confundido por las alineaciones.
  Topes: brecha de rating ±15 por 100 posesiones, ±3 puntos por jugador
  en cada marcador y ±5 puntos de margen por equipo. Se exige un mínimo
  de 300 posesiones on y off, 8 minutos y 5 partidos; si no, el ajuste es
  cero y el registro dice por qué.
- **Descanso**: back-to-back −1,0 puntos de margen; tres partidos en
  cuatro días −0,4 adicional; 3 o más días de descanso +0,3.
- **Viaje/huso**: −0,15 puntos de margen por hora de cambio de huso desde
  el partido anterior (tope ±0,45), solo con 0–1 días de descanso; con
  más descanso se asume absorbido.

Descanso y viaje se aplican al margen, mitad a cada marcador. Sin bajas
ni contexto, el pronóstico v0.2 es idéntico al v0.1 (misma simulación de
6.000 y misma semilla; solo se mueven las medias).

## Captura y evaluación

Mismo patrón serio que la v0.1: captura prepartido (al menos 10 minutos
antes), registro inmutable con huella de insumos y prueba de publicación
(un único commit en `main` antes del inicio; sin prueba no se evalúa).
Si falta o está viejo el on/off o la rotación, la captura no se rompe:
ese componente queda en cero y el registro lo marca en
`adjustments.coverage`. La evaluación compara, en los mismos partidos,
v0.2 contra v0.1 y contra las referencias de siempre (moneda 50/50 y
promedios previos): Brier, MAE por equipo y MAE del total, más la
diferencia pareada v0.2 − v0.1 (negativo = v0.2 mejor).

## Qué quedó fuera y por qué

- **Quintetos confirmados**: a la hora de captura casi siempre son solo
  proyectados, no confirmados; usarlos mezclaría una proyección externa
  con el modelo. Se puede revisar si la captura se acerca al inicio.
- **Cuotas y props**: fuera por diseño, igual que en la v0.1.
- Los tamaños de ajuste son supuestos conservadores fijados a priori, no
  ajustados con los 27 partidos ya evaluados (eso sería sobreajustar).
  Se revisan solo con evaluación prospectiva acumulada.

Presentación experimental en la ficha del partido, sin recomendación de
apuesta ni activación de decisiones.
