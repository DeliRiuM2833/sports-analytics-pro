import copy
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from nhl_winner_recalibrated import (
    BASE_VERSION, MAX_ABS_DELTA, VERSION, advance, calibration_sample, digest,
    empty_ledger, evaluate, fit_delta, instant, make_status, recalibrate,
    valid_publication,
)

SEASON = 20262027


def base_entry(gid, start, p_home, y=None, *, frozen=True, published=True,
               result_committed=None):
    body = dict(game_id=gid, season=SEASON, game_type=2, start_time_utc=start,
                home_team_id=10, away_team_id=20, p_home=p_home, p_away=1 - p_home,
                baseline_equal=.5, baseline_home_only=.45, version=BASE_VERSION,
                training_sha256='d' * 64, model_id='e' * 64,
                generated_at=(instant(start) - timedelta(hours=5)).isoformat(),
                scope='final_including_ot_so', confidence=None)
    entry = dict(prediction=body, prediction_sha256=digest(body), frozen=frozen,
                 publication=(dict(commit='a' * 40,
                                   committed_at=(instant(start) - timedelta(hours=4)).isoformat())
                              if published else None),
                 publication_status='published_before_start' if published else 'awaiting',
                 result=None)
    if y is not None:
        committed = result_committed or (instant(start) + timedelta(hours=4)).isoformat()
        entry['result'] = dict(
            game_id=gid, season=SEASON, game_type=2, start_time_utc=start,
            home_team_id=10, away_team_id=20,
            home_final_score=3 if y else 2, away_final_score=2 if y else 3,
            home_win_including_ot_so=y,
            document_updated_at=committed, committed_at=committed)
    return entry


