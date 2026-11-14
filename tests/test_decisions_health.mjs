import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
const source=readFileSync(new URL('../assets/js/decisions-health.js',import.meta.url));
const {inspectDecisions,decisionsReady,decisionsPending,actionable}=await import('data:text/javascript;base64,'+source.toString('base64'));
const f=JSON.parse(readFileSync(new URL('../diagnostics/decision-test-fixture.json',import.meta.url)));
const now=Date.parse(f.clock);
assert.equal(inspectDecisions(f.view,f.schedule,now),decisionsReady);
assert.equal(actionable(f.view.data.candidates[0],f.schedule,now),true);
assert.equal(actionable(f.view.data.candidates[0],f.schedule,Date.parse(f.schedule.games[0].startTimeUTC)-90000),false);
for(const mutate of [
  v=>v.sources_match=false,
  v=>v.data.external_odds=true,
  v=>v.reviews.channels={},
  v=>v.data.candidates[0].minimum_odds='1.01',
  v=>v.data.candidates[0].probability=NaN,
  v=>v.data.candidates[0].model_version='different',
  v=>v.data.candidates[0].evidence.forecast_publication.committed_at=f.schedule.games[0].startTimeUTC,
  v=>v.data.counts.candidate_games=24,
  v=>v.decision_checks=null,
]){const v=structuredClone(f.view);mutate(v);assert.notEqual(inspectDecisions(v,f.schedule,now),decisionsReady);}
const pending=structuredClone(f.view);pending.data.candidates=[];pending.data.counts={candidates:0,candidate_games:0,enabled_channels:0};
for(const v of Object.values(pending.data.channels)){v.enabled=false;v.reason='Validación pendiente';}
assert.equal(inspectDecisions(pending,f.schedule,now),decisionsPending);
assert.match(inspectDecisions(null,f.schedule,now),/no disponible/);
assert.match(inspectDecisions(f.view,f.schedule,now+91*60000),/vigencia/);
const future=structuredClone(f.schedule);future.updated_at=new Date(now+6000).toISOString();assert.match(inspectDecisions(f.view,future,now),/vigencia/);
console.log('Centro de decisiones: publicación, precio, versiones, retirada de revisión, vigencia y conteos contrastados con datos sintéticos.');
