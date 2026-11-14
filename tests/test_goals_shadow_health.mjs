import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
const raw=readFileSync(new URL('../assets/js/goals-model-health.js',import.meta.url));
const {inspectGoalsStatus,inspectGoalsView,goalsStatusDetail,goalsPending}=await import(`data:text/javascript;base64,${raw.toString('base64')}`);
const now=Date.parse('2026-11-14T02:00:00Z'),schedule={date:'2026-11-13'};
const state={schema_version:1,phase:'shadow_goals_evaluation',model_version:'nhl-goals-final-context-5v5-v0.1',
  scope:'official_final_score_including_ot_so',date:schedule.date,updated_at:'2026-11-14T02:00:00Z',
  validation_status:'Validación pendiente',evaluation_kind:'prospective_published_predictions_only',
  counts:{registered:0,frozen:0,evaluated:0,publication_errors:0,review_cases:0},latest_training_games:23,
  confidence:null,prediction_interval:null,over_under_probabilities:null,
  evaluation:{n_oos:0,n_dates:0,mae_model:null,mae_baseline_mean:null,mae_baseline_median:null,brier:null,calibration:null,confidence:null,prediction_interval:null}};
const ledger={schema_version:1,model_version:state.model_version,scope:state.scope,updated_at:state.updated_at,games:{}};
assert.equal(inspectGoalsStatus(state,schedule,now),goalsPending);
assert.equal(inspectGoalsView(state,ledger,schedule,now).trusted,true);
assert.match(goalsStatusDetail(state,schedule,now),/evaluados: 0/);
assert.match(goalsStatusDetail(state,schedule,now),/MAE del total: —/);
assert.equal(inspectGoalsView(state,null,schedule,now).trusted,false);
const malformed=structuredClone(ledger);malformed.games.test=null;
assert.equal(inspectGoalsView(state,malformed,schedule,now).trusted,false);
assert.match(inspectGoalsStatus(null,schedule,now),/no disponible/);
assert.match(inspectGoalsStatus(state,schedule,now+91*60000),/sin renovar/);
const invented=structuredClone(state);invented.evaluation.mae_model={home:1,away:1,total:1,per_team:1};
assert.match(inspectGoalsStatus(invented,schedule,now),/muestra insuficiente/);
const wrong=structuredClone(state);wrong.counts.evaluated=1;
assert.match(inspectGoalsStatus(wrong,schedule,now),/inconsistentes/);
const retrospective=structuredClone(state);retrospective.evaluation_kind='retrospective';
assert.match(inspectGoalsStatus(retrospective,schedule,now),/no verificados/);
const probabilities=structuredClone(state);probabilities.over_under_probabilities={over:.6};
assert.match(inspectGoalsStatus(probabilities,schedule,now),/sin modelo/);
const enough=structuredClone(state);enough.counts={registered:50,frozen:50,evaluated:50,publication_errors:0,review_cases:0};
enough.evaluation.n_oos=50;enough.evaluation.n_dates=10;
for(const k of ['mae_model','mae_baseline_mean','mae_baseline_median'])enough.evaluation[k]={home:1,away:2,total:1,per_team:1.5};
assert.equal(inspectGoalsStatus(enough,schedule,now),goalsPending);
assert.match(goalsStatusDetail(enough,schedule,now),/MAE del total: 1.000/);
enough.evaluation.mae_model.per_team=0;
assert.match(inspectGoalsStatus(enough,schedule,now),/no verificable/);
console.log('Goles: conteos, vigencia, ausencias, MAE y separación prospectiva comprobados');
