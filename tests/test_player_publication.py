import copy
import json
from pathlib import Path
import sys
import unittest
from datetime import timedelta

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from lineup_data import instant
from update_players import needs_retry, promote, valid_pair


class PublicationTests(unittest.TestCase):
    def setUp(self):
        self.fixture = json.loads((ROOT / 'tests/fixtures/players-ui.json').read_text())
        self.schedule, self.previous = self.fixture['schedule'], self.fixture['data']
        self.now = instant(self.fixture['clock'])
        self.candidate = copy.deepcopy(self.previous)
        self.candidate['mode'] = 'candidate_only'
        for pair in self.candidate['games'].values():
            pair['status'] = 'pregame_candidate'
        self.gid = str(self.schedule['games'][0]['id'])

    def test_partial_is_published_with_official_counts_and_nulls(self):
        result = promote(self.schedule, self.candidate, None, self.now + timedelta(seconds=1))
        self.assertEqual(result['mode'], 'production')
        self.assertTrue(result['structural_coverage_complete'])
        self.assertFalse(result['coverage_verified'])
        howden = result['games']['2026020311']['home']['players']['8479353']
        season = howden['periods']['season']['situations']['general']
        self.assertIsNotNone(season['totals']['shots'])
        self.assertIsNone(season['totals']['ixg'])
        self.assertIsNotNone(howden['periods']['last5']['situations']['general']['totals']['ixg'])

    def test_freeze_preserves_full_previous_side_and_timestamp(self):
        pair = self.previous['games'][self.gid]
        self.candidate['games'][self.gid]['away']['players'] = {}
        result = promote(self.schedule, self.candidate, self.previous, self.now + timedelta(days=1))
        actual = result['games'][self.gid]
        self.assertEqual(actual['away'], pair['away'])
        self.assertEqual(actual['observed_at'], pair['observed_at'])
        self.assertTrue(actual['frozen'])

    def test_no_poststart_backfill(self):
        game = self.schedule['games'][0]
        self.candidate['games'][self.gid]['observed_at'] = (instant(game['startTimeUTC']) + timedelta(seconds=1)).isoformat()
        result = promote(self.schedule, self.candidate, None, self.now + timedelta(days=1))
        self.assertEqual(result['games'][self.gid]['status'], 'no_pregame_snapshot')

    def test_early_live_only_uses_previous_published_capture(self):
        self.schedule['games'][0]['gameState'] = 'LIVE'
        result = promote(self.schedule, self.candidate, None, self.now + timedelta(seconds=1))
        self.assertEqual(result['games'][self.gid]['status'], 'no_pregame_snapshot')
        result = promote(self.schedule, self.candidate, self.previous, self.now + timedelta(seconds=1))
        self.assertEqual(result['games'][self.gid]['away'], self.previous['games'][self.gid]['away'])

    def test_bad_refresh_keeps_observation_time(self):
        self.candidate['games'][self.gid]['away']['players'] = {}
        result = promote(self.schedule, self.candidate, self.previous, self.now + timedelta(minutes=1))
        self.assertEqual(result['games'][self.gid]['observed_at'], self.previous['games'][self.gid]['observed_at'])
        self.assertIn('refresh_error', result['games'][self.gid])

    def test_scope_and_target_are_guarded(self):
        game = self.schedule['games'][0]
        pair = self.previous['games'][self.gid]
        self.assertTrue(valid_pair(pair, game))
        for mutate in [lambda p: p.update(cutoff_date='2026-11-14'), lambda p: p['away'].update(team_id=999)]:
            bad = copy.deepcopy(pair); mutate(bad)
            self.assertFalse(valid_pair(bad, game))
        for key, value in [('date', '2026-11-12'), ('calculation_version', 1)]:
            bad = copy.deepcopy(self.candidate); bad[key] = value
            with self.assertRaises(ValueError):
                promote(self.schedule, bad, None, self.now)

    def test_retry_differences_and_empty_appearances_are_not_download_loops(self):
        self.assertFalse(needs_retry(self.schedule, self.previous, self.now))
        bad = copy.deepcopy(self.previous)
        howden = bad['games']['2026020311']['home']['players']['8479353']
        howden['periods']['season']['situations']['general']['issues'][0]['reason'] = 'missing_moneypuck_row'
        self.assertTrue(needs_retry(self.schedule, bad, self.now))
        self.assertFalse(needs_retry(self.schedule, bad, self.now + timedelta(days=1)))
        self.assertTrue(needs_retry(self.schedule, None, self.now))

    def test_target_game_cannot_be_in_player_window(self):
        pair = self.previous['games'][self.gid]
        player = next(iter(pair['away']['players'].values()))
        player['periods']['last5']['situations']['general']['expected_game_ids'][0] = self.gid
        self.assertFalse(valid_pair(pair, self.schedule['games'][0]))


if __name__ == '__main__':
    unittest.main()
