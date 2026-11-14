import copy
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from audit_model_history import instant
from model_base import training_before
from model_goals import aggregate_scores, baselines, fit, predict, temporal_evaluation


def sample_rows(n=24):
    start = datetime(2026, 10, 1, 22, tzinfo=timezone.utc)
    result = []
    for i in range(n):
        stamp = start + timedelta(days=i)
        home, away = ((0, 2) if i % 2 == 0 else (4, 1))
        result.append(dict(game_id=str(2026020001 + i), season=20262027, game_type=2,
            start_time_utc=stamp.isoformat(), input_available_at=(stamp - timedelta(hours=2)).isoformat(),
            label_available_at=(stamp + timedelta(hours=3)).isoformat(), y=int(home > away),
            goals=dict(home=home, away=away), x_goals=dict(home=[2 + i / 100, i % 2], away=[2.5, -(i % 2)]),
            sources={'synthetic_test_only': True}, label_evidence={'synthetic_test_only': True}))
    return result


class GoalsTests(unittest.TestCase):
    def test_expected_total_is_sum_without_independence_or_probabilities(self):
        model = fit(sample_rows())
        prediction = predict(model, dict(home=[2.2, 0], away=[2.5, 0]))
        expected = prediction['expected_goals']
        self.assertGreater(expected['home'], 0)
        self.assertEqual(expected['total'], expected['home'] + expected['away'])
        self.assertIsNone(prediction['over_under_probabilities'])
        self.assertIsNone(prediction['confidence'])
        self.assertIsNone(prediction['prediction_interval'])

    def test_real_zero_goals_are_retained_and_missing_values_rejected(self):
        rows = sample_rows()
        self.assertEqual(fit(rows)['training_games'], len(rows))
        for bad in (None, -1, True, 1.5):
            changed = copy.deepcopy(rows)
            changed[0]['goals']['home'] = bad
            with self.assertRaises(ValueError):
                fit(changed)
        with self.assertRaises(ValueError):
            predict(fit(rows), dict(home=[None, 0], away=[2, 0]))

    def test_duplicate_targets_and_insufficient_training_rejected(self):
        rows = sample_rows()
        with self.assertRaisesRegex(ValueError, 'duplicados'):
            fit(rows + [rows[0]])
        with self.assertRaisesRegex(ValueError, 'mínimo operativo'):
            fit(rows[:19])

    def test_scaling_is_training_only_and_extrapolation_is_reported(self):
        model = fit(sample_rows())
        before = copy.deepcopy(model)
        prediction = predict(model, dict(home=[20, 10], away=[2.5, 0]))
        self.assertTrue(prediction['extrapolation'])
        self.assertEqual(model, before)
        self.assertIn('own_crossed_xg_5v5_per60', model['models']['away']['constant_features'])

    def test_goal_values_and_label_provenance_change_training_fingerprint(self):
        rows = sample_rows()
        original = fit(rows)['training_sha256']
        rows[0]['goals']['away'] = 3
        self.assertNotEqual(original, fit(rows)['training_sha256'])
        original = fit(rows)['training_sha256']
        rows[0]['label_evidence'] = {'different_commit': True}
        self.assertNotEqual(original, fit(rows)['training_sha256'])

    def test_median_reference_for_total_is_not_sum_of_medians(self):
        rows = sample_rows(21)
        for i, row in enumerate(rows):
            home, away = [(0, 4), (4, 0), (0, 1)][i % 3]
            row['goals'] = dict(home=home, away=away)
        reference = baselines(rows)['median']
        self.assertEqual(reference['total'], 4)
        self.assertEqual(reference['home'] + reference['away'], 1)

    def test_late_known_labels_other_seasons_and_same_day_are_excluded(self):
        rows = sample_rows()
        rows[0]['label_available_at'] = '2026-12-01T00:00:00Z'
        rows[1]['season'] = 20252026
        cutoff = instant(rows[-1]['start_time_utc']) - timedelta(seconds=90)
        selected = training_before(rows, cutoff, '2026-10-24', 20262027)
        self.assertEqual(len(selected), 21)
        self.assertTrue({rows[0]['game_id'], rows[1]['game_id'], rows[-1]['game_id']}.isdisjoint(r['game_id'] for r in selected))

    def test_temporal_folds_retain_training_ids_and_do_not_score_training(self):
        rows = sample_rows()
        evaluated = temporal_evaluation(rows)
        self.assertTrue(evaluated['predictions'])
        by_id = {r['game_id']: r for r in rows}
        for prediction in evaluated['predictions']:
            self.assertLess(instant(prediction['training_cutoff']), instant(by_id[prediction['game_id']]['start_time_utc']))
            model = next(m for m in evaluated['models'] if m['training_sha256'] == prediction['training_sha256'])
            self.assertNotIn(prediction['game_id'], model['training_game_ids'])
            self.assertEqual(prediction['kind'], 'retrospective_temporal_simulation_from_archived_inputs')
        self.assertIsNone(evaluated['evaluation']['mae_model'])

    def test_mae_units_and_denominators_on_identical_oos_cases(self):
        predictions = [dict(game_id=str(i), target_day='2026-11-' + str(i % 10 + 1).zfill(2),
            goals=dict(home=4, away=1), expected_goals=dict(home=3, away=2, total=5),
            baseline_mean=dict(home=2, away=2, total=4), baseline_median=dict(home=1, away=1, total=2)) for i in range(50)]
        report = aggregate_scores(predictions)
        self.assertEqual(report['mae_model'], dict(home=1, away=1, total=0, per_team=1))
        self.assertEqual(report['mae_baseline_mean'], dict(home=2, away=1, total=1, per_team=1.5))
        self.assertEqual(report['mae_baseline_median']['total'], 3)
        self.assertIsNone(report['brier'])
        self.assertIsNone(report['calibration'])
        self.assertIsNone(aggregate_scores(predictions[:49])['mae_model'])
        one_day = [{**r, 'target_day': '2026-11-01'} for r in predictions]
        self.assertIsNone(aggregate_scores(one_day)['mae_model'])
        with self.assertRaisesRegex(ValueError, 'dos veces'):
            aggregate_scores(predictions + [predictions[0]])


if __name__ == '__main__':
    unittest.main()
