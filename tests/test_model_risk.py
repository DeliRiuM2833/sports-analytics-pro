import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from audit_model_history import instant
from update_model_risk import build,model_context,source_context,GOALS_VERSION
from update_model_shadow import digest


class ModelRiskTests(unittest.TestCase):
    def setUp(self):
        self.now=instant('2026-11-14T01:00:00Z');self.gid='2026020311'
        self.game=dict(id=int(self.gid),season=20262027,gameType=2,gameDate='2026-11-13',startTimeUTC='2026-11-14T03:00:00Z',homeTeam={'id':54},awayTeam={'id':18},neutralSite=False)
        self.schedule=dict(date='2026-11-13',games=[self.game])
        self.record=dict(game_id=self.gid,season=20262027,game_type=2,start_time_utc=self.game['startTimeUTC'],home_team_id=54,away_team_id=18,
            capture=dict(inputs={'context':{},'advanced':{}},rejections={'players':'unreadable_published_input: synthetic'},captured_at='2026-11-14T00:50:00Z'))
        self.registry=dict(games={self.gid:self.record})

    def test_absent_capture_and_ledger_are_unknown_not_zero_or_confidence(self):
        result=build(dict(games={}),self.schedule,{}, {},self.now)
        row=result['games'][self.gid]
        self.assertIsNone(row['input_refs'])
        self.assertIsNone(row['models']['goals']['training_games'])
        self.assertIsNone(row['models']['goals']['registered'])
        self.assertIsNone(result['confidence'])
        self.assertIsNone(row['quantified_absence_effect'])

    def test_partial_refs_remain_partial_and_no_numeric_risk_is_fabricated(self):
        result=build(self.registry,self.schedule,{}, {},self.now)
        row=result['games'][self.gid]
        self.assertEqual(row['input_refs'],['advanced','context'])
        self.assertIn('players',row['input_rejections'])
        self.assertIsNone(row['quantified_goalie_effect'])

    def test_projected_goalies_and_lineups_are_not_upgraded_by_agreement(self):
        pair=dict(game_id=self.gid,reference_start_time_utc=self.game['startTimeUTC'],status='pregame_snapshot',
            home=dict(team_id=54,status='projected',lineup_status='projected'),away=dict(team_id=18,status='projected',lineup_status='projected'))
        doc=dict(schema_version=1,mode='production',date='2026-11-13',updated_at=self.now.isoformat(),games={self.gid:pair})
        for name in ['goalie_starters','lineups']:
            result=source_context(doc,self.game,name,self.now)
            self.assertTrue(result['available'])
            self.assertEqual(result['home'],'projected');self.assertEqual(result['away'],'projected')
        doc['mode']='candidate_only'
        self.assertFalse(source_context(doc,self.game,'lineups',self.now)['available'])

    def test_sample_and_extrapolation_use_saved_prediction_not_a_current_replacement(self):
        model=dict(training_games=25);mid=digest(model)
        body=dict(model_version=GOALS_VERSION,model_id=mid,samples=dict(away=dict(games=17,minutes=800),home=dict(games=20,minutes=None)),extrapolation=[])
        entry=dict(prediction=body,prediction_sha256=digest(body),frozen=False,publication_status='awaiting_commit_verification')
        ledger=dict(schema_version=1,model_version=GOALS_VERSION,models={mid:model},games={self.gid:entry})
        result=model_context(ledger,self.gid,'goals')
        self.assertEqual(result['training_games'],25)
        self.assertEqual(result['samples']['away']['games'],17)
        self.assertIsNone(result['samples']['home']['minutes'])
        self.assertEqual(result['extrapolation'],0)
        ledger['games'][self.gid]['prediction']['samples']['away']['games']=100
        self.assertFalse(model_context(ledger,self.gid,'goals')['available'])

    def test_changed_fixture_preserves_unknown_context(self):
        self.record['start_time_utc']='2026-11-14T04:00:00Z'
        result=build(self.registry,self.schedule,{}, {},self.now)
        self.assertIsNone(result['games'][self.gid]['input_refs'])


if __name__=='__main__':unittest.main()
