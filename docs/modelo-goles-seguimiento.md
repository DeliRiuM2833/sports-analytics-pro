# Seguimiento prospectivo de goles finales

Modelo: `nhl-goals-final-context-5v5-v0.1`. Estado: experimental, validación
pendiente. Se conservan las definiciones de modelo-goles-v01.md: medias de
goles finales de local, visitante y total, incluyendo OT/SO. No se construyen
probabilidades de totales a partir de estas medias.

## Registro, versión y publicación

Se guarda la primera proyección elegible por partido y versión. No se
reemplaza siquiera antes del inicio: esta regla se fija antes de conocer el
resultado y evita seleccionar después la estimación que más convenga.

`data/nhl/model_goals_shadow.json` conserva el cuerpo y SHA-256 de la
proyección, identidad/horario, entradas y referencias, muestras, modelo,
hash/IDs de entrenamiento, versión de motor y dependencias, medias, las dos
referencias y avisos de extrapolación. Los modelos se guardan por hash.
Las cifras se vuelven a calcular desde sus parámetros para verificar que
coinciden con las guardadas. El objetivo no puede figurar en entrenamiento.

Se exige que la generación esté a más de 90 segundos del inicio, el calendario
sea vigente y la identidad coincida. No se rellenan partidos empezados desde
un artefacto retrospectivo. Los archivos del candidato anterior no se importan
como proyecciones publicadas.

La siguiente ejecución busca la primera aparición exacta del cuerpo en Git,
no la fecha de la última modificación administrativa del archivo. La fecha
del commit, con el margen de un segundo de su precisión, debe ser anterior
al inicio. Git proporciona evidencia temporal, no prueba criptográfica de
la llegada del push al servidor. Si se superan 1000 versiones por comprobar,
el script falla explícitamente en lugar de presuponer cobertura completa.

Al alcanzar el inicio se marca congelada. Su cuerpo no cambia al verificar
publicación o añadir un resultado. Un inicio observado antes de lo programado,
un aplazamiento o cambio de identidad/horario conservan la proyección y la
señalan para revisión. No se cuentan como casos válidos automáticamente.

## Resultado y evaluación

El resultado final proviene del registro NHL existente y se añade aparte.
Debe coincidir en partido, equipos, temporada, fase y horario; los goles son
enteros no negativos, sin empate. OT/SO exige diferencia de un gol. Un cambio
de marcador, aunque conserve el mismo ganador, señala revisión y mantiene
el resultado anterior. No se elimina el caso original ni se fuerza cobertura.

Solo se evalúan proyecciones congeladas con publicación prepartido comprobada,
modelo reproducible y resultado válido, sin incidencias de tiempo o resultado.
Esta evaluación prospectiva no incluye entrenamiento, simulaciones históricas
ni candidatos guardados después del encuentro.

Se reutiliza el MAE de local, visitante, ambos equipos y total, con las mismas
referencias de medias y medianas anteriores sobre idénticos casos. Se guardan
conteos reales desde cero. Los agregados siguen ausentes hasta 50 partidos
y diez jornadas; cumplir esos mínimos permite diagnósticos, no certifica un
modelo validado ni activa su presentación automáticamente.

## Página y programación

`data/nhl/model_goals_status.json` informa versión, fecha, conteos, evaluación
prospectiva y pendientes. Estado/Vigencia tiene una fila independiente de
Proyección de goles. Goles y Fiabilidad muestran conteos y MAE cuando corresponda,
con advertencias por archivo ausente, otra versión, discrepancia o falta de
vigencia. Un archivo ausente no representa cero proyecciones.

Las medias experimentales siguen ocultas en la ficha; no se confunden con
proyecciones validadas. Brier y calibración de totales, probabilidades,
confianza, intervalos y sensibilidad a porteros/bajas/roles permanecen pendientes.
El MAE del clasificador de ganador continúa como no aplicable y se distingue
del MAE del modelo de goles.

La actualización se añade al workflow existente de 15 minutos con el mismo
grupo de concurrencia. Se preservan calendario cada dos horas, actualización
diaria a las 06:00 de Caracas, consultas de porteros/alineaciones/bajas,
reintentos, cortes, capturas y Codespaces automático. El seguimiento de
ganador final conserva sus archivos y funcionamiento.

Para iniciar y comprobar: Actions → Activar seguimiento experimental de goles
NHL → main. Ejecuta pruebas de modelos y congelación, actualiza los dos
seguimientos, publica los registros y comprueba la interfaz. El artefacto
`seguimiento-goles-nhl` incluye estado, evaluación y capturas móviles.
Todas las pruebas y actualizaciones se ejecutan desde Actions.
