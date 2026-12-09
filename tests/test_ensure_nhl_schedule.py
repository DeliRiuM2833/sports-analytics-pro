import json
from datetime import datetime, timedelta, timezone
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
        self.now = datetime(2026, 12, 9, 18, 30, tzinfo=timezone.utc)
        self.clock = lambda: self.now

    def write(self, day=None, games=None, stamp=None):
        self.path.write_text(json.dumps({
            "schema_version": 1, "date": day or self.day, "games": games or [],
            "updated_at": self.now.isoformat() if stamp is None else stamp,
        }), encoding="utf-8")

    def test_fresh_empty_day_does_not_redownload(self):
        self.write(stamp=(self.now - timedelta(hours=2, minutes=29)).isoformat())
        refresh = Mock()
        ensure_today(self.path, refresh, self.clock)
        refresh.assert_not_called()

    def test_replaces_previous_day_before_consumer(self):
        self.write("2026-12-08")
        refresh = Mock(side_effect=lambda: self.write(games=[{"gameDate": self.day}]))
        ensure_today(self.path, refresh, self.clock)
        refresh.assert_called_once()

    def test_same_day_old_or_invalid_timestamp_requires_refresh(self):
        for stamp in ((self.now - timedelta(hours=2, minutes=31)).isoformat(),
                      (self.now + timedelta(minutes=1)).isoformat(),
                      self.now.replace(tzinfo=None).isoformat(), "bad"):
            with self.subTest(stamp=stamp):
                self.write(stamp=stamp)
                refresh = Mock(side_effect=self.write)
                ensure_today(self.path, refresh, self.clock)
                refresh.assert_called_once()

    def test_crossing_caracas_midnight_while_reading(self):
        before = datetime(2026, 12, 9, 3, 59, 59, tzinfo=timezone.utc)
        after = before + timedelta(seconds=1)
        self.write("2026-12-08", stamp=before.isoformat())
        clock = Mock(side_effect=[before, after, after, after, after])
        refresh = Mock(side_effect=lambda: self.write(stamp=after.isoformat()))
        ensure_today(self.path, refresh, clock)
        refresh.assert_called_once()

    def test_bad_replacement_is_not_accepted(self):
        for games, stamp in (([{"gameDate": "2026-12-08"}], self.now.isoformat()),
                             ([], (self.now - timedelta(hours=4)).isoformat())):
            with self.subTest(games=games, stamp=stamp):
                self.path.unlink(missing_ok=True)
                refresh = Mock(side_effect=lambda: self.write(games=games, stamp=stamp))
                with self.assertRaisesRegex(ValueError, "fecha de Caracas"):
                    ensure_today(self.path, refresh, self.clock)

    def test_provider_error_does_not_pass_the_stale_file(self):
        self.write(stamp=(self.now - timedelta(hours=4)).isoformat())
        before = self.path.read_bytes()
        refresh = Mock(side_effect=TimeoutError)
        with self.assertRaises(TimeoutError):
            ensure_today(self.path, refresh, self.clock)
        self.assertEqual(before, self.path.read_bytes())
