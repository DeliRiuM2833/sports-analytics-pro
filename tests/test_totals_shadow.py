import copy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from test_model_totals import sample_rows
from model_totals import fit, predict, markets
from update_totals_shadow import advance, digest, empty_ledger, evaluate, instant, make_status, publication_evidence


class TotalsShadowTests(unittest.TestCase):
    def setUp(self):
        self.now = instant('2026-11-14T01:00:01Z')
        self.gid = '2026020311'
        self.ref = dict(game_id=self.gid, season=20262027, game_type=2, start_time_utc='2026-11-14T03:00:00Z', home_team_id=54, away_team_id=18)
        self.registry = dict(games={self.gid: {**self.ref, 'result': None}})
        self.game = dict(id=int(self.gid), season=20262027, gameType=2, startTimeUTC=self.ref['start_time_utc'],
            homeTeam={'id':54}, awayTeam={'id':18}, gameState='FUT', gameScheduleState='OK', neutralSite=False)
        self.schedule = dict(date='2026-11-13', games=[self.game])
        self.row = dict(game_id=self.gid, x_totals=[4.2,2], input_available_at='2026-11-14T00:30:00Z', sources={})
        self.model = fit(sample_rows(40))
        self.model.update(training_cutoff='2026-11-14T01:00:00Z', trained_at='2026-11-14T01:00:00Z')
        self.forecast = dict(game_id=self.gid, start_time_utc=self.ref['start_time_utc'], **predict(self.model,self.row['x_totals']),
            model_version=self.model['version'], training_sha256=self.model['training_sha256'], generated_at='2026-11-14T01:00:00Z',
            scope='official_final_total_including_ot_so')
        self.candidate = dict(predictions=[self.forecast], models=[self.model], issues=[], generated_at=self.forecast['generated_at'])

    def step(self, previous=None, now=None, publication=None):
        return advance(previous or empty_ledger(), self.registry, self.candidate, [self.row], self.schedule,
                       now or self.now, publication or {}, 'a'*40)

    def published(self, ledger, stamp='2026-11-14T02:00:00Z'):
        return {self.gid:dict(commit='b'*40, committed_at=stamp, prediction_sha256=ledger['games'][self.gid]['prediction_sha256'])}

    def result(self, home=3, away=2, finish='OT'):
        self.registry['games'][self.gid]['result'] = {**self.ref, 'home_final_score':home, 'away_final_score':away,
            'home_win_including_ot_so':int(home>away), 'finish':finish,
            'document_updated_at':'2026-11-14T05:00:00Z', 'committed_at':'2026-11-14T05:00:00Z'}

    def test_freeze_and_result_do_not_alter_body_or_hash(self):
        ledger = self.step()
        original = copy.deepcopy(ledger['games'][self.gid]['prediction'])
        original_hash = ledger['games'][self.gid]['prediction_sha256']
        self.result()
        frozen = self.step(ledger, instant('2026-11-14T05:01:00Z'), self.published(ledger))
        entry = frozen['games'][self.gid]
        self.assertTrue(entry['frozen'])
        self.assertEqual(entry['prediction'], original)
        self.assertEqual(entry['prediction_sha256'], original_hash)
        self.assertEqual(entry['result']['home_final_score'],3)
        scored = evaluate(frozen)
        self.assertEqual(len(scored['observations']),1)
        self.assertEqual(scored['metrics']['n_oos'],1)
        self.assertIsNone(scored['metrics']['brier_model'])

    def test_first_prediction_is_retained_even_before_start(self):
        ledger = self.step()
        self.forecast['generated_at'] = '2026-11-14T01:15:00Z'
        revised = self.step(ledger, instant('2026-11-14T01:15:01Z'), self.published(ledger))
        self.assertEqual(ledger['games'][self.gid]['prediction'], revised['games'][self.gid]['prediction'])

    def test_late_unverified_and_early_live_predictions_are_not_scored(self):
        ledger = self.step()
        self.result()
        for publications in ({}, self.published(ledger, '2026-11-14T03:01:00Z')):
            frozen = self.step(ledger, instant('2026-11-14T05:01:00Z'), publications)
            self.assertEqual(len(evaluate(frozen)['observations']),0)
        self.game['gameState'] = 'LIVE'
        early = self.step(ledger, instant('2026-11-14T01:30:00Z'), self.published(ledger))
        self.assertIn('timing_review',early['games'][self.gid])
        self.assertEqual(len(evaluate(early)['observations']),0)

    def test_no_backfill_from_old_artifact_after_start(self):
        late = self.step(now=instant('2026-11-14T03:01:00Z'))
        self.assertEqual(late['games'],{})

    def test_changed_score_with_same_winner_is_reviewed_and_original_preserved(self):
        ledger = self.step()
        self.result(3,1,'REG')
        frozen = self.step(ledger,instant('2026-11-14T05:01:00Z'),self.published(ledger))
        self.result(4,1,'REG')
        changed = self.step(frozen,instant('2026-11-14T05:15:00Z'))
        self.assertEqual(changed['games'][self.gid]['result']['home_final_score'],3)
        self.assertIn('result_review',changed['games'][self.gid])
        self.assertEqual(len(evaluate(changed)['observations']),0)

    def test_changed_fixture_and_discrepancies_are_excluded(self):
        ledger = self.step()
        self.result()
        self.game['startTimeUTC'] = '2026-11-14T04:00:00Z'
        changed = self.step(ledger,instant('2026-11-14T05:01:00Z'),self.published(ledger))
        self.assertIn('timing_review',changed['games'][self.gid])
        self.assertEqual(len(evaluate(changed)['observations']),0)

    def test_discrepant_or_future_dated_results_are_not_evaluated(self):
        ledger = self.step()
        self.result()
        self.registry['games'][self.gid]['result_discrepancy'] = {'synthetic_test_only':True}
        discrepant = self.step(ledger,instant('2026-11-14T05:01:00Z'),self.published(ledger))
        self.assertIn('result_review',discrepant['games'][self.gid])
        self.assertEqual(len(evaluate(discrepant)['observations']),0)
        self.registry['games'][self.gid].pop('result_discrepancy')
        future = self.step(ledger,instant('2026-11-14T04:00:00Z'),self.published(ledger))
        self.assertIn('result_review',future['games'][self.gid])
        self.assertEqual(len(evaluate(future)['observations']),0)

    def test_own_training_target_and_tampered_values_are_rejected(self):
        self.model['training_game_ids'][0] = self.gid
        with self.assertRaises(ValueError):
            self.step()
        self.setUp()
        ledger = self.step()
        body = ledger['games'][self.gid]['prediction']
        body['class_probabilities'] = [.1,.2,.3,.4]
        body['totals_probabilities'] = markets(body['class_probabilities'])
        ledger['games'][self.gid]['prediction_sha256'] = digest(body)
        with self.assertRaises(ValueError):
            self.step(ledger)

    def test_first_exact_publication_is_used_instead_of_last_metadata_edit(self):
        ledger = self.step()
        with patch('update_totals_shadow.git', return_value=('d'*40+'\n'+'c'*40+'\n').encode()), \
             patch('update_totals_shadow.read_git', side_effect=[(ledger,'1'*64,'2026-11-14T02:00:00Z'),
                                                               (ledger,'2'*64,'2026-11-14T05:00:00Z')]):
            found = publication_evidence(ledger)
        self.assertEqual(found[self.gid]['commit'],'c'*40)
        self.assertEqual(found[self.gid]['committed_at'],'2026-11-14T02:00:00Z')

    def test_status_keeps_real_zero_and_does_not_invent_metrics(self):
        state,evaluation = make_status(self.step(), self.schedule, self.now)
        self.assertEqual(state['counts']['registered'],1)
        self.assertEqual(state['counts']['evaluated'],0)
        self.assertIsNone(state['evaluation']['brier_model'])
        self.assertIsNone(state['confidence'])
        self.assertEqual(evaluation['kind'],'prospective_published_predictions_only')


if __name__ == '__main__':
    unittest.main()
