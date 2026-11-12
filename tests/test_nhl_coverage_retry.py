"""Pruebas sintéticas del reintento, sin consultas a proveedores."""
import copy
from contextlib import redirect_stdout
from io import StringIO
import json
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from retry_nhl_coverage import FILES, PERIODS, plan, preserve_started, retry

NOW = datetime(2026, 11, 12, 20, tzinfo=timezone.utc)
DATE = '2026-11-12'


def fixture():
    games = [{'id': 2026020301 + index, 'startTimeUTC': f'2026-11-12T{hour}:00:00Z',
              'awayTeam': {'id': 1, 'abbrev': 'AAA'}, 'homeTeam': {'id': 2, 'abbrev': 'BBB'}}
             for index, hour in enumerate(('23', '22'))]
    schedule = {'date': DATE, 'games': games}
    docs = {}
    for name in FILES:
        data = {'schema_version': 1, 'date': DATE, 'updated_at': '2026-11-12T10:00:00Z',
                'coverage_verified': True, 'source': {'name': 'Fuente sintética'}, 'games': {}}
        for game in games:
            pair = {'game_id': str(game['id']), 'cutoff_exclusive': True,
                    'cutoff_date': DATE, 'status': 'ok', 'coverage_verified': True,
                    'reference_start_time_utc': game['startTimeUTC'],
                    'cutoff_start_time_utc': game['startTimeUTC'], 'observed_at': data['updated_at']}
            for side in ('away', 'home'):
                periods = {p: {'coverage_verified': True, 'sample_games': 4, 'requested_games': 5,
                               'situations': {s: {'coverage_verified': True, 'quality': {'danger': {'version': 1, 'coverage_verified': True}}} for s in ('all', '5on5', '4on5')}}
                           for p in PERIODS}
                pair[side] = {'team_id': game[f'{side}Team']['id'], 'periods': periods,
                              'goalies': {'77': {'name': 'Portero sintético', 'periods': copy.deepcopy(periods)}}}
            data['games'][str(game['id'])] = pair
        docs[name] = data
    return schedule, docs


def dirty(docs, name='advanced', gid='2026020301'):
    docs[name]['coverage_verified'] = False
    pair = docs[name]['games'][gid]
    pair['coverage_verified'] = False
    if name == 'goalies':
        pair['away']['goalies']['77']['periods']['last5']['situations']['all']['coverage_verified'] = False
    else:
        pair['away']['periods']['last5']['coverage_verified'] = False


def save(root, schedule, documents):
    data = root / 'data/nhl'; data.mkdir(parents=True)
    (data / 'schedule.json').write_text(json.dumps(schedule))
    for name, document in documents.items():
        (data / f'{name}.json').write_text(json.dumps(document))


