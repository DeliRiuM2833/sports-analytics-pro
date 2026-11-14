from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from model_base import aggregate_scores, fit, instant, predict, temporal_evaluation, training_before


def sample_rows(n=24):
    first = datetime(2026, 10, 1, 20, tzinfo=timezone.utc)
    return [dict(game_id=str(2026020001+i), season=20262027, game_type=2,
                 start_time_utc=(first + timedelta(days=i)).isoformat(),
                 input_available_at=(first + timedelta(days=i, hours=-2)).isoformat(),
                 label_available_at=(first + timedelta(days=i, hours=3)).isoformat(),
                 x=[1.0 if i % 2 else -1.0, 0.0], y=i % 2) for i in range(n)]


class ModelBaseTests(unittest.TestCase):
    def test_model_learns_from_features_and_preserves_complement(self):
        model = fit(sample_rows())
        low, high = predict(model, [-1, 0]), predict(model, [1, 0])
        self.assertLess(low, high)
        self.assertGreater(low, 0)
        self.assertLess(high, 1)
        self.assertAlmostEqual(high + (1-high), 1)
        self.assertIn('rest_days_difference', model['constant_features'])
        self.assertNotIn('brier_score', model)

    def test_no_training_with_small_sample_one_class_or_duplicates(self):
        cases = [sample_rows(19), [dict(r, y=1) for r in sample_rows()], sample_rows()+[sample_rows()[0]]]
        for rows in cases:
            with self.assertRaises(ValueError):
                fit(rows)

    def test_missing_values_are_not_imputed_as_zero(self):
        rows = sample_rows()
        rows[0]['x'][0] = None
        with self.assertRaises(ValueError):
            fit(rows)
        model = fit(sample_rows())
        with self.assertRaises(ValueError):
            predict(model, [None, 0])

    def test_scaler_is_fitted_on_training_only(self):
        rows = sample_rows()
        model = fit(rows)
        means = list(model['means'])
        predict(model, [25, 0])
        self.assertEqual(model['means'], means)
        self.assertEqual(model['means'], [0.0, 0.0])

    def test_late_known_labels_and_same_day_games_do_not_enter_training(self):
        rows = sample_rows()
        cutoff = instant('2026-11-01T18:00:00Z')
        rows[0]['label_available_at'] = '2026-11-02T00:00:00Z'
        selected = training_before(rows, cutoff, '2026-11-01', 20262027)
        self.assertNotIn(rows[0]['game_id'], [r['game_id'] for r in selected])
        target_day = rows[-1]['start_time_utc'][:10]
        selected = training_before(rows, instant(rows[-1]['start_time_utc']), target_day, 20262027)
        self.assertNotIn(rows[-1]['game_id'], [r['game_id'] for r in selected])

    def test_other_seasons_and_playoffs_are_not_mixed(self):
        rows = sample_rows()
        rows[0]['season'] = 20252026
        rows[1]['game_type'] = 3
        selected = training_before(rows, instant('2026-11-01T18:00:00Z'), '2026-11-01', 20262027)
        self.assertEqual(len(selected), 22)

    def test_temporal_predictions_have_strictly_earlier_training_cutoff(self):
        result = temporal_evaluation(sample_rows())
        self.assertGreater(len(result['predictions']), 0)
        by_id = {r['game_id']: r for r in sample_rows()}
        for p in result['predictions']:
            self.assertLess(instant(p['training_cutoff']), instant(by_id[p['game_id']]['start_time_utc']))
            self.assertEqual(p['kind'], 'retrospective_temporal_simulation_from_archived_inputs')
        self.assertEqual(result['evaluation']['status'], 'Validación pendiente')
        self.assertIsNone(result['evaluation']['brier_model'])

    def test_small_oos_sample_has_no_published_metrics(self):
        result = aggregate_scores([dict(target_day='2026-11-01', p_home=.6, baseline_equal=.5, baseline_home_only=.5, y=1)])
        self.assertIsNone(result['brier_model'])
        self.assertIsNone(result['calibration'])
        self.assertIsNone(result['mae'])
        self.assertIsNone(result['confidence'])

    def test_binary_brier_uses_one_probability_per_game(self):
        rows = [dict(target_day='2026-11-' + str(i % 10 + 1).zfill(2), p_home=.75,
                     baseline_equal=.5, baseline_home_only=.5, y=1) for i in range(50)]
        result = aggregate_scores(rows)
        self.assertAlmostEqual(result['brier_model'], .0625)
        self.assertAlmostEqual(result['brier_equal'], .25)
        self.assertIsNone(result['mae'])
        self.assertNotEqual(result['status'], 'Modelo validado')


if __name__ == '__main__':
    unittest.main()
