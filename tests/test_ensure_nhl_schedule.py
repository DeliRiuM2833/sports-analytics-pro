import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from ensure_nhl_schedule import ensure_today

class TestScheduleReadiness(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "schedule.json"
        self.day = "2026-12-09"
    def write(self, day, games=None):
        self.path.write_text(json.dumps({"schema_version": 1, "date": day, "games": [] if games is None else games}))
    def test_fresh_empty_day_does_not_redownload(self):
        self.write(self.day)
        refresh = Mock()
        ensure_today(self.path, refresh, lambda: self.day)
        refresh.assert_not_called()
    def test_replaces_previous_day_before_consumer(self):
        self.write("2026-12-08")
        refresh = Mock(side_effect=lambda: self.write(self.day, [{"gameDate": self.day}]))
        ensure_today(self.path, refresh, lambda: self.day)
        refresh.assert_called_once()
    def test_crossing_midnight_while_reading(self):
        self.write("2026-12-08")
        yesterday = "2026-12-08"
        clock = Mock(side_effect=[yesterday, self.day, self.day, self.day, self.day])
        refresh = Mock(side_effect=lambda: self.write(self.day))
        ensure_today(self.path, refresh, clock)
        refresh.assert_called_once()
    def test_bad_replacement_is_not_accepted(self):
        refresh = Mock(side_effect=lambda: self.write(self.day, [{"gameDate": "2026-12-08"}]))
        with self.assertRaisesRegex(ValueError, "fecha de Caracas"):
            ensure_today(self.path, refresh, lambda: self.day)
    def test_provider_error_does_not_pass_the_stale_file(self):
        self.write("2026-12-08")
        before = self.path.read_bytes()
        refresh = Mock(side_effect=TimeoutError)
        with self.assertRaises(TimeoutError):
            ensure_today(self.path, refresh, lambda: self.day)
        self.assertEqual(before, self.path.read_bytes())
