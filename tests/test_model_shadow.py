import copy
import math
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from model_base import VERSION
from update_model_shadow import advance, evaluate, instant, make_status, valid_publication


class ShadowTests(unittest.TestCase):
    def setUp(self):
        self.now = instant('2026-11-14T01:00:01Z')
        self.gid = '2026020311'
        self.ref = dict(game_id=self.gid, season=20262027, game_type=2, start_time_utc='2026-11-14T03:00:00Z',
                        home_team_id=54, away_team_id=18)
        self.registry = dict(updated_at=self.now.isoformat(), games={self.gid:{**self.ref,'result':None}})
        self.schedule = dict(date='2026-11-13', games=[dict(id=int(self.gid), startTimeUTC=self.ref['start_time_utc'],
                                                          gameState='FUT', gameScheduleState='OK')])
        self.row = dict(game_id=self.gid,x=[0.0,0.0],feature_names=['net_xg_matchup_5v5','rest_days_difference'],
                        input_available_at='2026-11-14T00:30:00Z',sources={})
        self.model = dict(version=VERSION, training_sha256='d'*64, training_games=20,
                          training_game_ids=['historical'+str(i) for i in range(20)],
                          intercept=math.log(1.5), coefficients=[0.0,0.0], means=[0.0,0.0],scales=[1.0,1.0],
                          trained_at='2026-11-14T01:00:00Z',training_cutoff='2026-11-14T01:00:00Z',baseline_home_only=.5)
        self.forecast = dict(game_id=self.gid,start_time_utc=self.ref['start_time_utc'],p_home=.6,p_away=.4,
                             baseline_equal=.5,baseline_home_only=.5,version=VERSION,training_sha256='d'*64,
                             generated_at='2026-11-14T01:00:00Z',scope='final_including_ot_so',confidence=None)
        self.candidate = dict(generated_at='2026-11-14T01:00:00Z',models=[self.model],predictions=[self.forecast],issues=[])
        self.empty = dict(schema_version=1,model_version=VERSION,games={},models={})
        self.pub = dict(commit='a'*40,committed_at='2026-11-14T01:01:00Z')

    def create(self):
        return advance(self.empty,self.registry,self.candidate,[self.row],self.schedule,self.now,None,'b'*40)

    def no_candidates(self):
        return dict(generated_at=self.now.isoformat(),models=[],predictions=[],issues=[])

    def outcome(self, y=1):
        return {**self.ref,'home_final_score':3,'away_final_score':2,'home_win_including_ot_so':y,
                'document_updated_at':'2026-11-14T06:00:00Z','committed_at':'2026-11-14T06:00:00Z'}

    def freeze(self, old=None, publication=None):
        return advance(old or self.create(),self.registry,self.no_candidates(),[self.row],self.schedule,
                       instant('2026-11-14T06:01:00Z'),publication or self.pub,'b'*40)

    def test_first_capture_waits_for_actual_commit(self):
        entry=self.create()['games'][self.gid]
        self.assertIsNone(entry['publication'])
        self.assertFalse(valid_publication(entry))

    def test_result_attaches_without_changing_frozen_prediction(self):
        old=self.create()
        original=copy.deepcopy(old['games'][self.gid]['prediction'])
        self.registry['games'][self.gid]['result']=self.outcome()
        frozen=self.freeze(old)
        entry=frozen['games'][self.gid]
        self.assertTrue(entry['frozen'])
        self.assertTrue(valid_publication(entry))
        self.assertEqual(entry['prediction'],original)
        self.assertEqual(len(evaluate(frozen)['observations']),1)
        self.assertIsNone(evaluate(frozen)['metrics']['brier_model'])
        self.assertEqual(evaluate(frozen)['kind'],'prospective_published_predictions_only')

    def test_late_publication_does_not_count_as_prospective(self):
        old=self.create()
        self.registry['games'][self.gid]['result']=self.outcome()
        late=self.freeze(old,publication=dict(commit='a'*40,committed_at=self.ref['start_time_utc']))
        self.assertEqual(late['games'][self.gid]['publication_status'],'late_or_unverified_publication')
        self.assertEqual(evaluate(late)['observations'],[])

    def test_old_artifact_cannot_be_backfilled_after_start(self):
        later=instant('2026-11-14T03:01:00Z')
        ledger=advance(self.empty,self.registry,self.candidate,[self.row],self.schedule,later,None,'b'*40)
        self.assertEqual(ledger['games'],{})

    def test_90_second_margin_does_not_create_new_prediction(self):
        later=instant('2026-11-14T02:59:00Z')
        ledger=advance(self.empty,self.registry,self.candidate,[self.row],self.schedule,later,None,'b'*40)
        self.assertEqual(ledger['games'],{})

    def test_frozen_prediction_is_not_replaced_by_new_candidate(self):
        frozen=self.freeze()
        old=copy.deepcopy(frozen['games'][self.gid]['prediction'])
        self.candidate['predictions'][0]['p_home']=.9
        result=advance(frozen,self.registry,self.candidate,[self.row],self.schedule,instant('2026-11-15T06:00:00Z'),self.pub,'b'*40)
        self.assertEqual(result['games'][self.gid]['prediction'],old)

    def test_changed_body_or_model_is_detected(self):
        old=self.create();old['games'][self.gid]['prediction']['p_home']=.7
        with self.assertRaises(ValueError):
            self.freeze(old)
        old=self.create();next(iter(old['models'].values()))['intercept']=0
        with self.assertRaises(ValueError):
            self.freeze(old)

    def test_result_with_wrong_winner_is_not_scored(self):
        old=self.create()
        self.registry['games'][self.gid]['result']=self.outcome(y=0)
        result=self.freeze(old)
        self.assertIn('result_review',result['games'][self.gid])
        self.assertEqual(evaluate(result)['observations'],[])

    def test_rescheduled_fixture_keeps_original_and_requires_review(self):
        old=self.create()
        self.registry['games'][self.gid]['start_time_utc']='2026-11-15T03:00:00Z'
        result=self.freeze(old)
        self.assertIn('timing_review',result['games'][self.gid])
        self.assertEqual(result['games'][self.gid]['prediction']['start_time_utc'],self.ref['start_time_utc'])

    def test_early_live_does_not_certify_actual_start_time(self):
        old=self.create();self.schedule['games'][0]['gameState']='LIVE'
        result=advance(old,self.registry,self.no_candidates(),[self.row],self.schedule,
                       instant('2026-11-14T01:20:00Z'),self.pub,'b'*40)
        self.assertTrue(result['games'][self.gid]['frozen'])
        self.assertIn('timing_review',result['games'][self.gid])

    def test_target_cannot_enter_its_own_training_set(self):
        self.model['training_game_ids'][0]=self.gid
        with self.assertRaises(ValueError):
            self.create()

    def test_status_has_real_zero_scored_and_pending_metrics(self):
        ledger=self.create()
        state,evaluation=make_status(ledger,self.registry,self.schedule,self.now)
        self.assertEqual(state['phase'],'shadow_evaluation')
        self.assertEqual(state['counts']['shadow_predictions'],1)
        self.assertEqual(state['counts']['predictions_evaluated'],0)
        self.assertEqual(evaluation['metrics']['n_oos'],0)
        self.assertIsNone(state['brier_score'])
        self.assertIsNone(state['confidence'])


if __name__=='__main__':
    unittest.main()
