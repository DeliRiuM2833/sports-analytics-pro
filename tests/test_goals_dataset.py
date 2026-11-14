import copy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import test_model_dataset as fixtures
from test_model_goals import sample_rows
from audit_model_history import instant
from build_goals_candidate import current_candidate, goal_dataset, registry_label_publications
from model_goals import fingerprint


class GoalDatasetTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.DatasetTests()
        self.fixture.setUp()
        self.gid = self.fixture.gid

    def add_label(self, finish='SO', home=3, away=2):
        entry = self.fixture.entry
        entry['result'] = {k: entry[k] for k in ('game_id', 'season', 'game_type', 'start_time_utc', 'away_team_id', 'home_team_id')}
        entry['result'].update(home_final_score=home, away_final_score=away, home_win_including_ot_so=int(home > away),
            finish=finish, document_updated_at='2026-11-15T12:00:00Z', committed_at='2026-11-15T12:00:00Z',
            observed_at='2026-11-15T12:00:01Z', source='https://api-web.nhle.com/v1/gamecenter/' + self.gid + '/boxscore')
        return {self.gid: dict(label_sha256=fingerprint(entry['result']), available_at='2026-11-15T12:15:01Z', commit='c' * 40)}

    def build(self, publications):
        return goal_dataset(self.fixture.registry, publications, self.fixture.reader)

    def test_final_ot_so_and_zero_are_taken_from_official_score_without_extra_goal(self):
        for finish, home, away in [('REG', 0, 3), ('OT', 3, 2), ('SO', 1, 0)]:
            publications = self.add_label(finish, home, away)
            row = self.build(publications)['rows'][0]
            self.assertEqual(row['goals'], dict(home=home, away=away))
            self.assertEqual(row['x_goals'], dict(home=[3.0, 2], away=[2.0, -2]))
            self.assertEqual(instant(row['label_available_at']), instant('2026-11-15T12:15:01Z'))

    def test_unpublished_or_changed_api_label_does_not_enter_training(self):
        publications = self.add_label()
        self.assertFalse(self.build({})['rows'])
        self.fixture.entry['result']['home_final_score'] = 4
        self.assertFalse(self.build(publications)['rows'])

    def test_api_label_publication_uses_first_exact_archived_result(self):
        self.add_label()
        empty = dict(updated_at='2026-11-15T12:10:00Z', games={})
        document = dict(updated_at='2026-11-15T12:15:00Z', games=copy.deepcopy(self.fixture.registry['games']))
        with patch('build_goals_candidate.git', return_value=('b'*40 + '\n' + 'a'*40 + '\n').encode()), \
             patch('build_goals_candidate.read_git', side_effect=[(empty, '1'*64, '2026-11-15T12:10:00Z'),
                                                                 (document, '2'*64, '2026-11-15T12:16:00Z')]):
            publication = registry_label_publications(self.fixture.registry)[self.gid]
        self.assertEqual(publication['commit'], 'b'*40)
        self.assertEqual(instant(publication['available_at']), instant('2026-11-15T12:16:01Z'))

    def test_incomplete_coverage_preserves_original_data_and_rejection(self):
        self.fixture.advanced['games'][self.gid]['home']['periods']['season']['coverage_verified'] = False
        original = copy.deepcopy(self.fixture.registry)
        result = self.build({})
        self.assertFalse(result['rows'])
        self.assertEqual(len(result['rejected']), 1)
        self.assertEqual(self.fixture.registry, original)

    def test_future_fixture_keeps_goals_absent(self):
        row = self.build({})['rows'][0]
        self.assertIsNone(row['goals'])
        self.assertIsNone(row['label_available_at'])

    def test_current_candidate_requires_matching_fixture_and_never_replaces_missing_goals(self):
        row = self.build({})['rows'][0]
        schedule = dict(date='2026-11-13', updated_at='2026-11-14T01:30:00Z', games=[copy.deepcopy(self.fixture.game)])
        report = current_candidate(sample_rows() + [row], schedule, instant('2026-11-14T01:30:00Z'))
        self.assertEqual(len(report['predictions']), 1)
        self.assertEqual(report['predictions'][0]['game_id'], self.gid)
        self.assertIsNone(report['predictions'][0]['over_under_probabilities'])
        self.assertIsNone(row['goals'])
        schedule['games'][0]['homeTeam']['id'] = 99
        changed = current_candidate(sample_rows() + [row], schedule, instant('2026-11-14T01:30:00Z'))
        self.assertFalse(changed['predictions'])
        self.assertTrue(changed['issues'])

    def test_new_candidate_does_not_generate_for_started_or_stale_games(self):
        schedule = dict(date='2026-11-13', updated_at='2026-11-14T02:10:00Z', games=[self.fixture.game])
        report = current_candidate([], schedule, instant('2026-11-14T02:10:00Z'))
        self.assertFalse(report['predictions'])
        self.assertTrue(report['issues'])
        schedule['updated_at'] = '2026-11-13T01:00:00Z'
        self.assertIn('Calendario no vigente', current_candidate([], schedule, instant('2026-11-14T01:00:00Z'))['issues'][0])


if __name__ == '__main__':
    unittest.main()
