import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import test_model_dataset as fixtures
from build_goals_candidate import goal_dataset
from build_totals_candidate import current_candidate, totals_dataset
from model_goals import fingerprint
from model_totals import category
from audit_model_history import instant
from test_model_totals import sample_rows


class TotalsDatasetTests(unittest.TestCase):
    def setUp(self):
        self.fixture=fixtures.DatasetTests();self.fixture.setUp();self.gid=self.fixture.gid

    def goals(self):
        return goal_dataset(self.fixture.registry,{},self.fixture.reader)

    def test_variables_reuse_verified_crossed_xg_and_rest(self):
        row=totals_dataset(self.goals())['rows'][0]
        self.assertEqual(row['x_totals'],[5.0,2])
        self.assertIsNone(row['total_goals']);self.assertIsNone(row['total_category'])

    def test_so_final_score_is_used_once(self):
        entry=self.fixture.entry
        entry['result']={k:entry[k] for k in ['game_id','start_time_utc','season','game_type','home_team_id','away_team_id']}
        label=entry['result'];label.update(home_final_score=3,away_final_score=2,home_win_including_ot_so=1,finish='SO',
            document_updated_at='2026-11-15T12:00:00Z',committed_at='2026-11-15T12:00:00Z',source='NHL schedule')
        publications={self.gid:dict(label_sha256=fingerprint(label),available_at='2026-11-15T12:01:00Z')}
        built=totals_dataset(goal_dataset(self.fixture.registry,publications,self.fixture.reader))
        self.assertEqual(built['rows'][0]['total_goals'],5)
        self.assertEqual(built['rows'][0]['total_category'],category(5))
        self.assertEqual(instant(built['rows'][0]['label_available_at']),instant('2026-11-15T12:01:00Z'))

    def test_missing_inputs_and_incomplete_coverage_are_retained_as_rejections(self):
        goals=self.goals();goals['rows'][0]['samples']['home']['rest_days']=None
        original=copy.deepcopy(goals)
        built=totals_dataset(goals)
        self.assertFalse(built['rows']);self.assertEqual(len(built['rejected']),1);self.assertEqual(goals,original)
        self.fixture.advanced['games'][self.gid]['home']['periods']['season']['coverage_verified']=False
        self.assertFalse(totals_dataset(self.goals())['rows'])

    def test_current_candidate_and_changed_fixture_or_started_game(self):
        future=totals_dataset(self.goals())['rows'][0]
        schedule=dict(date='2026-11-13',updated_at='2026-11-14T01:30:00Z',games=[copy.deepcopy(self.fixture.game)])
        report=current_candidate(sample_rows()+[future],schedule,instant('2026-11-14T01:30:00Z'))
        self.assertEqual(len(report['predictions']),1)
        self.assertEqual(report['predictions'][0]['game_id'],self.gid)
        schedule['games'][0]['homeTeam']['id']=99
        self.assertFalse(current_candidate(sample_rows()+[future],schedule,instant('2026-11-14T01:30:00Z'))['predictions'])
        schedule['updated_at']='2026-11-14T02:10:00Z'
        self.assertFalse(current_candidate(sample_rows()+[future],schedule,instant('2026-11-14T02:10:00Z'))['predictions'])


if __name__=='__main__':
    unittest.main()
