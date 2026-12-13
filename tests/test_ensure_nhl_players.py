import json
from datetime import datetime, timezone
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from ensure_nhl_players import ensure_players, is_ready


def schedule(day="2026-12-13", state="FUT"):
    return {"schema_version": 1, "date": day, "games": [{
        "id": 2026020527, "gameDate": day, "gameState": state,
        "startTimeUTC": "2026-12-13T18:00:00Z",
        "awayTeam": {"id": 6}, "homeTeam": {"id": 12},
    }]}


def players(day="2026-12-13", status="pregame_snapshot"):
    pair = {
        "game_id": "2026020527", "start_time_utc": "2026-12-13T18:00:00Z",
        "status": status, "cutoff_date": "2026-12-13", "cutoff_exclusive": True,
        "observed_at": "2026-12-13T15:00:00+00:00",
        "away": {"team_id": 6, "players": {"1": {}}},
        "home": {"team_id": 12, "players": {"2": {}}},
    }
    return {"schema_version": 1, "mode": "production", "date": day,
            "games": {"2026020527": pair}}


class TestEnsurePlayers(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.schedule_path = Path(folder.name) / "schedule.json"
        self.players_path = Path(folder.name) / "players.json"
        self.now = datetime(2026, 12, 13, 16, 0, tzinfo=timezone.utc)
        self.clock = lambda: self.now
        self.schedule_path.write_text(json.dumps(schedule()), encoding="utf-8")

    def write_players(self, doc):
        self.players_path.write_text(json.dumps(doc), encoding="utf-8")

    def test_fresh_capture_does_not_redownload(self):
        self.write_players(players())
        refresh = Mock()
        self.assertTrue(ensure_players(self.schedule_path, self.players_path, refresh, self.clock))
        refresh.assert_not_called()

    def test_previous_day_capture_refreshes_before_model(self):
        # Regresión 2026-12-13: players.json quedó con fecha de ayer y el
        # modelo lo descartó por different_date.
        self.write_players(players(day="2026-12-12"))
        refresh = Mock(side_effect=lambda: self.write_players(players()))
        self.assertTrue(ensure_players(self.schedule_path, self.players_path, refresh, self.clock))
        refresh.assert_called_once()

    def test_missing_pair_refreshes(self):
        doc = players()
        doc["games"] = {}
        self.write_players(doc)
        refresh = Mock(side_effect=lambda: self.write_players(players()))
        self.assertTrue(ensure_players(self.schedule_path, self.players_path, refresh, self.clock))
        refresh.assert_called_once()

    def test_refresh_failure_does_not_block_pipeline(self):
        self.write_players(players(day="2026-12-12"))
        refresh = Mock(side_effect=TimeoutError("fuente caída"))
        self.assertFalse(ensure_players(self.schedule_path, self.players_path, refresh, self.clock))

    def test_still_invalid_after_refresh_reports_not_ready(self):
        self.write_players(players(day="2026-12-12"))
        refresh = Mock()
        self.assertFalse(ensure_players(self.schedule_path, self.players_path, refresh, self.clock))
        refresh.assert_called_once()

    def test_no_future_games_needs_no_refresh(self):
        self.schedule_path.write_text(json.dumps(schedule(state="FINAL")), encoding="utf-8")
        self.write_players(players(day="2026-12-12"))
        refresh = Mock()
        self.assertTrue(ensure_players(self.schedule_path, self.players_path, refresh, self.clock))
        refresh.assert_not_called()

    def test_stale_schedule_skips_refresh(self):
        self.schedule_path.write_text(json.dumps(schedule(day="2026-12-12")), encoding="utf-8")
        refresh = Mock()
        self.assertFalse(ensure_players(self.schedule_path, self.players_path, refresh, self.clock))
        refresh.assert_not_called()

    def test_is_ready_rejects_wrong_cutoff_and_empty_side(self):
        doc = players()
        doc["games"]["2026020527"]["cutoff_date"] = "2026-12-12"
        self.assertFalse(is_ready(schedule(), doc, self.now))
        doc = players()
        doc["games"]["2026020527"]["home"]["players"] = {}
        self.assertFalse(is_ready(schedule(), doc, self.now))


if __name__ == "__main__":
    unittest.main()
