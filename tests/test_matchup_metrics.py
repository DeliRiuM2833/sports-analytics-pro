"""Pruebas de unidades, denominadores, cobertura y conservación prepartido."""
import copy
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from matchup_metrics import advanced_metrics, special_metrics, validate_special_row
from update_advanced import aggregate as advanced_aggregate, FIELDS
from update_special_teams import aggregate as special_aggregate, REPORTS
from retry_nhl_coverage import preserve_started


class MatchupTests(unittest.TestCase):
    def test_weighted_rates_and_signed_differences(self):
        rows=[]
        for i, (seconds,xg,flurry,goals) in enumerate([(600,1,.9,0),(1800,1,.8,3)]):
            row=dict.fromkeys(FIELDS,0.0)
            row.update(iceTime=seconds,xGoalsFor=xg,flurryAdjustedxGoalsFor=flurry,
                       goalsFor=goals,game_id=str(i),date='2026-11-01')
            rows.append(row)
        result=advanced_aggregate(rows,None)
        self.assertEqual(result['metrics']['xgf_per60'],3)
        self.assertEqual(result['metrics']['flurry_xgf_per60'],2.55)
        self.assertEqual(result['metrics']['gf_minus_xgf'],1)
        self.assertEqual(advanced_aggregate(rows[:1],None)['metrics']['gf_minus_xgf'],-1)

    def test_no_sample_is_not_zero(self):
        result=advanced_aggregate([],5)
        for key,value in advanced_metrics(result['totals']).items():
            self.assertIsNone(value,key)

    def sample(self, seconds=600):
        gid='2026020001'
        reports={name:{gid:{key:0.0 for key in fields.values()}} for name,fields in REPORTS.items()}
        reports['powerplay'][gid]={'pp_goals':9.0,'pp_opportunities':10.0}
        reports['penaltykill'][gid]={'pk_goals_against':1.0,'times_shorthanded':4.0}
        reports['penalties'][gid]={'penalties_taken':5.0,'penalties_drawn':3.0}
        money={('AAA',gid,sit):{'seconds':seconds,'xg':1.5 if seconds else 0,
                 'high_danger':0,'goals':2 if seconds else 0,'sog':5 if seconds else 0,
                 'flurry_xg':1.2 if seconds else 0,'rebounds':0}
               for sit in ['5on4','4on5']}
        return gid,reports,money

    def test_goals_and_minutes_from_same_situation(self):
        gid,reports,money=self.sample()
        result=special_aggregate([gid],5,reports,money,'AAA')
        m=result['metrics']
        self.assertEqual(m['pp_pct'],90)
        self.assertEqual(m['pk_pct'],75)
        self.assertEqual(m['gf_5on4_per60'],12)
        self.assertEqual(m['flurry_xgf_5on4_per60'],7.2)
        self.assertEqual(m['gf_minus_xgf_5on4'],.5)
        self.assertEqual(m['penalty_differential_per_game'],-2)
        self.assertEqual(m['pk_opportunities_per_game'],4)
        self.assertEqual(m['rebounds_for_5on4_per60'],0)

    def test_zero_minutes_and_partial_coverage(self):
        gid,reports,money=self.sample(0)
        result=special_aggregate([gid],5,reports,money,'AAA')
        self.assertTrue(result['coverage_verified'])
        self.assertIsNone(result['metrics']['gf_5on4_per60'])
        self.assertIsNone(result['metrics']['gf_minus_xgf_5on4'])
        del money[('AAA',gid,'4on5')]
        result=special_aggregate([gid],5,reports,money,'AAA')
        self.assertFalse(result['coverage_verified'])
        self.assertIsNone(result['totals'])
        self.assertTrue(all(v is None for v in result['metrics'].values()))

    def test_incompatible_events_fail(self):
        with self.assertRaises(ValueError):
            validate_special_row(dict(seconds=0,xg=1,high_danger=0,goals=0,sog=0,flurry_xg=0,rebounds=0))
        with self.assertRaises(ValueError):
            validate_special_row(dict(seconds=600,xg=1,high_danger=0,goals=3,sog=2,flurry_xg=1,rebounds=0))

    def test_daily_and_manual_keep_started_pair(self):
        gid='2026020309'
        game={'id':gid,'startTimeUTC':'2026-11-12T17:00:00Z',
              'awayTeam':{'id':12},'homeTeam':{'id':55}}
        schedule={'date':'2026-11-12','games':[game]}
        now=datetime(2026,11,12,18,tzinfo=timezone.utc)
        for name in ['advanced','special_teams']:
            pair={'game_id':gid,'cutoff_date':'2026-11-12','cutoff_exclusive':True,
                  'cutoff_start_time_utc':game['startTimeUTC'],
                  'away':{'team_id':12,'periods':{}},'home':{'team_id':55,'periods':{}}}
            for side in ['away','home']:
                pair[side]['periods']={window:{'coverage_verified':True,'metrics':{'sentinel':1}}
                                      for window in ['season','last10','last5']}
            old={'schema_version':1,'date':schedule['date'],'updated_at':'2026-11-12T15:00:00Z','games':{gid:pair}}
            new=copy.deepcopy(old)
            new['updated_at']='2026-11-12T18:00:00Z'
            new['games'][gid]['away']['periods']['last5']['metrics']['sentinel']=99
            result=preserve_started(name,old,new,schedule,now)
            self.assertEqual(result['games'][gid],old['games'][gid])
            no_old=preserve_started(name,None,new,schedule,now)
            self.assertNotIn(gid,no_old['games'])


if __name__=='__main__':
    unittest.main()
