from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))

from evaluate_goalie_candidate import goalie_snapshot, markdown_summary, paired_dataset, temporal_evaluation


def goalie_side(player_id, rate):
    games = ['2026020001', '2026020002', '2026020003']
    season = dict(coverage_verified=True, counter_agreement=True, sample_games=3,
                  game_ids=games, expected_game_ids=games)
    season['situations'] = {'5on5': dict(coverage_verified=True, sample_minutes=150,
        totals=dict(xGoals=6 + 2.5 * rate, goals=6, icetime=9000), metrics=dict(gsax_per60=rate))}
    return dict(goalies={player_id: dict(name='Portero de prueba', periods=dict(season=season))})


class GoalieSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.start = datetime(2026, 11, 10, 23, tzinfo=timezone.utc)
        capture = self.start - timedelta(minutes=15)
        source_time = capture - timedelta(minutes=5)
        self.refs = {source: dict(commit='a'*40, file_sha256='b'*64) for source in ('goalies', 'goalie_starters')}
        self.entry = dict(game_id='2026020999', start_time_utc=self.start.isoformat(),
                          capture=dict(captured_at=capture.isoformat(), inputs=self.refs))
        self.documents = {
            'goalies': (dict(calculation_version=2, time_unit='seconds'),
                        dict(home=goalie_side('101', .4), away=goalie_side('102', -.2)), source_time),
            'goalie_starters': (dict(updated_at=source_time.isoformat()),
                                dict(home=dict(identity_status='matched', status='confirmed', player_id=101),
                                     away=dict(identity_status='matched', status='projected', player_id=102)), source_time),
        }

    def read_checked(self, entry, source, reference, reader):
        self.assertEqual(reference, self.refs[source])
        return self.documents[source]

    @patch('evaluate_goalie_candidate.checked_source')
    def test_capture_without_lineup_and_preserve_evidence(self, checked):
        checked.side_effect = self.read_checked
        snapshot = goalie_snapshot(self.entry)
        self.assertEqual(snapshot['goalies']['home']['gsax60'], .4)
        self.assertEqual(snapshot['goalies']['away']['status'], 'projected')
        self.assertEqual(snapshot['sources'], self.refs)
        self.assertEqual(snapshot['input_available_at'], self.entry['capture']['captured_at'])

    @patch('evaluate_goalie_candidate.checked_source')
    def test_late_old_or_unmatched_goalie_is_excluded(self, checked):
        checked.side_effect = self.read_checked
        doc, pair, available = self.documents['goalie_starters']
        with self.subTest('publicación fuera del corte'):
            self.documents['goalie_starters'] = doc, pair, self.start - timedelta(seconds=90)
            with self.assertRaisesRegex(ValueError, 'corte'):
                goalie_snapshot(self.entry)
        self.documents['goalie_starters'] = doc, pair, available
        with self.subTest('titular desactualizado'):
            updated_at = doc['updated_at']
            doc['updated_at'] = (self.start - timedelta(hours=2)).isoformat()
            with self.assertRaisesRegex(ValueError, '90 minutos'):
                goalie_snapshot(self.entry)
            doc['updated_at'] = updated_at
        with self.subTest('titular sin resumen'):
            pair['away']['player_id'] = 103
            with self.assertRaisesRegex(ValueError, 'GSAx/60'):
                goalie_snapshot(self.entry)

    @patch('evaluate_goalie_candidate.goal_dataset')
    @patch('evaluate_goalie_candidate.checked_source')
    def test_compare_only_when_base_and_both_goalies_are_available(self, checked, base):
        checked.side_effect = self.read_checked
        game_id = self.entry['game_id']
        base.return_value = dict(rejected=[], rows=[dict(game_id=game_id, y=1, x=[.1, 0],
            start_time_utc=self.entry['start_time_utc'], input_available_at=self.entry['capture']['captured_at'],
            sources={})])
        registry = dict(games={game_id: self.entry})
        data = paired_dataset(registry, {})
        self.assertEqual(data['base_rows'], 1)
        self.assertAlmostEqual(data['rows'][0]['x'][2], .6)
        self.refs.pop('goalies')
        data = paired_dataset(registry, {})
        self.assertEqual(data['rows'], [])
        self.assertEqual(data['rejected'][0]['stage'], 'goalies')


def sample_rows():
    start = datetime(2026, 10, 1, 22, tzinfo=timezone.utc)
    rows = []
    for index in range(80):
        kickoff = start + timedelta(days=index//4, minutes=10*(index%4))
        outcome = index%2
        rows.append(dict(game_id=str(index), season=20262027, game_type=2, y=outcome,
            x=[(index//2)%3, 0, 1 if outcome else -1], start_time_utc=kickoff.isoformat(),
            input_available_at=(kickoff-timedelta(hours=1)).isoformat(),
            label_available_at=(kickoff+timedelta(hours=4)).isoformat(),
            goalie_snapshot=dict(goalies=dict(home=dict(status='confirmed'), away=dict(status='projected')))))
    return rows


class EvaluationTests(unittest.TestCase):
    def test_paired_variants_with_same_season_and_verified_label_cutoffs(self):
        rows = sample_rows()
        rows[0]['label_available_at'] = '2099-01-01T00:00:00Z'
        rows[1]['season'] = 20252026
        rows[-1]['input_available_at'] = rows[-1]['start_time_utc']
        report = temporal_evaluation(rows)
        forecasts = report['observations']
        self.assertGreaterEqual(len(forecasts), 50)
        self.assertTrue(all(o['game_id'] != rows[-1]['game_id'] for o in forecasts))
        self.assertEqual({m['n_oos'] for m in report['metrics'].values()}, {len(forecasts)})
        self.assertLess(report['metrics']['with_goalies']['brier_model'], report['metrics']['base']['brier_model'])
        self.assertEqual(report['goalie_status_counts'], {'at_least_one_projected': len(forecasts)})
        samples = {row['game_id']: row for row in rows}
        for fold in report['folds']:
            for gid in fold['training_game_ids']:
                self.assertNotIn(gid, {'0', '1'})
                self.assertLess(samples[gid]['label_available_at'], fold['training_cutoff'])
                self.assertEqual(samples[gid]['season'], fold['season'])
        summary = markdown_summary(dict(base_rows=len(rows), rows=rows, rejected=[]), report)
        self.assertIn('Porteros predicho / observado', summary)
        self.assertIn('Simulación histórica', summary)

    def test_small_sample_keeps_brier_absent(self):
        report = temporal_evaluation(sample_rows()[:12])
        self.assertIsNone(report['metrics']['with_goalies']['brier_model'])
        self.assertEqual(report['observations'], [])


if __name__ == '__main__':
    unittest.main()
