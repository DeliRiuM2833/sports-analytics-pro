# Ganador NHL v0.2 recalibrado: corrección de intercepto sobre la v0.1

Estado: candidato experimental en seguimiento prospectivo. No se muestra en
la ficha del partido, no recomienda apuestas y no activa el centro de
decisiones, que sigue vacío. La v0.1 (`nhl-winner-context-5v5-v0.1`) no se
toca: conserva su código, su registro (`data/nhl/model_shadow.json`) y su
historial intactos.

## Evidencia del sesgo (2026-12-13)

Con 201 partidos y 26 jornadas evaluados prospectivamente, la v0.1 tiene
Brier 0,2487, apenas mejor que la moneda (0,2500) y mejor que solo-local
(0,2565), pero está mal calibrada hacia abajo para el local:

| Probabilidad media v0.1 | Partidos | Victorias reales del local |
| ---: | ---: | ---: |
| 33,8 % | 119 | 40,3 % |
| 46,5 % | 76 | 60,5 % |

En el total evaluado, la v0.1 predijo en promedio 38,7 % de victoria local
y el local ganó 48,3 %. Es un sesgo de nivel (intercepto), no de orden: el
modelo distingue algo mejor que la moneda, pero todo su rango está corrido
hacia abajo. La v0.1 solo usa el cruce xG 5v5 y la diferencia de descanso,
sin término de localía explícito; su intercepto libre se estima con
jornadas anteriores y viene subiendo a medida que crece el entrenamiento,
así que parte del sesgo puede ser de arranque de temporada. Por eso la
corrección no es un número fijo pegado para siempre, sino una capa que se
reestima en cada corte y se encoge hacia cero si el sesgo desaparece.

## Diseño

Versión nueva: `nhl-winner-recalibrated-v0.2`. Toma la probabilidad local
v0.1 ya generada para el partido y le suma un único desplazamiento en
escala logit (recalibración tipo Platt con pendiente fija en 1):

```
logit(p_v0.2) = logit(p_v0.1) + delta
```

- `delta` se estima por regresión logística de solo intercepto, con el
  logit v0.1 como offset y prior normal N(0; tau) con **tau = 0,35**, que
  encoge la corrección hacia cero. Tope duro: **|delta| ≤ 0,60** logit.
- Muestra mínima de calibración: **50 partidos y 10 jornadas**. Por debajo,
  `delta = 0` exacto y la v0.2 coincide con la v0.1. Sin base v0.1 válida
  no se inventa pronóstico: simplemente no se crea.
- La corrección es simétrica: si en el futuro la v0.1 sobreestimara al
  local, `delta` pasaría a negativo. No es un empujón fijo a favor del
  local, es una recalibración de nivel.

### Magnitud inicial

Con los 201 partidos evaluados hasta el 2026-12-13 (26 jornadas), el
primer `delta` sería **+0,344 logit** (el máximo sin penalizar sería
+0,402; el encogimiento lo deja en +0,344). Ejemplos de ese tamaño:

| p v0.1 | p v0.2 con delta +0,344 |
| ---: | ---: |
| 33,8 % | 41,8 % |
| 46,5 % | 55,1 % |
| 50,0 % | 58,5 % |

Vista previa con los datos reales del 2026-12-13 (sin publicar nada):
3 pronósticos v0.2 creados desde la base v0.1 vigente, todos con
delta +0,344 y muestra de calibración de 201 partidos / 26 jornadas.

## Cómo se evita la fuga

- Para cada pronóstico, la muestra de calibración solo incluye pronósticos
  v0.1 **congelados, publicados antes del inicio** (commit anterior al
  inicio), sin marcas de revisión, de la **misma temporada**, de
  **jornadas de Caracas anteriores** a la del partido objetivo y cuyo
  resultado ya estaba registrado (documento y commit) **antes del corte**
  de generación. El partido objetivo y su jornada nunca entran.
- Cada cuerpo de pronóstico guarda la huella SHA-256 de su muestra de
  calibración exacta (ids, probabilidades v0.1, resultados y horas de
  registro), el corte, `delta`, la probabilidad v0.1 y la referencia al
  pronóstico base. Cualquiera puede reproducir qué datos fijaron `delta`.
- Los 201 partidos que fijan el `delta` inicial **no** cuentan como
  evaluación de la v0.2. La evaluación es prospectiva desde la creación de
  esta versión: solo pronósticos v0.2 congelados y publicados antes del
  inicio, comparados contra la v0.1 **en los mismos partidos futuros**.
  No se presenta ninguna mejora retrospectiva como validación.
- Registro separado e inmutable (`data/nhl/model_winner_recalibrated.json`)
  con el mismo patrón de la v0.1: renovación antes del inicio solo si
  cambian la base o `delta`, congelación al iniciar, resultados adjuntos
  por separado sin alterar el cuerpo ni su hash, publicación tardía o sin
  verificar excluida de la evaluación, y detección de cuerpos modificados
  por hash. Estado en `data/nhl/model_winner_recalibrated_status.json`.

## Evaluación prospectiva

Mismos umbrales operativos que la v0.1 para mostrar agregados: 50 partidos
y 10 jornadas; por debajo, las métricas quedan en `null` («Validación
pendiente»). Se reportan Brier v0.2, v0.1, moneda y solo-local sobre los
mismos partidos, la diferencia pareada v0.2 − v0.1, medias predichas contra
frecuencia observada y calibración por intervalos. Alcanzar los umbrales
permite revisar un diagnóstico; no certifica calibración ni activa
recomendaciones. Si la v0.2 no le gana a la v0.1 en los partidos futuros,
se descarta o se revisa: el diseño no presupone que la corrección funcione.

## Operación

`scripts/nhl_winner_recalibrated.py` contiene la lógica pura (sin
dependencias nuevas; no usa scikit-learn) y
`scripts/update_nhl_winner_recalibrated.py` la captura: lee el registro
v0.1 del checkout de main, avanza el registro v0.2 y escribe su estado.
En local, `--preview` calcula sin escribir. La publicación la hace
`scripts/publish_nhl_winner_recalibrated.sh`, que commitea solo el
registro y el estado v0.2; ese commit es la prueba de publicación que la
siguiente ejecución verifica, igual que en la v0.1.

El workflow `.github/workflows/update-nhl-winner-recalibrated.yml` corre
cada 15 minutos desfasado del flujo en vivo (minutos 12, 27, 42 y 57, tras
el 7/22/37/52 que actualiza la base v0.1) y comparte el grupo de
concurrencia `nhl-data-update` para no empujar a main a la vez que los
demás flujos NHL. No se reutilizó el workflow en vivo existente porque su
lista de archivos a publicar es explícita y no incluye los archivos v0.2;
meter el registro v0.2 dentro de los archivos v0.1 habría mezclado
historiales, que es justo lo que se quiere evitar.
