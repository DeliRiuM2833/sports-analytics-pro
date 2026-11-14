import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
const raw = readFileSync(new URL('../assets/js/model-health.js', import.meta.url));
const {inspectModelStatus, modelStatusDetail} = await import(`data:text/javascript;base64,${raw.toString('base64')}`);
const now = Date.parse('2026-11-14T01:00:00Z'), schedule = {date:'2026-11-13'};
const data = {schema_version:1,registry_version:1,date:schedule.date,updated_at:'2026-11-14T01:00:00Z',
  phase:'history_accumulation',target:'winner_including_ot_so',model_version:null,brier_score:null,
  mae:null,calibration:null,confidence:null,counts:{registered_games:26,with_final_result:11,recovered_games:26,
    prospective_frozen:0,all_input_refs_and_result:0,result_errors:0,unverified_publications:0,fixture_changes:0,predictions_evaluated:null}};
assert.match(inspectModelStatus(data,schedule,now),/^Validación pendiente/);
assert.match(modelStatusDetail(data),/con resultado: 11/);
assert.match(modelStatusDetail(null),/registros: —/);
assert.match(inspectModelStatus(null,schedule,now),/pendiente de activar/);
assert.match(inspectModelStatus(data,schedule,now+91*60000),/sin renovar/);
for (const key of ['brier_score','mae','calibration','confidence','model_version']) {
  const changed=structuredClone(data); changed[key]=0;
  assert.match(inspectModelStatus(changed,schedule,now),/sin evaluación/);
}
const late=structuredClone(data);late.counts.unverified_publications=1;
assert.match(inspectModelStatus(late,schedule,now),/publicación/);
const missing=structuredClone(data);missing.counts.with_final_result=null;
assert.match(inspectModelStatus(missing,schedule,now),/no válidos/);
const inconsistent=structuredClone(data);inconsistent.counts.with_final_result=27;
assert.match(inspectModelStatus(inconsistent,schedule,now),/no válidos/);
console.log('Registro del modelo: pendientes, vigencia, conteos y métricas ausentes comprobados');

assert.match(modelStatusDetail(data),/Totales 4.5\/5.5\/6.5/);
assert.match(modelStatusDetail(data),/nhl-totals-final-context-5v5-v0.1/);

const unreadable=structuredClone(data);unreadable.counts.input_read_errors=1;
assert.match(inspectModelStatus(unreadable,schedule,now),/Entradas del registro no legibles/);
assert.match(modelStatusDetail(unreadable),/entradas no legibles: 1/);
const badReadCounter=structuredClone(data);badReadCounter.counts.input_read_errors=-1;
assert.match(inspectModelStatus(badReadCounter,schedule,now),/Contador de lectura/);
