import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
// Import as an ES module without changing the repository's package configuration.
const source=readFileSync(new URL('../assets/js/matchup-health.js',import.meta.url),'utf8');
const {inspectMatchupData}=await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'));
assert.match(inspectMatchupData({}, {}, {date:'2026-11-12',games:[]}),/pendiente/);
assert.equal(inspectMatchupData({matchup_data_version:1,date:'2026-11-12'},{matchup_data_version:1,date:'2026-11-12'},{date:'2026-11-12',games:[]}), '');
assert.match(inspectMatchupData({matchup_data_version:1,date:'2026-11-11'},{matchup_data_version:1,date:'2026-11-12'},{date:'2026-11-12',games:[]}),/jornada/);
console.log('Estados de ampliación de matchup comprobados.');
const gid='2026020309';
const ids=['2026020001'];
const at={iceTime:3600,flurryAdjustedxGoalsFor:2,flurryAdjustedxGoalsAgainst:1,
  reboundsFor:0,reboundsAgainst:1,lowDangerShotsFor:3,lowDangerShotsAgainst:4,
  mediumDangerShotsFor:2,mediumDangerShotsAgainst:3,goalsFor:3,xGoalsFor:4,goalsAgainst:4,xGoalsAgainst:3};
const am={flurry_xgf_per60:2,flurry_xga_per60:1,rebounds_for_per60:0,rebounds_against_per60:1,
  low_danger_for_per60:3,low_danger_against_per60:4,medium_danger_for_per60:2,
  medium_danger_against_per60:3,gf_minus_xgf:-1,ga_minus_xga:1};
const bt={'5on4_seconds':600,'4on5_seconds':300,'5on4_goals':2,'4on5_goals':1,
  '5on4_xg':1.5,'4on5_xg':.5,'5on4_sog':5,'4on5_sog':3,
  '5on4_flurry_xg':1.2,'4on5_flurry_xg':.4,'5on4_rebounds':0,'4on5_rebounds':1,
  times_shorthanded:4,penalties_taken:5,penalties_drawn:3};
const bm={gf_5on4_per60:12,ga_4on5_per60:12,sog_for_5on4_per60:30,sog_against_4on5_per60:36,
  flurry_xgf_5on4_per60:7.2,flurry_xga_4on5_per60:4.8,rebounds_for_5on4_per60:0,
  rebounds_against_4on5_per60:12,gf_minus_xgf_5on4:.5,ga_minus_xga_4on5:.5,
  pk_opportunities_per_game:4,penalty_differential_per_game:-2};
const game={id:gid,startTimeUTC:'2026-11-12T17:00:00Z',awayTeam:{id:12},homeTeam:{id:55}};
const schedule={date:'2026-11-12',games:[game]};
function doc(t,m) {
  const pair={cutoff_exclusive:true,cutoff_start_time_utc:game.startTimeUTC};
  for(const [side,id] of [['away',12],['home',55]]) {
    pair[side]={team_id:id,periods:{}};
    for(const window of ['season','last10','last5'])
      pair[side].periods[window]={game_ids:[...ids],coverage_verified:true,totals:{...t},metrics:{...m}};
  }
  return {matchup_data_version:1,date:schedule.date,games:{[gid]:pair}};
}
const advanced=doc(at,am), special=doc(bt,bm);
assert.equal(inspectMatchupData(advanced,special,schedule),'');
special.games[gid].away.periods.last5.metrics.gf_5on4_per60=54;
assert.match(inspectMatchupData(advanced,special,schedule),/PP\/PK/);
special.games[gid].away.periods.last5.metrics.gf_5on4_per60=12;
advanced.games[gid].home.periods.last10.metrics.gf_minus_xgf=1;
assert.match(inspectMatchupData(advanced,special,schedule),/5v5/);
console.log('Se detectan denominadores PP incorrectos y diferencias con signo alterado.');
