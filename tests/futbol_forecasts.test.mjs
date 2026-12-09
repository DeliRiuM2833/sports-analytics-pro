import {test} from 'node:test';
import assert from 'node:assert/strict';
import {findForecast} from '../assets/js/futbol/forecasts.mjs';
const model='futbol-xg-localia-v1', start='2026-12-08T20:00:00Z';
const game={id:'9',start,home:{id:'a'},away:{id:'b'}};
const row={model,competition:'test',game_id:'9',start,teams:['a','b'],captured_at:'2026-12-08T19:00:00Z',
 expected:[1.2,1.1],markets:{p_1x2:[.4,.3,.3],over_2_5:.45,btts:.45,home_over_1_5:.3,away_over_1_5:.3,home_minus_1_5:.22,totals:{match:[.87,.71,.45,.30,.14,.07],home:[.71,.30,.11,.05],away:[.66,.30,.10,.03]}}};
const key='test:9:'+Date.parse(start)/1000;
const doc={schema_version:1,source:'model',model,forecasts:{[key]:row}};
test('solo muestra el pronóstico congelado para el partido exacto',()=>{
 assert.equal(findForecast(doc,'test',game)?.r,row);
 assert.equal(findForecast(doc,'test',{...game,start:'2026-12-08T20:10:00Z'}),null);
 assert.equal(findForecast(doc,'test',{...game,home:{id:'c'}}),null);
});
test('rechaza registros tardíos y probabilidades incoherentes',()=>{
 assert.equal(findForecast({...doc,forecasts:{[key]:{...row,captured_at:'2026-12-08T19:50:00Z'}}},'test',game),null);
 assert.equal(findForecast({...doc,forecasts:{[key]:{...row,markets:{...row.markets,p_1x2:[.5,.3,.3]}}}},'test',game),null);
});
