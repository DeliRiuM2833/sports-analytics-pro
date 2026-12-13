import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
const source=readFileSync(new URL('../assets/js/core-score-health.js',import.meta.url));
const {inspectCoreScore,corePending,coreScoreDetail}=await import('data:text/javascript;base64,'+source.toString('base64'));
const d=JSON.parse(readFileSync(new URL('fixtures/core-score.json',import.meta.url)));
const base=JSON.parse(readFileSync(new URL('fixtures/model-ui.json',import.meta.url)));
const now=Date.parse(base.clock),schedule=base.schedule;
assert.equal(inspectCoreScore(d,schedule,now),corePending);
assert.match(inspectCoreScore(null,schedule,now),/no disponible/);
assert.match(inspectCoreScore(d,schedule,now+91*60000),/vigencia/);
// Detalle determinista: fresco incluye confianza; vencido usa el respaldo exacto.
assert.match(coreScoreDetail(d,schedule,now),/confianza: —/);
assert.equal(coreScoreDetail(d,schedule,now+91*60000),'Contexto, 5v5, capturas y validación pendientes de verificar.');
const bad=structuredClone(d);bad.counts.evaluated=1;assert.match(inspectCoreScore(bad,schedule,now),/inconsistentes/);
const fake=structuredClone(d);fake.evaluation.brier={model:{home_win:.1}};assert.match(inspectCoreScore(fake,schedule,now),/muestra insuficiente/);
const active=structuredClone(d);active.public_predictions_enabled=true;assert.match(inspectCoreScore(active,schedule,now),/sin comprobaciones/);
const wrong=structuredClone(d);wrong.games[String(schedule.games[0].id)].identity.away_team_id=999;assert.match(inspectCoreScore(wrong,schedule,now),/Identidad/);
const leak=structuredClone(d);leak.games[String(schedule.games[0].id)].published_forecast={prediction:{probabilities:{home_win:.63}}};assert.match(inspectCoreScore(leak,schedule,now),/sin revisión/);
console.log('Marcador base: identidades, muestras, fechas, ceros y bloqueo de salidas sin validación comprobados');
