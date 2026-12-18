import assert from "node:assert/strict";
import {selectBasicBackup, showBasicBackup} from "../assets/js/nhl-basic-backup.mjs";
const game = {id:1,startTimeUTC:"2026-12-18T18:00Z",awayTeam:{id:16},homeTeam:{id:9}};
const date = "2026-12-18";
const pair = {start:game.startTimeUTC,
  away:{team_id:16,team:"CHI",verified_games:["2"],expected:5,players:[
    {name:"Player",goalie:false,goals:1,assists:2,sog:3,games:1,seconds:800},
    {name:"Goalie",goalie:true,saves:24,shotsAgainst:25,games:1,seconds:3600}]},
  home:{team_id:9,team:"OTT",verified_games:[],expected:5,players:[]}};
const doc={schema_version:1,date,source:"NHL Gamecenter boxscore",games:{1:pair}};
assert.equal(selectBasicBackup(doc,game,date),pair);
assert.equal(selectBasicBackup(doc,game,"2026-12-17"),null);
assert.equal(selectBasicBackup(doc,{...game,awayTeam:{id:1}},date),null);
assert.equal(selectBasicBackup(doc,{...game,startTimeUTC:"2026-12-18T19:00Z"},date),null);
globalThis.document={createElement(tag){return {tag,textContent:"",children:[],append(...x){this.children.push(...x);}}}};
const fetchData = data => async url => ({ok:true, json:async()=>data[url.split("/").at(-1)]});
const allText = x=>[x.textContent,...x.children.flatMap(allText)].join(" ");
const freshGoalies={date,games:{1:{status:"ok"}}};
globalThis.fetch=fetchData({"players.json":null,"goalies.json":freshGoalies,"basic_backup.json":doc});
const mount=document.createElement("div");
await showBasicBackup({date},game,mount);
assert.match(allText(mount), /Estadísticas básicas de respaldo/);
assert.match(allText(mount), /CHI · 1\/5 partidos verificados/);
assert.match(allText(mount), /Player · 1 PJ · 1 G · 2 A · 3 tiros/);
assert.match(allText(mount), /Sin estadísticas verificadas/);
assert.doesNotMatch(allText(mount), /24\/25 paradas/);
globalThis.fetch=fetchData({"players.json":{date,games:{1:{status:"pregame_snapshot"}}},
  "goalies.json":freshGoalies,"basic_backup.json":doc});
const freshMount=document.createElement("div");
await showBasicBackup({date},game,freshMount);
assert.equal(freshMount.children.length,0);
console.log("NHL backup view checks passed");
