import test from 'node:test';
import assert from 'node:assert/strict';
import {decisionMarket,decisionReview} from '../assets/js/futbol/decisions.mjs';

const probabilities={
 p_1x2:[.5156,.2319,.2525],btts:.5555,home_minus_1_5:.2388,
 totals:{match:[.9,.8,.68,.48,.28,.1],home:[.82,.60,.38,.25],away:[.62,.35,.21,.09]},
};
const values=(market,params)=>decisionMarket(probabilities,market,params).map(g=>g.values.map(v=>v.percent));
test('resultado 1X2 suma 100 y coincide con redondeo de Pronósticos',()=>{
 assert.deepEqual(values('winner'),[[52,23,25]]);
});
test('líneas global, local y visita son independientes y complementarias',()=>{
 assert.deepEqual(values('match',{match:5}),[[10,90]]);
 assert.deepEqual(values('teams',{home:0,away:3}),[[82,18],[9,91]]);
 assert.deepEqual(values('teams',{home:3,away:0}),[[25,75],[62,38]]);
});
test('ambos marcan, hándicap y mercados sin modelo',()=>{
 assert.deepEqual(values('handicap'),[[24,76]]);assert.deepEqual(values('btts'),[[56,44]]);
 assert.deepEqual(values('unavailable'),[]);
});
test('la primera revisión no es una aprobación para recomendar',()=>{
 assert.match(decisionReview(null).progress,/Sin evaluación/);
 assert.equal(decisionReview({n:60,days:9,first_review:true}).progress,'Primer corte pendiente');
 const review=decisionReview({n:50,days:10,first_review:true});
 assert.equal(review.progress,'Primer corte disponible');assert.match(review.caption,/no activa/);
});
