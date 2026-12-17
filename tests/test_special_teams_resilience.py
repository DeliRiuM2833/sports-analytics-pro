"""Resiliencia de equipos especiales NHL ante fallos de la fuente oficial.

Si la API de la NHL no responde o rechaza la consulta, el actualizador
conserva special_teams.json anterior, avisa y termina sin error para no
bloquear porteros, titulares y alineaciones. Los errores de datos o de
validación siguen fallando en rojo.
"""
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from urllib.error import HTTPError, URLError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from update_special_teams import NhlSourceUnavailable, main, official

START = '2026-12-18T00:30:00Z'
GAME_ID = '2026020600'


def write_inputs(directory, previous=True):
    schedule = {
        'date': '2026-12-17',
        'games': [{
            'id': int(GAME_ID),
            'startTimeUTC': START,
            'awayTeam': {'id': 3, 'abbrev': 'NYR'},
            'homeTeam': {'id': 5, 'abbrev': 'PIT'},
        }],
    }

    def side(team_id, abbrev):
        return {
            'team_id': team_id,
            'abbrev': abbrev,
            'form': {
                'game_ids': [],
                'reference_game_id': GAME_ID,
                'reference_start_time_utc': START,
                'overall': {'played': 0},
                'recent_games': [],
            },
        }

    context = {
        'date': '2026-12-17',
        'updated_at': '2026-12-17T20:03:41Z',
        'games': {GAME_ID: {'away': side(3, 'NYR'), 'home': side(5, 'PIT')}},
    }
    (directory / 'schedule.json').write_text(json.dumps(schedule))
    (directory / 'context.json').write_text(json.dumps(context))
    if previous:
        (directory / 'special_teams.json').write_text(
            '{"updated_at": "2026-12-16T20:07:41Z", "games": {}}\n'
        )


def no_money(wanted):
    return {}, None


class OfficialSourceTests(unittest.TestCase):
    def test_http_rejection_is_source_unavailable(self):
        def opener(request, timeout=None):
            raise HTTPError(request.full_url, 400, 'Bad Request', None, None)

        with self.assertRaises(NhlSourceUnavailable):
            official(3, '202602', opener=opener)

    def test_no_response_is_source_unavailable(self):
        def opener(request, timeout=None):
            raise URLError('sin respuesta')

        with self.assertRaises(NhlSourceUnavailable):
            official(3, '202602', opener=opener)


class MainResilienceTests(unittest.TestCase):
    def run_main(self, directory, official_fn):
        output = io.StringIO()
        with redirect_stdout(output):
            main(directory, official_fn=official_fn, situational_fn=no_money)
        return output.getvalue()

    def test_source_failure_keeps_previous_file_and_warns(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            write_inputs(directory)
            before = (directory / 'special_teams.json').read_bytes()

            def down(team_id, prefix):
                raise NhlSourceUnavailable('NHL rechazó la consulta: HTTP 400')

            output = self.run_main(directory, down)

            self.assertEqual(
                (directory / 'special_teams.json').read_bytes(), before
            )
            self.assertIn('::warning::', output)
            self.assertIn('Se conserva special_teams.json anterior', output)

    def test_validation_error_still_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            write_inputs(directory)
            before = (directory / 'special_teams.json').read_bytes()

            def broken(team_id, prefix):
                raise ValueError('Respuesta NHL incompleta')

            with self.assertRaises(ValueError):
                self.run_main(directory, broken)
            self.assertEqual(
                (directory / 'special_teams.json').read_bytes(), before
            )

    def test_source_failure_without_previous_file_still_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            write_inputs(directory, previous=False)

            def down(team_id, prefix):
                raise NhlSourceUnavailable('NHL no respondió')

            with self.assertRaises(NhlSourceUnavailable):
                self.run_main(directory, down)
            self.assertFalse((directory / 'special_teams.json').exists())


if __name__ == '__main__':
    unittest.main()