def biased_history(n=120, p_home=.39, home_rate=.5, start_day=datetime(2026, 11, 1, tzinfo=timezone.utc)):
    """Historial v0.1 sintético: predice bajo y el local gana más seguido."""
    games = {}
    wins = round(n * home_rate)
    for i in range(n):
        start = (start_day + timedelta(days=i // 6, hours=i % 6)).isoformat().replace('+00:00', 'Z')
        gid = f'hist{i:04d}'
        games[gid] = base_entry(gid, start, p_home, y=1 if i < wins else 0)
    return dict(schema_version=1, model_version=BASE_VERSION, games=games, models={})


def future_base(gid='future1', start='2026-12-20T00:00:00Z', p_home=.40):
    entry = base_entry(gid, start, p_home, y=None, frozen=False, published=False)
    entry['prediction']['generated_at'] = '2026-12-18T12:00:00+00:00'
    entry['prediction_sha256'] = digest(entry['prediction'])
    return entry


class RecalibrationMathTests(unittest.TestCase):
    def test_delta_zero_is_exactly_v01(self):
        self.assertEqual(recalibrate(.3376, 0.0), .3376)
        self.assertEqual(recalibrate(.9, 0.0), .9)

    def test_positive_delta_moves_home_probability_up_expected_magnitude(self):
        # Magnitud esperada con el sesgo observado: delta ~ +0.34 logit.
        self.assertAlmostEqual(recalibrate(.3376, .3441), .4183, places=3)
        self.assertAlmostEqual(recalibrate(.4649, .3441), .5507, places=3)
        self.assertGreater(recalibrate(.4, .3441), .4)

    def test_invalid_probability_or_delta_raises(self):
        for p in (0, 1, -0.1, 1.2, None, float('nan')):
            with self.assertRaises(ValueError):
                recalibrate(p, .3)
        with self.assertRaises(ValueError):
            recalibrate(.5, MAX_ABS_DELTA + .01)

    def test_fit_delta_positive_for_underpredicted_home(self):
        base = biased_history()
        rows = calibration_sample(base, target_game_id='future1',
                                  target_day='2026-12-19', season=SEASON,
                                  cutoff=instant('2026-12-19T12:00:00Z'))
        self.assertEqual(len(rows), 120)
        delta, summary = fit_delta(rows)
        self.assertEqual(summary['status'], 'penalized_intercept_only')
        self.assertGreater(delta, .25)
        self.assertLess(delta, .60)
        # Encogimiento: menor que el desplazamiento sin penalizar (~0.45).
        self.assertLess(delta, .45)
        self.assertGreater(recalibrate(.39, delta), .45)

    def test_fit_delta_negative_when_home_overpredicted(self):
        base = biased_history(p_home=.60, home_rate=.45)
        rows = calibration_sample(base, target_game_id='future1',
                                  target_day='2026-12-19', season=SEASON,
                                  cutoff=instant('2026-12-19T12:00:00Z'))
        delta, _ = fit_delta(rows)
        self.assertLess(delta, 0)
        self.assertLess(recalibrate(.60, delta), .60)

    def test_insufficient_sample_delta_zero_neutral(self):
        base = biased_history(n=30)
        rows = calibration_sample(base, target_game_id='future1',
                                  target_day='2026-12-19', season=SEASON,
                                  cutoff=instant('2026-12-19T12:00:00Z'))
        delta, summary = fit_delta(rows)
        self.assertEqual(delta, 0.0)
        self.assertEqual(summary['status'], 'insufficient_calibration_sample_delta_zero')
        self.assertEqual(recalibrate(.4, delta), .4)

    def test_delta_is_capped(self):
        base = biased_history(n=300, p_home=.10, home_rate=.95)
        rows = calibration_sample(base, target_game_id='future1',
                                  target_day='2026-12-19', season=SEASON,
                                  cutoff=instant('2026-12-19T12:00:00Z'))
        delta, summary = fit_delta(rows)
        self.assertEqual(delta, MAX_ABS_DELTA)
        self.assertTrue(summary['capped'])


class CalibrationSampleLeakageTests(unittest.TestCase):
    def setUp(self):
        self.cutoff = instant('2026-12-19T12:00:00Z')

    def sample_ids(self, base):
        rows = calibration_sample(base, target_game_id='future1',
                                  target_day='2026-12-19', season=SEASON,
                                  cutoff=self.cutoff)
        return {r['game_id'] for r in rows}

    def test_excludes_same_day_unpublished_unfrozen_and_late_result(self):
        base = biased_history(n=60)
        base['games']['same_day'] = base_entry('same_day', '2026-12-19T23:00:00Z', .4, y=1)
        base['games']['future1'] = base_entry('future1', '2026-12-10T00:00:00Z', .4, y=1)
        base['games']['unpublished'] = base_entry('unpublished', '2026-12-10T00:00:00Z', .4,
                                                  y=1, published=False)
        base['games']['unfrozen'] = base_entry('unfrozen', '2026-12-10T00:00:00Z', .4,
                                               y=1, frozen=False)
        base['games']['late_result'] = base_entry(
            'late_result', '2026-12-10T00:00:00Z', .4, y=1,
            result_committed='2026-12-20T00:00:00Z')
        other = base_entry('other_season', '2026-12-10T00:00:00Z', .4, y=1)
        other['prediction']['season'] = 20252026
        other['prediction_sha256'] = digest(other['prediction'])
        other['result']['season'] = 20252026
        base['games']['other_season'] = other
        ids = self.sample_ids(base)
        self.assertEqual(len(ids), 60)
        for excluded in ('same_day', 'future1', 'unpublished', 'unfrozen',
                         'late_result', 'other_season'):
            self.assertNotIn(excluded, ids)


class AdvanceTests(unittest.TestCase):
    def setUp(self):
        self.now = instant('2026-12-19T12:00:00Z')
        self.base = biased_history()
        self.base['games']['future1'] = future_base()
        self.pub = dict(commit='b' * 40, committed_at='2026-12-19T13:00:00Z')

    def create(self):
        return advance(empty_ledger(), self.base, self.now, None)

    def test_creates_separate_recalibrated_prediction_without_mutating_base(self):
        base_before = copy.deepcopy(self.base)
        ledger = self.create()
        self.assertEqual(self.base, base_before)
        entry = ledger['games']['future1']
        body = entry['prediction']
        self.assertEqual(body['version'], VERSION)
        self.assertEqual(body['base_version'], BASE_VERSION)
        self.assertEqual(body['p_home_v01'], .40)
        self.assertGreater(body['delta_logit'], .25)
        self.assertGreater(body['p_home'], body['p_home_v01'])
        self.assertEqual(body['calibration']['n'], 120)
        self.assertIsNone(entry['publication'])
        self.assertFalse(valid_publication(entry))
        self.assertEqual(ledger['latest_calibration']['delta_logit'], body['delta_logit'])

    def test_missing_or_invalid_base_creates_nothing(self):
        base = biased_history()
        broken = future_base('broken')
        broken['prediction']['p_home'] = None
        base['games']['broken'] = broken
        ledger = advance(empty_ledger(), base, self.now, None)
        self.assertEqual(ledger['games'], {})
        ledger = advance(empty_ledger(), dict(games={}), self.now, None)
        self.assertEqual(ledger['games'], {})

    def test_no_prediction_inside_90_second_margin_or_after_start(self):
        for now in ('2026-12-19T23:59:00Z', '2026-12-20T00:01:00Z'):
            ledger = advance(empty_ledger(), self.base, instant(now), None)
            self.assertNotIn('future1', ledger['games'])

    def test_unchanged_inputs_do_not_renew(self):
        first = self.create()
        second = advance(first, self.base, instant('2026-12-19T14:00:00Z'), self.pub)
        self.assertEqual(second['games']['future1']['prediction'],
                         first['games']['future1']['prediction'])
        self.assertEqual(second['games']['future1']['publication'], self.pub)

    def test_renewal_before_start_when_base_changes(self):
        first = self.create()
        self.base['games']['future1'] = future_base(p_home=.55)
        second = advance(first, self.base, instant('2026-12-19T14:00:00Z'), self.pub)
        body = second['games']['future1']['prediction']
        self.assertEqual(body['p_home_v01'], .55)
        self.assertIsNone(second['games']['future1']['publication'])

    def test_frozen_body_is_immutable_and_result_attaches_separately(self):
        first = self.create()
        original = copy.deepcopy(first['games']['future1']['prediction'])
        # La base se congela y llega el resultado; la v0.2 no se recalcula.
        self.base['games']['future1'] = base_entry(
            'future1', '2026-12-20T00:00:00Z', .40, y=1)
        frozen = advance(first, self.base, instant('2026-12-20T05:00:00Z'), self.pub)
        entry = frozen['games']['future1']
        self.assertTrue(entry['frozen'])
        self.assertEqual(entry['prediction'], original)
        self.assertEqual(entry['publication_status'], 'published_before_start')
        self.assertEqual(entry['result']['home_win_including_ot_so'], 1)
        self.assertEqual(len(evaluate(frozen)['observations']), 1)

    def test_late_publication_is_excluded_from_evaluation(self):
        first = self.create()
        self.base['games']['future1'] = base_entry(
            'future1', '2026-12-20T00:00:00Z', .40, y=1)
        late = dict(commit='c' * 40, committed_at='2026-12-20T00:00:00Z')
        frozen = advance(first, self.base, instant('2026-12-20T05:00:00Z'), late)
        self.assertEqual(frozen['games']['future1']['publication_status'],
                         'late_or_unverified_publication')
        self.assertEqual(evaluate(frozen)['observations'], [])

    def test_tampered_stored_prediction_is_detected(self):
        ledger = self.create()
        ledger['games']['future1']['prediction']['p_home'] = .99
        with self.assertRaises(ValueError):
            advance(ledger, self.base, self.now, None)

    def test_wrong_ledger_version_requires_migration(self):
        with self.assertRaises(ValueError):
            advance(dict(schema_version=1, model_version='otra', games={}),
                    self.base, self.now, None)


class EvaluationTests(unittest.TestCase):
    def test_paired_evaluation_against_v01_same_games(self):
        base = biased_history()
        ledger = empty_ledger()
        # 60 pronósticos v0.2 prospectivos sintéticos ya publicados y resueltos.
        for i in range(60):
            start = (datetime(2026, 12, 20, tzinfo=timezone.utc)
                     + timedelta(days=i // 6, hours=i % 6)).isoformat().replace('+00:00', 'Z')
            gid = f'future{i:03d}'
            base['games'][gid] = future_base(gid, start, p_home=.40)
        created = advance(ledger, base, instant('2026-12-19T12:00:00Z'), None)
        self.assertEqual(len(created['games']), 60)
        pub = dict(commit='b' * 40, committed_at='2026-12-19T13:00:00Z')
        for i in range(60):
            gid = f'future{i:03d}'
            start = base['games'][gid]['prediction']['start_time_utc']
            base['games'][gid] = base_entry(gid, start, .40, y=1 if i < 30 else 0)
        frozen = advance(created, base, instant('2027-01-05T00:00:00Z'), pub)
        report = evaluate(frozen)
        metrics = report['metrics']
        self.assertEqual(metrics['n_oos'], 60)
        self.assertIsNotNone(metrics['brier_recalibrated'])
        self.assertIsNotNone(metrics['brier_v01'])
        self.assertAlmostEqual(
            metrics['paired_brier_difference_recalibrated_minus_v01'],
            metrics['brier_recalibrated'] - metrics['brier_v01'])
        # Con p_v0.1=0.40 y 50 % de victorias locales, recalibrar hacia
        # arriba mejora el Brier en este escenario sintético.
        self.assertLess(metrics['brier_recalibrated'], metrics['brier_v01'])
        status = make_status(frozen, instant('2027-01-05T00:00:00Z'))
        self.assertEqual(status['validation_status'], 'Validación pendiente')
        self.assertEqual(status['counts']['scored'], 60)
        self.assertIn('centro de decisiones sigue vacío', status['note'])

    def test_aggregates_stay_null_below_minimum_sample(self):
        report = evaluate(empty_ledger())
        self.assertIsNone(report['metrics']['brier_recalibrated'])
        self.assertEqual(report['metrics']['n_oos'], 0)


if __name__ == '__main__':
    unittest.main()
