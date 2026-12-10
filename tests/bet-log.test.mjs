import test from 'node:test';
import assert from 'node:assert/strict';
import {decimalUnits,metrics,net,empty,validate,mergeBackup,dayOK} from '../assets/js/bet-log-model.mjs';
const base={id:'t1',book:'real',sport:'nhl',market:'total',kind:'single',selection:'Partido · Menos de 6,5',
  placed:'2026-12-08',stake:1000,odds:19000,outcome:'won',settled:'2026-12-09',returned:null};

test('decimal, fechas y pagos usan centavos',()=>{
 assert.equal(decimalUnits('1,90',4),19000);
 assert.equal(decimalUnits('10.25',2),1025);
 assert.equal(net(base),900);
 assert.equal(net({...base,outcome:'adjusted',returned:500}),-500);
 assert.equal(net({...base,outcome:'void'}),0);
 assert.throws(()=>decimalUnits('10.250',2));
 assert.equal(dayOK('2026-02-30'),false);
});
test('ROI sin abiertas ni anuladas y libros separados',()=>{
 const d=validate({version:1,banks:{real:10000,sim:10000},entries:[
   base,{...base,id:'t2',outcome:'lost',sport:'nba',settled:'2026-12-10'},
   {...base,id:'t3',outcome:'void'},{...base,id:'t4',outcome:'pending',settled:null},
   {...base,id:'t5',book:'sim',outcome:'lost'}]});
 const m=metrics(d,'real');
 assert.equal(m.gain,-100);assert.equal(m.roi,-.05);assert.equal(m.pending,1000);assert.equal(m.closed,2);
 assert.equal(m.hit,.5);assert.equal(m.bank,9900);assert.equal(m.bankReturn,-.01);
 assert.equal(m.drawdown,1000/10900);assert.equal(metrics(d,'sim').roi,-1);
 const filtered=metrics(d,'real','nhl');assert.equal(filtered.roi,.9);assert.equal(filtered.bank,null);
 assert.equal(metrics(empty(),'real').roi,null);
});
test('respaldo no borra ni sobreescribe tickets existentes',()=>{
 const a={...empty(),entries:[base]}, b={...empty(),banks:{real:10000,sim:null},entries:[{...base,stake:2000},{...base,id:'t2'}]};
 const r=mergeBackup(a,b);
 assert.equal(r.added,1);assert.equal(r.kept,1);assert.equal(r.data.entries[0].stake,1000);assert.equal(r.data.banks.real,10000);
 assert.throws(()=>validate({...a,entries:[base,base]}));
 assert.throws(()=>validate({...a,entries:[{...base,settled:'2026-12-01'}]}));
});
