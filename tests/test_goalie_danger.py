"""SV% MoneyPuck por peligro: fixtures sintéticos para GitHub Actions."""
import copy
import csv
import io
import json
import sys
import unittest
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from goalie_danger import (REQUIRED, danger_tier, download_shots, empty_bucket,
                           game_id, index_shots, summarize_danger)
from goalie_sources import index_moneypuck
from update_goalies import build, build_goalie

PID, GID = '7', '2026020001'


def shot(sid=1, event='SHOT', xg='.25', **changes):
    row = {'shotID': str(sid), 'season': '2026', 'game_id': '20001',
           'goalieIdForShot': PID, 'event': event, 'goal': str(int(event == 'GOAL')),
           'shotWasOnGoal': str(float(event in ('SHOT', 'GOAL'))), 'shotOnEmptyNet': '0',
           'xGoal': xg, 'homeSkatersOnIce': '5', 'awaySkatersOnIce': '5',
           'isHomeTeam': '0.0', 'period': '1', 'isPlayoffGame': '0'}
    return {**row, **changes}


def summary(low=(0, 0), medium=(0, 0), high=(0, 0), shots=0, goals=0):
    row = {'ongoal': shots, 'goals': goals}
    for tier, (attempts, conceded) in zip(('low', 'medium', 'high'), (low, medium, high)):
        row[tier + 'DangerShots'] = attempts
        row[tier + 'DangerGoals'] = conceded
    return row


def danger(rows, expected, situation='all', ids=None):
    ids = ids or [GID]
    index = index_shots(rows, '2026', {(PID, gid) for gid in ids})
    return summarize_danger(PID, ids, situation, {(GID, situation): expected}, index)


