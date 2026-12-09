import fs from 'node:fs';
import assert from 'node:assert/strict';
import {compareHistory} from '../assets/js/futbol/performance.mjs';

const json=p=>JSON.parse(fs.readFileSync(p,'utf8'));
const context=json('data/futbol/context.json');
const a=json('data/futbol/history.json'), b=json(process.argv[2]);
const audit={before:0,after:0,fixtures:0,recovered:[],missing:[],legacyBefore:0,legacyAfter:0};
const xg=(history,code,g,side)=>Boolean(compareHistory({history},code,g,side,0,false)?.metrics?.xg?.n);
for(const [k,c] of Object.entries(context.competitions)){
 const old=a.competitions[k], current=b.competitions[k];
 assert.equal(current.season,old.season,'temporada distinta: '+k);
 assert.equal(current.league_id,old.league_id,'competición distinta: '+k);
 for(const [id,orig] of Object.entries(old.events)){
   if(orig.status==='verified'){
     const next=current.events[id];
     assert.equal(next?.status,'verified','ficha perdida: '+id);
     assert.deepEqual(next.metrics,orig.metrics,'métrica modificada: '+id);
   }
 }
 audit.legacyBefore+=a.legacy_review[k]?.recuperados??0;
 audit.legacyAfter+=b.legacy_review[k]?.recuperados??0;
 for(const g of c.games.filter(g=>g.state==='pre')){
   const p=xg(a,k,g,'home')&&xg(a,k,g,'away');
   const q=xg(b,k,g,'home')&&xg(b,k,g,'away');
   audit.fixtures++;audit.before+=Number(p);audit.after+=Number(q);
   const match={league:k,date:g.start,home:g.home.name,away:g.away.name};
   if(p&&!q)assert.fail('se perdió una cobertura: '+JSON.stringify(match));
   if(!p&&q)audit.recovered.push(match);
   if(!q)audit.missing.push(match);
 }
}
console.log(JSON.stringify(audit));
