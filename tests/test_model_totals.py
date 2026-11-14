import copy
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import unittest
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from audit_model_history import instant
from model_base import training_before
from model_totals import LINE_KEYS, aggregate_scores, category, fit, markets, predict, softmax, temporal_evaluation


def sample_rows(n=48):
    start = datetime(2026, 10, 1, 22, tzinfo=timezone.utc)
    rows = []
    for i in range(n):
        stamp = start + timedelta(days=i)
        total = (3, 5, 6, 9)[i % 4]
        rows.append(dict(game_id=str(2026020001 + i), season=20262027, game_type=2, y=1,
            start_time_utc=stamp.isoformat(), input_available_at=(stamp-timedelta(hours=2)).isoformat(),
            label_available_at=(stamp+timedelta(hours=3)).isoformat(), total_goals=total, total_category=category(total),
            x_totals=[4.0 + (i % 7) / 10, i % 5], sources={'synthetic_test_only':True}, label_evidence={'synthetic_test_only':True}))
    return rows


class TotalsTests(unittest.TestCase):
    def test_boundaries_include_final_goals_without_push_or_extra_so_goal(self):
        self.assertEqual([category(n) for n in [1,4,5,6,7,20]],[0,0,1,2,3,3])
        for invalid in [0,-1,None,True,4.5]:
            with self.assertRaises(ValueError):
                category(invalid)

    def test_missing_categories_and_short_training_are_pending_not_zero_probabilities(self):
        with self.assertRaisesRegex(ValueError,'Muestra insuficiente'):
            fit(sample_rows(39))
        rows=sample_rows()
        for row in rows:
            row['total_goals']=7;row['total_category']=3
        with self.assertRaisesRegex(ValueError,'cada categoría'):
            fit(rows)

    def test_coherent_nested_lines_and_complements(self):
        model=fit(sample_rows())
        prediction=predict(model,[4.3,2])
        self.assertAlmostEqual(sum(prediction['class_probabilities']),1)
        p=prediction['totals_probabilities']
        self.assertGreaterEqual(p['4.5']['over'],p['5.5']['over'])
        self.assertGreaterEqual(p['5.5']['over'],p['6.5']['over'])
        for key in LINE_KEYS:
            self.assertAlmostEqual(p[key]['over']+p[key]['under'],1)
            self.assertGreater(p[key]['over'],0);self.assertLess(p[key]['over'],1)
        self.assertIsNone(prediction['confidence'])
        self.assertIsNone(prediction['probability_interval'])

    def test_softmax_is_stable_and_does_not_silently_clip_saturation(self):
        for a,b in zip(softmax([1000,1001,1002,1003]),softmax([0,1,2,3])):
            self.assertAlmostEqual(a,b)
        with self.assertRaisesRegex(ValueError,'Saturación'):
            softmax([0,-10000,-10000,-10000])

    def test_training_only_scaling_constant_features_and_missing_values(self):
        rows=sample_rows()
        for row in rows:row['x_totals'][1]=0
        model=fit(rows);before=copy.deepcopy(model)
        prediction=predict(model,[4.7,1])
        self.assertTrue(prediction['extrapolation'])
        self.assertIn('combined_rest_days',model['constant_features'])
        self.assertEqual(model,before)
        with self.assertRaises(ValueError):predict(model,[None,0])
        with self.assertRaises(ValueError):predict(model,[4.5,True])

    def test_duplicates_and_training_fingerprint(self):
        rows=sample_rows();initial=fit(rows)['training_sha256']
        with self.assertRaisesRegex(ValueError,'duplicados'):fit(rows+[rows[0]])
        rows[0]['total_goals']=4
        self.assertNotEqual(initial,fit(rows)['training_sha256'])

    def test_incoherent_probability_vectors_are_rejected_before_scoring(self):
        row=dict(game_id='synthetic',target_day='2026-11-01',total_goals=5,
            totals_probabilities=markets([.25]*4),baseline_uniform=markets([.25]*4),baseline_constant=markets([.25]*4))
        row['totals_probabilities']['5.5']=dict(over=.95,under=.05)
        with self.assertRaisesRegex(ValueError,'no válidas'):
            aggregate_scores([row])

    def test_late_labels_same_day_and_other_season_do_not_enter_training(self):
        rows=sample_rows();cutoff=instant(rows[-1]['start_time_utc'])-timedelta(seconds=90)
        day=instant(rows[-1]['start_time_utc']).astimezone(ZoneInfo('America/Caracas')).date().isoformat()
        rows[0]['label_available_at']='2027-01-01T00:00:00Z';rows[1]['season']=20252026
        selected=training_before(rows,cutoff,day,20262027)
        self.assertTrue({rows[0]['game_id'],rows[1]['game_id'],rows[-1]['game_id']}.isdisjoint(r['game_id'] for r in selected))

    def test_retrospective_predictions_never_score_training(self):
        rows=sample_rows();evaluated=temporal_evaluation(rows)
        self.assertTrue(evaluated['predictions'])
        for p in evaluated['predictions']:
            model=next(m for m in evaluated['models'] if m['training_sha256']==p['training_sha256'])
            self.assertNotIn(p['game_id'],model['training_game_ids'])
            self.assertEqual(p['kind'],'retrospective_temporal_simulation_from_archived_inputs')
        self.assertIsNone(evaluated['evaluation']['brier_model'])

    def test_brier_is_binary_per_line_and_does_not_triple_sample(self):
        rows=[dict(game_id=str(i),target_day='2026-11-'+str(i%10+1).zfill(2),total_goals=7,
            totals_probabilities=markets([.25]*4),baseline_uniform=markets([.25]*4),baseline_constant=markets([.1,.2,.3,.4])) for i in range(50)]
        result=aggregate_scores(rows)
        self.assertEqual(result['n_oos'],50)
        for key,expected in zip(LINE_KEYS,[.0625,.25,.5625]):
            self.assertAlmostEqual(result['brier_model'][key],expected)
        self.assertIsNone(result['mae'])
        self.assertIsNone(result['confidence'])
        self.assertEqual(result['outcome_counts']['6.5'],dict(over=50,under=0))
        self.assertIsNone(result['calibration']['4.5'][0]['mean_predicted'])
        self.assertAlmostEqual(result['calibration']['4.5'][3]['mean_predicted'],.75)
        self.assertEqual(result['calibration']['4.5'][3]['observed_over_rate'],1)
        self.assertIsNone(aggregate_scores(rows[:49])['brier_model'])
        one_day=[{**r,'target_day':'2026-11-01'} for r in rows]
        self.assertIsNone(aggregate_scores(one_day)['brier_model'])
        with self.assertRaisesRegex(ValueError,'varias veces'):aggregate_scores(rows+[rows[0]])


if __name__=='__main__':
    unittest.main()
