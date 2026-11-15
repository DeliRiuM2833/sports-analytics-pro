import copy
from datetime import timedelta
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from update_model_registry import accept_result, advance, fixture, instant, publication_valid, recover_history, resolve_results, status


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.now = instant('2026-11-14T01:00:00Z')
        self.game = dict(id=2026020310, startTimeUTC='2026-11-14T02:00:00Z', season=20262027, gameType=2,
                         gameState='FUT', gameScheduleState='OK', awayTeam={'id': 3}, homeTeam={'id': 23})
        self.schedule = dict(date='2026-11-13', updated_at='2026-11-14T01:00:00Z', games=[self.game])
        self.gid = str(self.game['id'])
        self.previous = dict(schema_version=1, registry_version=1, games={})
        self.evidence = {self.gid: ({'advanced': {**fixture(self.game), 'commit': 'a' * 40}}, {'players': 'source_missing'})}
        self.published = dict(commit='b' * 40, committed_at='2026-11-14T01:01:00Z')

    def candidate(self):
        return advance(self.previous, self.schedule, self.evidence, self.now)

    def final_game(self, home=3, away=2, finish='SO'):
        game = copy.deepcopy(self.game)
        game.update(gameState='OFF', periodDescriptor={'periodType': finish})
        game['homeTeam']['score'], game['awayTeam']['score'] = home, away
        return game

    def test_capture_keeps_partial_references_and_no_predictions(self):
        row = self.candidate()['games'][self.gid]
        self.assertEqual(row['capture']['inputs'], self.evidence[self.gid][0])
        self.assertEqual(row['capture']['rejections']['players'], 'source_missing')
        self.assertIsNone(row['prediction'])
        self.assertIsNone(row['capture_publication'])

    def test_freeze_keeps_capture_and_checks_actual_publication(self):
        old = self.candidate()
        snapshot = copy.deepcopy(old['games'][self.gid]['capture'])
        new = advance(old, self.schedule, {}, self.now + timedelta(hours=2), self.published)
        row = new['games'][self.gid]
        self.assertTrue(row['frozen'])
        self.assertEqual(row['capture'], snapshot)
        self.assertEqual(row['publication_status'], 'published_before_start')
        self.assertTrue(publication_valid(row))
        again = advance(new, self.schedule, self.evidence, self.now + timedelta(days=1), None)
        self.assertEqual(again['games'][self.gid]['capture'], snapshot)

    def test_late_publication_is_retained_and_flagged(self):
        late = dict(commit='b' * 40, committed_at='2026-11-14T02:00:00Z')
        row = advance(self.candidate(), self.schedule, {}, self.now + timedelta(hours=2), late)['games'][self.gid]
        self.assertFalse(publication_valid(row))
        self.assertEqual(row['publication_status'], 'late_or_unverified_publication')

    def test_missing_pregame_capture_is_not_rebuilt_after_start(self):
        row = advance(self.previous, self.schedule, self.evidence, self.now + timedelta(hours=2))['games'][self.gid]
        self.assertEqual(row['kind'], 'no_pregame_capture')
        self.assertIsNone(row['capture'])

    def test_early_live_freezes_only_existing_capture(self):
        old = self.candidate()
        self.game['gameState'] = 'LIVE'
        row = advance(old, self.schedule, {}, self.now + timedelta(minutes=5), self.published)['games'][self.gid]
        self.assertTrue(row['frozen'])
        self.assertEqual(row['capture'], old['games'][self.gid]['capture'])

    def test_last_90_seconds_do_not_replace_previous_capture(self):
        old = self.candidate()
        new = advance(old, self.schedule, {}, instant('2026-11-14T01:59:00Z'), self.published)
        self.assertEqual(new['games'][self.gid]['capture'], old['games'][self.gid]['capture'])

    def test_new_day_does_not_delete_earlier_games(self):
        old = self.candidate()
        new = advance(old, dict(date='2026-11-14', games=[]), {}, self.now + timedelta(days=1), self.published)
        self.assertIn(self.gid, new['games'])
        self.assertEqual(new['games'][self.gid]['capture'], old['games'][self.gid]['capture'])

    def test_fixture_changes_require_review_and_preserve_capture(self):
        old = self.candidate()
        self.game['startTimeUTC'] = '2026-11-15T02:00:00Z'
        row = advance(old, self.schedule, self.evidence, self.now, self.published)['games'][self.gid]
        self.assertTrue(row['fixture_change_detected'])
        self.assertEqual(row['start_time_utc'], '2026-11-14T02:00:00Z')
        self.assertEqual(row['capture'], old['games'][self.gid]['capture'])

    def test_recovery_does_not_fabricate_a_prospective_capture(self):
        report = dict(updated_at='2026-11-14T01:00:00Z', head='a' * 40, history_scan_complete_within_scope=True, counts={},
                      games=[dict(game_id=self.gid, input_evidence=self.evidence[self.gid][0], final_result=None)])
        recovered = recover_history(self.previous, report)
        row = recovered['games'][self.gid]
        self.assertEqual(row['kind'], 'recovered_inputs')
        self.assertIsNone(row['capture'])
        self.assertIsNone(row['prediction'])
        recovered['games'][self.gid]['review'] = 'Revisión conservada'
        self.assertEqual(recover_history(recovered, report)['games'][self.gid]['review'], 'Revisión conservada')

    def test_results_include_ot_and_so_without_changing_inputs(self):
        for finish in ('REG', 'OT', 'SO'):
            row = self.candidate()['games'][self.gid]
            capture = copy.deepcopy(row['capture'])
            self.assertTrue(accept_result(row, self.final_game(finish=finish), '2026-11-14T05:00:00Z', 'NHL'))
            self.assertEqual(row['result']['home_win_including_ot_so'], 1)
            self.assertEqual(row['capture'], capture)
            self.assertIsNone(row['prediction'])

    def test_conflicting_result_is_flagged_not_silently_overwritten(self):
        row = self.candidate()['games'][self.gid]
        accept_result(row, self.final_game(), '2026-11-14T05:00:00Z', 'NHL')
        self.assertFalse(accept_result(row, self.final_game(home=2, away=3), '2026-11-14T06:00:00Z', 'NHL'))
        self.assertEqual(row['result']['home_win_including_ot_so'], 1)
        self.assertIn('result_discrepancy', row)

    def test_wrong_identity_and_tied_final_cannot_be_results(self):
        row = self.candidate()['games'][self.gid]
        game = self.final_game()
        game['homeTeam']['id'] = 999
        with self.assertRaises(ValueError):
            accept_result(row, game, '2026-11-14T05:00:00Z', 'NHL')
        self.assertFalse(accept_result(row, self.final_game(home=2, away=2), '2026-11-14T05:00:00Z', 'NHL'))

    def test_network_errors_do_not_create_zero_results_and_are_throttled(self):
        record = self.candidate()
        schedule = dict(date='2026-11-14', games=[])
        calls = []
        def unavailable(url):
            calls.append(url)
            raise OSError('Temporalmente ausente')
        later = self.now + timedelta(hours=5)
        resolve_results(record, schedule, later, fetch=unavailable)
        row = record['games'][self.gid]
        self.assertIsNone(row['result'])
        self.assertIn('result_error', row)
        resolve_results(record, schedule, later + timedelta(minutes=15), fetch=unavailable)
        self.assertEqual(len(calls), 1)

    def test_status_separates_real_counts_from_missing_validation(self):
        view = status(self.candidate(), self.schedule, self.now)
        self.assertEqual(view['counts']['registered_games'], 1)
        self.assertEqual(view['counts']['with_final_result'], 0)
        self.assertIsNone(view['counts']['predictions_evaluated'])
        for key in ('brier_score', 'mae', 'calibration', 'confidence', 'model_version'):
            self.assertIsNone(view[key])


    def test_schedule_result_archives_previous_fetch_warning(self):
        record = self.candidate()
        row = record['games'][self.gid]
        row['result_error'] = 'Resultado final aún no disponible o discrepante; permanece pendiente.'
        row['last_result_check'] = '2026-11-14T04:00:00Z'
        capture = copy.deepcopy(row['capture'])
        schedule = dict(date='2026-11-14', updated_at='2026-11-14T05:00:00Z', games=[self.final_game()])
        calls = []
        resolve_results(record, schedule, instant('2026-11-14T05:00:01Z'), fetch=lambda url: calls.append(url))
        self.assertNotIn('result_error', row)
        self.assertEqual(row['result']['source'], 'NHL schedule')
        self.assertEqual(row['result_error_history'][0]['last_check'], '2026-11-14T04:00:00Z')
        self.assertEqual(row['capture'], capture)
        self.assertEqual(calls, [])
        self.assertEqual(status(record, schedule, instant('2026-11-14T05:00:01Z'))['counts']['result_errors'], 0)

    def test_old_resolved_warning_clears_on_next_day_without_rewriting_label(self):
        record = self.candidate()
        row = record['games'][self.gid]
        accept_result(row, self.final_game(), '2026-11-14T05:00:00Z', 'NHL schedule')
        row['result_error'] = 'Temporalmente pendiente antes del resultado final'
        row['last_result_check'] = '2026-11-14T04:00:00Z'
        label = copy.deepcopy(row['result'])
        capture = copy.deepcopy(row['capture'])
        resolve_results(record, dict(games=[]), instant('2026-11-15T12:00:00Z'))
        self.assertNotIn('result_error', row)
        self.assertEqual(row['result'], label)
        self.assertEqual(row['capture'], capture)
        self.assertIsNone(row['prediction'])
        self.assertEqual(len(row['result_error_history']), 1)
        resolve_results(record, dict(games=[]), instant('2026-11-15T12:15:00Z'))
        self.assertEqual(len(row['result_error_history']), 1)

    def test_missing_result_keeps_active_warning(self):
        record = self.candidate()
        row = record['games'][self.gid]
        row['result_error'] = 'Temporalmente ausente'
        resolve_results(record, self.schedule, self.now + timedelta(minutes=30))
        self.assertEqual(row['result_error'], 'Temporalmente ausente')
        self.assertIsNone(row['result'])
        self.assertNotIn('result_error_history', row)

    def test_conflicting_or_incompatible_label_does_not_hide_warning(self):
        for kind in ('discrepancy', 'different_team', 'future', 'winner'):
            record = self.candidate()
            row = record['games'][self.gid]
            accept_result(row, self.final_game(), '2026-11-14T05:00:00Z', 'NHL schedule')
            row['result_error'] = 'Requiere revisión'
            if kind == 'discrepancy':
                row['result_discrepancy'] = {'preserve_review': True}
            elif kind == 'different_team':
                row['result']['away_team_id'] = 999
            elif kind == 'future':
                row['result']['document_updated_at'] = '2026-11-16T12:00:00Z'
            else:
                row['result']['home_win_including_ot_so'] = 0
            before = copy.deepcopy(row['result'])
            resolve_results(record, dict(games=[]), instant('2026-11-15T12:00:00Z'))
            self.assertEqual(row['result_error'], 'Requiere revisión')
            self.assertEqual(row['result'], before)
            self.assertNotIn('result_error_history', row)

if __name__ == '__main__':
    unittest.main()