class CoverageRetryTests(unittest.TestCase):
    def setUp(self):
        self.simulated_output = StringIO()
        capture = redirect_stdout(self.simulated_output)
        capture.__enter__()
        self.addCleanup(capture.__exit__, None, None, None)

    def test_complete_coverage_avoids_all_downloads_despite_small_sample(self):
        schedule, docs = fixture()
        self.assertFalse(any(item['needed'] for item in plan(schedule, docs, NOW).values()))

    def test_only_incomplete_file_is_selected(self):
        for name in FILES:
            schedule, docs = fixture(); dirty(docs, name)
            selected = plan(schedule, docs, NOW)
            self.assertEqual([n for n, value in selected.items() if value['needed']], [name])
            self.assertEqual(selected[name]['game_ids'], ['2026020301'])

    def test_counter_disagreements_do_not_trigger_a_retry(self):
        schedule, docs = fixture()
        docs['goalies']['source_discrepancy_count'] = 5
        for pair in docs['goalies']['games'].values():
            for p in pair['away']['goalies']['77']['periods'].values():
                p.update(counter_agreement=False, counter_mismatches={'2026020001': ['ongoal']})
        self.assertFalse(plan(schedule, docs, NOW)['goalies']['needed'])

    def test_missing_file_or_wrong_day_requires_retry(self):
        for replacement in (None, {'date': '2026-11-11'}, {}):
            schedule, docs = fixture(); docs['advanced'] = replacement
            self.assertTrue(plan(schedule, docs, NOW)['advanced']['needed'])

    def test_danger_incomplete_triggers_retry_without_masking_core_coverage(self):
        schedule, docs = fixture()
        sample = docs['goalies']['games']['2026020301']['away']['goalies']['77']['periods']['last5']['situations']['all']
        sample['quality']['danger']['coverage_verified'] = False
        self.assertTrue(docs['goalies']['coverage_verified'])
        self.assertTrue(plan(schedule, docs, NOW)['goalies']['needed'])
        merged = preserve_started('goalies', docs['goalies'], docs['goalies'], schedule, NOW)
        self.assertTrue(merged['coverage_verified'])
        self.assertFalse(merged['danger_coverage_verified'])

    def test_wrong_fixture_identity_or_cutoff_is_not_complete(self):
        for name in FILES:
            schedule, docs = fixture()
            docs[name]['games']['2026020301']['home']['team_id'] = 99
            self.assertTrue(plan(schedule, docs, NOW)[name]['needed'])
        schedule, docs = fixture()
        docs['special_teams']['games']['2026020301']['cutoff_start_time_utc'] = '2026-11-12T21:00:00Z'
        self.assertTrue(plan(schedule, docs, NOW)['special_teams']['needed'])

    def test_stale_calendar_and_duplicate_games_are_rejected(self):
        schedule, docs = fixture(); schedule['date'] = '2026-11-11'
        with self.assertRaises(ValueError): plan(schedule, docs, NOW)
        schedule, docs = fixture(); schedule['games'].append(copy.deepcopy(schedule['games'][0]))
        with self.assertRaises(ValueError): plan(schedule, docs, NOW)

    def test_past_missing_capture_does_not_cause_endless_downloads(self):
        schedule, docs = fixture()
        after = NOW + timedelta(days=1)
        schedule['date'] = after.date().isoformat()
        for name in FILES:
            docs[name] = None
        self.assertFalse(any(item['needed'] for item in plan(schedule, docs, after).values()))

    def test_partial_past_pair_does_not_retry_complete_future_pairs(self):
        schedule, docs = fixture(); dirty(docs, 'advanced')
        schedule['games'][0]['startTimeUTC'] = '2026-11-12T19:00:00Z'
        self.assertFalse(plan(schedule, docs, NOW)['advanced']['needed'])

    def test_started_capture_is_preserved_for_every_statistical_file(self):
        for name in FILES:
            schedule, docs = fixture()
            old = docs[name]; candidate = copy.deepcopy(old)
            candidate['games']['2026020301']['marker'] = 'nuevo posterior al inicio'
            old['games']['2026020301']['marker'] = 'captura original'
            finished = datetime(2026, 11, 12, 23, 1, tzinfo=timezone.utc)
            merged = preserve_started(name, old, candidate, schedule, finished)
            self.assertEqual(merged['games']['2026020301']['marker'], 'captura original')
            self.assertEqual(merged['coverage_retry_preserved']['2026020301']['observed_at'], old['updated_at'])
            again = preserve_started(name, merged, copy.deepcopy(candidate), schedule, finished + timedelta(minutes=20))
            self.assertEqual(again['coverage_retry_preserved'], merged['coverage_retry_preserved'])

    def test_no_historical_capture_is_created_when_old_is_missing(self):
        for name in FILES:
            schedule, docs = fixture()
            after = datetime(2026, 11, 12, 23, 1, tzinfo=timezone.utc)
            merged = preserve_started(name, None, docs[name], schedule, after)
            self.assertEqual(merged['games'], {})
            self.assertFalse(merged['coverage_verified'])

    def test_orchestrator_skips_provider_calls_and_leaves_complete_files_unchanged(self):
        schedule, docs = fixture()
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); save(root, schedule, docs)
            originals = {n: (root / f'data/nhl/{n}.json').read_bytes() for n in FILES}
            def fail(*_): self.fail('Una cobertura completa no debe descargar datos')
            self.assertEqual(retry(root, clock=lambda: NOW, runner=fail), 0)
            for name, data in originals.items():
                self.assertEqual((root / f'data/nhl/{name}.json').read_bytes(), data)

    def test_orchestrator_runs_only_selected_updater(self):
        schedule, docs = fixture(); healthy = copy.deepcopy(docs); dirty(docs, 'goalies')
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); save(root, schedule, docs); calls = []
            def run(target, script):
                calls.append(script)
                (target / 'data/nhl/goalies.json').write_text(json.dumps(healthy['goalies']))
            self.assertEqual(retry(root, clock=lambda: NOW, runner=run), 0)
            self.assertEqual(calls, ['update_goalies.py'])
            result = json.loads((root / 'data/nhl/goalies.json').read_text())
            self.assertTrue(result['coverage_verified'])

    def test_failed_child_restores_original_bytes_and_reports_failure(self):
        schedule, docs = fixture(); dirty(docs)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); save(root, schedule, docs)
            target = root / 'data/nhl/advanced.json'; original = target.read_bytes()
            def fail(root, script):
                target.write_text('{parcial')
                raise subprocess.CalledProcessError(1, ['actualizador sintético'])
            self.assertEqual(retry(root, clock=lambda: NOW, runner=fail), 1)
            self.assertEqual(target.read_bytes(), original)
            report = json.loads((root / 'diagnostics/nhl-coverage-retry.json').read_text())
            self.assertEqual(report['failures'], ['advanced'])

    def test_wrong_day_output_is_rejected_without_losing_previous_data(self):
        schedule, docs = fixture(); dirty(docs)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); save(root, schedule, docs)
            target = root / 'data/nhl/advanced.json'; original = target.read_bytes()
            def bad(root, script):
                value = copy.deepcopy(docs['advanced']); value['date'] = '2026-11-13'
                target.write_text(json.dumps(value))
            self.assertEqual(retry(root, clock=lambda: NOW, runner=bad), 1)
            self.assertEqual(target.read_bytes(), original)

    def test_file_still_incomplete_stays_visible_for_next_retry(self):
        schedule, docs = fixture(); dirty(docs)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); save(root, schedule, docs)
            self.assertEqual(retry(root, clock=lambda: NOW, runner=lambda *_: None), 0)
            report = json.loads((root / 'diagnostics/nhl-coverage-retry.json').read_text())
            self.assertEqual(report['results']['advanced']['pending_game_ids'], ['2026020301'])
            self.assertFalse(report['results']['advanced']['coverage_verified'])

    def test_mismatched_fixture_output_is_rejected(self):
        schedule, docs = fixture()
        bad = copy.deepcopy(docs['goalies'])
        bad['games']['2026020301']['home']['team_id'] = 999
        with self.assertRaisesRegex(ValueError, 'correspondencia'):
            preserve_started('goalies', docs['goalies'], bad, schedule, NOW)

    def test_unreadable_file_can_be_recovered_without_touching_healthy_files(self):
        schedule, docs = fixture()
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); save(root, schedule, docs)
            target = root / 'data/nhl/advanced.json'; target.write_text('{invalido')
            calls = []
            def run(root, script):
                calls.append(script)
                target.write_text(json.dumps(docs['advanced']))
            self.assertEqual(retry(root, clock=lambda: NOW, runner=run), 0)
            self.assertEqual(calls, ['update_advanced.py'])
            self.assertTrue(json.loads(target.read_text())['coverage_verified'])

    def test_start_crossing_during_download_preserves_existing_pregame_snapshot(self):
        schedule, docs = fixture(); dirty(docs)
        schedule['games'][0]['startTimeUTC'] = '2026-11-12T20:01:00Z'
        state = [NOW]
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); save(root, schedule, docs)
            old = copy.deepcopy(docs['advanced']['games']['2026020301'])
            def cross(root, script):
                result = copy.deepcopy(docs['advanced'])
                result['games']['2026020301']['marker'] = 'nuevo'
                (root / 'data/nhl/advanced.json').write_text(json.dumps(result))
                state[0] = NOW + timedelta(minutes=2)
            self.assertEqual(retry(root, clock=lambda: state[0], runner=cross), 0)
            result = json.loads((root / 'data/nhl/advanced.json').read_text())
            self.assertEqual(result['games']['2026020301'], old)
            self.assertFalse(result['coverage_verified'])


if __name__ == '__main__':
    unittest.main()