class GoalieDangerTests(unittest.TestCase):
    def test_xgoal_boundaries_are_exact(self):
        for xg, expected in [('0', 'low'), ('.079999', 'low'), ('.08', 'medium'),
                             ('.199999', 'medium'), ('.20', 'high'), ('1', 'high')]:
            self.assertEqual(danger_tier(xg), expected)
        for invalid in ('nan', 'Infinity', '-.1', '1.01', '', None):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                danger_tier(invalid)

    def test_goals_are_in_shots_on_goal_but_misses_are_not(self):
        rows = [shot(1), shot(2, 'GOAL'), shot(3, 'MISS'), shot(4, 'MISS')]
        result = danger(rows, summary(high=(4, 1), shots=2, goals=1))
        self.assertTrue(result['coverage_verified'])
        self.assertEqual(result['tiers']['high'], {'attempts': 4, 'shots_on_goal': 2,
                          'goals_against': 1, 'saves': 1, 'sv_pct': 50.0})

    def test_weighted_percentage_uses_summed_counts(self):
        gid2 = '2026020002'
        rows = [shot(1)] + [shot(10+i, 'GOAL' if i < 4 else 'SHOT', game_id='20002') for i in range(9)]
        index = index_shots(rows, '2026', {(PID, GID), (PID, gid2)})
        summaries = {(GID, 'all'): summary(high=(1, 0), shots=1),
                     (gid2, 'all'): summary(high=(9, 4), shots=9, goals=4)}
        result = summarize_danger(PID, [GID, gid2], 'all', summaries, index)
        self.assertEqual(result['tiers']['high']['sv_pct'], 60)
        self.assertEqual(result['tiers']['high']['saves'], 6)

    def test_zero_shots_on_goal_has_null_percentage_even_with_misses(self):
        result = danger([shot(1, 'MISS')], summary(high=(1, 0)))
        self.assertTrue(result['coverage_verified'])
        self.assertEqual(result['tiers']['high']['shots_on_goal'], 0)
        self.assertIsNone(result['tiers']['high']['sv_pct'])

    def test_verified_zero_situation_is_distinct_from_missing_summary(self):
        result = danger([], summary(), situation='4on5')
        self.assertTrue(result['coverage_verified'])
        self.assertEqual(result['status'], 'no_attempts')
        missing = summarize_danger(PID, [GID], '4on5', {}, {})
        self.assertFalse(missing['coverage_verified'])
        self.assertIn('missing_summary', missing['issues'][GID])
        self.assertIsNone(missing['tiers']['high']['shots_on_goal'])

    def test_no_appearances_is_not_a_zero_percent_performance(self):
        result = summarize_danger(PID, [], 'all', {}, None)
        self.assertTrue(result['coverage_verified'])
        self.assertEqual(result['status'], 'no_appearances')
        self.assertEqual(result['tiers']['high']['saves'], 0)
        self.assertIsNone(result['tiers']['high']['sv_pct'])

    def test_unavailable_shot_source_never_produces_rates(self):
        result = summarize_danger(PID, [GID], 'all', {(GID, 'all'): summary(high=(1, 0), shots=1)}, None)
        self.assertFalse(result['coverage_verified'])
        self.assertIsNone(result['tiers']['high']['sv_pct'])

    def test_empty_net_and_shootout_are_excluded(self):
        rows = [shot(1), shot(2, 'GOAL', shotOnEmptyNet='1', goalieIdForShot=''),
                shot(3, 'GOAL', period='5')]
        result = danger(rows, summary(high=(1, 0), shots=1))
        self.assertEqual(result['tiers']['high']['sv_pct'], 100)
        self.assertEqual(result['tiers']['high']['shots_on_goal'], 1)

    def test_zero_goalie_id_unattributed_miss_does_not_invalidate_other_shots(self):
        rows = [shot(1), shot(2, 'MISS', goalieIdForShot='0')]
        verified = danger(rows, summary(high=(1, 0), shots=1))
        self.assertEqual(verified['tiers']['high']['sv_pct'], 100)
        missing = danger(rows, summary(high=(2, 0), shots=1))
        self.assertFalse(missing['coverage_verified'])
        self.assertIsNone(missing['tiers']['high']['sv_pct'])
        with self.assertRaises(ValueError):
            index_shots([shot(goalieIdForShot='0')], '2026', {(PID, GID)})

    def test_regular_overtime_is_in_general_not_in_five_on_five(self):
        rows = [shot(1, period='4', homeSkatersOnIce='3', awaySkatersOnIce='3')]
        index = index_shots(rows, '2026', {(PID, GID)})
        self.assertIn((PID, GID, 'all'), index)
        self.assertNotIn((PID, GID, '5on5'), index)
        self.assertNotIn((PID, GID, '4on5'), index)

    def test_four_on_five_is_from_goalie_perspective_both_home_and_away(self):
        for home_shooter, home, away in [('0', '4', '5'), ('1', '5', '4')]:
            row = shot(isHomeTeam=home_shooter, homeSkatersOnIce=home, awaySkatersOnIce=away)
            index = index_shots([row], '2026', {(PID, GID)})
            self.assertIn((PID, GID, '4on5'), index)
            self.assertNotIn((PID, GID, '5on5'), index)
        own_powerplay = shot(isHomeTeam='0', homeSkatersOnIce='5', awaySkatersOnIce='4')
        self.assertNotIn((PID, GID, '4on5'), index_shots([own_powerplay], '2026', {(PID, GID)}))

    def test_target_game_and_other_goalie_are_not_indexed(self):
        rows = [shot(1), shot(2, goalieIdForShot='8'), shot(3, game_id='20099')]
        index = index_shots(rows, '2026', {(PID, GID)})
        self.assertEqual(set((pid, gid) for pid, gid, _ in index), {(PID, GID)})
        self.assertEqual(index[(PID, GID, 'all')]['high']['attempts'], 1)

    def test_short_and_full_nhl_game_ids_are_normalized_without_cross_season(self):
        self.assertEqual(game_id('20001', 2026), GID)
        self.assertEqual(game_id(GID, 2026), GID)
        for value in ('2025020001', '10001', 'ABC'):
            with self.assertRaises(ValueError): game_id(value, 2026)
        with self.assertRaises(ValueError):
            index_shots([shot(season='2025')], '2026', {(PID, GID)})

    def test_duplicate_shot_and_conflicting_flags_are_rejected(self):
        with self.assertRaisesRegex(ValueError, 'duplicado'):
            index_shots([shot(), shot()], '2026', {(PID, GID)})
        for changes in ({'shotWasOnGoal': '0'}, {'goal': '1'}, {'event': 'BLOCK'},
                        {'xGoal': 'NaN'}, {'isPlayoffGame': '1'}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                index_shots([shot(**changes)], '2026', {(PID, GID)})

    def test_same_shot_number_in_two_games_is_allowed(self):
        gid2 = '2026020002'
        index = index_shots([shot(), shot(game_id='20002')], '2026', {(PID, GID), (PID, gid2)})
        self.assertIn((PID, gid2, 'all'), index)

    def test_disagreement_in_any_summary_counter_masks_all_tier_rates(self):
        expected = summary(high=(1, 0), shots=1)
        for field in ('highDangerShots', 'highDangerGoals', 'ongoal', 'goals'):
            wrong = copy.deepcopy(expected); wrong[field] += 1
            result = danger([shot()], wrong)
            self.assertFalse(result['coverage_verified'])
            self.assertIn(field, result['issues'][GID])
            self.assertTrue(all(v['sv_pct'] is None and v['shots_on_goal'] is None for v in result['tiers'].values()))

    def test_missing_tier_counter_is_not_replaced_with_zero(self):
        expected = summary(high=(1, 0), shots=1); del expected['lowDangerGoals']
        self.assertFalse(danger([shot()], expected)['coverage_verified'])

    def test_bucket_output_is_whitelisted(self):
        row = shot(); row['private_unused_field'] = 'do not persist'
        index = index_shots([row], '2026', {(PID, GID)})
        self.assertNotIn('private_unused_field', repr(index))
        self.assertEqual(set(index[(PID, GID, 'all')]['high']), {'attempts', 'shots_on_goal', 'goals_against'})

    def test_download_parses_documented_zip_member_and_checks_columns(self):
        stream = io.StringIO(); writer = csv.DictWriter(stream, fieldnames=sorted(REQUIRED))
        writer.writeheader(); writer.writerow(shot())
        payload = io.BytesIO()
        with zipfile.ZipFile(payload, 'w', zipfile.ZIP_DEFLATED) as archive:
            archive.writestr('shots_2026.csv', stream.getvalue())
        class Response(io.BytesIO):
            headers = {'Last-Modified': 'Thu, 12 Nov 2026 08:40:31 GMT'}
            def geturl(self): return 'https://peter-tanner.com/moneypuck/downloads/shots_2026.zip'
        with patch('goalie_danger.open_moneypuck', return_value=Response(payload.getvalue())):
            index, metadata = download_shots('2026', {(PID, GID)})
        self.assertEqual(index[(PID, GID, 'all')]['high']['shots_on_goal'], 1)
        self.assertEqual(len(metadata['sha256']), 64)
        self.assertTrue(metadata['available'])

    def test_pipeline_keeps_same_windows_and_separates_core_and_danger_coverage(self):
        official = [{'player_id': PID, 'game_id': GID, 'date': '2026-11-01', 'started': True,
                     'seconds': 3600, 'shots_against': 2, 'goals_against': 1, 'opponent': 'BUF'}]
        rows = []
        for sit in ('all', '5on5', '4on5'):
            r = {'playerId': PID, 'gameId': GID, 'gameDate': '20261101', 'situation': sit,
                 'icetime': 300, 'xGoals': .75, **summary(high=(3, 1), shots=2, goals=1)}
            rows.append(r)
        shots = index_shots([shot(1), shot(2, 'GOAL'), shot(3, 'MISS')], '2026', {(PID, GID)})
        player = {'id': PID, 'name': 'Portero de prueba', 'headshot': None}
        result = build_goalie(player, official, index_moneypuck(rows), '2026-11-12', '2026020301', shots)
        for period in result['periods'].values():
            self.assertEqual(period['game_ids'], [GID])
            self.assertTrue(period['coverage_verified'])
            self.assertEqual(period['situations']['5on5']['quality']['danger']['tiers']['high']['sv_pct'], 50)
            # El resumen sintético declara tiros 4v5 inexistentes en el detalle.
            self.assertFalse(period['situations']['4on5']['quality']['danger']['coverage_verified'])
            self.assertIsNone(period['situations']['4on5']['quality']['danger']['tiers']['high']['sv_pct'])

    def test_started_snapshot_is_not_backfilled_with_new_danger_data(self):
        game = {'id': 2026020301, 'season': 20262027, 'startTimeUTC': '2026-11-12T23:00:00Z',
                'awayTeam': {'id': 1, 'abbrev': 'TBL'}, 'homeTeam': {'id': 2, 'abbrev': 'BUF'}}
        schedule = {'date': '2026-11-12', 'games': [game]}
        old_pair = {'game_id': str(game['id']), 'reference_start_time_utc': game['startTimeUTC'],
                    'cutoff_date': '2026-11-12', 'cutoff_exclusive': True, 'observed_at': '2026-11-12T22:00:00Z',
                    'status': 'ok', 'coverage_verified': True, 'frozen': False,
                    'away': {'team_id': 1, 'goalies': {}}, 'home': {'team_id': 2, 'goalies': {}}}
        old = {'games': {str(game['id']): old_pair}}
        result = build(schedule, [], {}, {}, {}, old, now=datetime(2026, 11, 13, 0, tzinfo=timezone.utc), shot_index={})
        pair = result['games'][str(game['id'])]
        self.assertTrue(pair['frozen'])
        self.assertNotIn('danger_version', pair)
        self.assertEqual(pair['observed_at'], old_pair['observed_at'])
        self.assertFalse(result['danger_coverage_verified'])


if __name__ == '__main__':
    unittest.main()
