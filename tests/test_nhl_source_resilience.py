"""Resiliencia de porteros y jugadores NHL ante fallos de la fuente oficial.

Si la API de estadísticas de la NHL no responde o rechaza la consulta
(HTTP 400 desde el 2026-12-17), ambos actualizadores conservan su archivo
anterior, avisan y terminan sin error para no bloquear los pasos
siguientes, igual que equipos especiales desde el PR #60. Los errores de
datos o de validación siguen fallando en rojo.
"""
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from goalie_sources import NhlSourceUnavailable as GoalieSourceUnavailable
from goalie_sources import official_appearances
from player_sources import NhlSourceUnavailable as PlayerSourceUnavailable
from player_sources import fetch_nhl_report
import update_goalies
import update_players


def http_400(url):
    raise HTTPError(url, 400, 'Bad Request', None, None)


def write_schedule(directory):
    today = datetime.now(ZoneInfo('America/Caracas')).date().isoformat()
    start = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat().replace('+00:00', 'Z')
    schedule = {
        'date': today,
        'games': [{
            'id': 2026020600,
            'season': 20262027,
            'gameType': 2,
            'startTimeUTC': start,
            'awayTeam': {'id': 3, 'abbrev': 'NYR'},
            'homeTeam': {'id': 5, 'abbrev': 'PIT'},
        }],
    }
    (directory / 'schedule.json').write_text(json.dumps(schedule))


class SourceClassificationTests(unittest.TestCase):
    def test_goalie_http_rejection_is_source_unavailable(self):
        with self.assertRaises(GoalieSourceUnavailable):
            official_appearances(20262027, fetch=http_400)

    def test_goalie_no_response_is_source_unavailable(self):
        def fetch(url):
            raise URLError('sin respuesta')

        with self.assertRaises(GoalieSourceUnavailable):
            official_appearances(20262027, fetch=fetch)

    def test_player_http_rejection_is_source_unavailable(self):
        with self.assertRaises(PlayerSourceUnavailable):
            fetch_nhl_report('summary', '20262027', 2, set(),
                             fetch=http_400, player_id='8478402')

    def test_player_invalid_payload_stays_data_error(self):
        def fetch(url):
            return {'data': 'no-es-lista', 'total': 1}, {}

        with self.assertRaises(ValueError):
            fetch_nhl_report('summary', '20262027', 2, set(),
                             fetch=fetch, player_id='8478402')


class GoaliesMainTests(unittest.TestCase):
    def run_main(self, directory, official_fn):
        output = io.StringIO()
        with redirect_stdout(output):
            update_goalies.main(directory=directory, official_fn=official_fn)
        return output.getvalue()

    def test_preserves_previous_and_warns(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            write_schedule(directory)
            previous = '{"updated_at": "2026-12-16T22:15:00Z", "games": {}}\n'
            (directory / 'goalies.json').write_text(previous)

            def official_fn(season):
                raise GoalieSourceUnavailable('NHL rechazó la consulta')

            output = self.run_main(directory, official_fn)
            self.assertIn('::warning::Porteros NHL sin actualizar', output)
            self.assertEqual((directory / 'goalies.json').read_text(), previous)

    def test_without_previous_still_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            write_schedule(directory)

            def official_fn(season):
                raise GoalieSourceUnavailable('NHL rechazó la consulta')

            with self.assertRaises(GoalieSourceUnavailable):
                self.run_main(directory, official_fn)

    def test_data_error_still_fails_with_previous(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            write_schedule(directory)
            (directory / 'goalies.json').write_text('{"games": {}}\n')

            def official_fn(season):
                raise ValueError('Paginación NHL inválida')

            with self.assertRaises(ValueError):
                self.run_main(directory, official_fn)


class PlayersMainTests(unittest.TestCase):
    def run_main(self, directory, builder_main):
        output = io.StringIO()
        with redirect_stdout(output):
            update_players.main(directory=directory, builder_main=builder_main)
        return output.getvalue()

    def test_preserves_previous_and_warns(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            write_schedule(directory)
            previous = '{"updated_at": "2026-12-17T07:51:00Z", "games": {}}\n'
            (directory / 'players.json').write_text(previous)

            def builder_main():
                raise PlayerSourceUnavailable('NHL rechazó la consulta')

            output = self.run_main(directory, builder_main)
            self.assertIn('::warning::Rendimiento individual NHL sin actualizar', output)
            self.assertEqual((directory / 'players.json').read_text(), previous)

    def test_without_previous_still_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            write_schedule(directory)

            def builder_main():
                raise PlayerSourceUnavailable('NHL rechazó la consulta')

            with self.assertRaises(PlayerSourceUnavailable):
                self.run_main(directory, builder_main)

    def test_data_error_still_fails_with_previous(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            write_schedule(directory)
            (directory / 'players.json').write_text('{"games": {}}\n')

            def builder_main():
                raise ValueError('Paginación NHL inválida')

            with self.assertRaises(ValueError):
                self.run_main(directory, builder_main)


if __name__ == '__main__':
    unittest.main()
