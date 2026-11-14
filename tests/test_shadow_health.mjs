import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
const raw=readFileSync(new URL('../assets/js/model-health.js',import.meta.url));
const {inspectModelStatus,modelStatusDetail}=await import(`data:text/javascript;base64,${raw.toString('base64')}`);
const now=Date.parse('2026-11-14T02:00:00Z'), schedule={date:'2026-11-13'};
const data={schema_version:1,registry_version:1,date:schedule.date,updated_at:'2026-11-14T02:00:00Z',
  target:'winner_including_ot_so',phase:'shadow_evaluation',shadow_schema_version:1,model_version:'nhl-winner-context-5v5-v0.1',
  validation_status:'Validación pendiente',mae:null,confidence:null,brier_score:null,calibration:null,
  counts:{registered_games:26,with_final_result:24,recovered_games:25,prospective_frozen:0,all_input_refs_and_result:0,
    result_errors:0,unverified_publications:0,fixture_changes:0,shadow_predictions:1,shadow_frozen:0,shadow_scored:0,
    predictions_evaluated:0,shadow_publication_errors:0,shadow_review_cases:0},
  evaluation:{n_oos:0,n_dates:0,brier_model:null,brier_equal:null,brier_home_only:null}};
assert.match(inspectModelStatus(data,schedule,now),/seguimiento experimental/);
assert.match(modelStatusDetail(data),/evaluados fuera de muestra: 0/);
assert.match(modelStatusDetail(data),/MAE: no aplica/);
const invented=structuredClone(data);invented.brier_score=.1;
assert.match(inspectModelStatus(invented,schedule,now),/muestra insuficiente/);
const stale=structuredClone(data);stale.counts.shadow_scored=1;
assert.match(inspectModelStatus(stale,schedule,now),/inconsistente/);
const late=structuredClone(data);late.counts.shadow_publication_errors=1;
assert.match(inspectModelStatus(late,schedule,now),/publicación/);
const confident=structuredClone(data);confident.confidence=9;
assert.match(inspectModelStatus(confident,schedule,now),/no verificadas/);
console.log('Seguimiento: ceros reales, muestra insuficiente, publicaciones y estado pendiente comprobados');
