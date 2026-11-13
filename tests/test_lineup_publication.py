import copy
import sys
import unittest
from pathlib import Path
from datetime import datetime, timedelta, timezone

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from update_lineups import promote

NOW = datetime(2026, 11, 13, 22, 30, tzinfo=timezone.utc)
GAME = {"id": 2026020310, "startTimeUTC": "2026-11-14T02:00:00Z", "gameState": "FUT",
        "awayTeam": {"id": 3}, "homeTeam": {"id": 23}}


def document():
    pair = {"game_id": str(GAME["id"]), "start_time_utc": GAME["startTimeUTC"],
            "status": "pregame_snapshot", "observed_at": NOW.isoformat(), "frozen": False}
    for side in ("away", "home"):
        pair[side] = {"team_id": GAME[side + "Team"]["id"], "players": {"1": {"name": "Prueba"}},
                      "lineup_status": "projected", "sources": [{"provider": p} for p in ("ESPN", "NHL", "Daily Faceoff")]}
    return {"schema_version": 1, "date": "2026-11-13", "updated_at": NOW.isoformat(), "mode": "candidate_only",
            "games": {str(GAME["id"]): pair}}


class LineupPublication(unittest.TestCase):
    def setUp(self):
        self.schedule = {"date": "2026-11-13", "games": [copy.deepcopy(GAME)]}

    def test_promote_keeps_projection_and_does_not_modify_input(self):
        candidate = document()
        before = copy.deepcopy(candidate)
        result = promote(self.schedule, candidate, None, NOW + timedelta(seconds=5))
        self.assertEqual(result["mode"], "production")
        self.assertFalse(result["all_lineups_confirmed"])
        self.assertEqual(candidate, before)

    def test_freeze_keeps_previous_capture(self):
        previous, candidate = document(), document()
        candidate["games"][str(GAME["id"])]["away"]["players"] = {"2": {"name": "Información posterior"}}
        result = promote(self.schedule, candidate, previous, NOW + timedelta(hours=5))
        self.assertEqual(result["games"][str(GAME["id"])]["away"], previous["games"][str(GAME["id"])]["away"])
        self.assertTrue(result["games"][str(GAME["id"])]["frozen"])

    def test_new_after_start_capture_rejected(self):
        candidate = document()
        candidate["games"][str(GAME["id"])]["observed_at"] = "2026-11-14T02:01:00Z"
        result = promote(self.schedule, candidate, None, NOW + timedelta(hours=5))
        self.assertEqual(result["games"][str(GAME["id"])]["status"], "no_pregame_snapshot")

    def test_live_state_freezes_even_if_scheduled_start_in_future(self):
        self.schedule["games"][0]["gameState"] = "LIVE"
        result = promote(self.schedule, document(), None, NOW + timedelta(seconds=5))
        self.assertTrue(result["games"][str(GAME["id"])]["frozen"])
        self.assertEqual(result["games"][str(GAME["id"])]["status"], "no_pregame_snapshot")

    def test_partial_refresh_preserves_old_timestamp(self):
        previous, candidate = document(), document()
        candidate["games"][str(GAME["id"])]["status"] = "incomplete_sources"
        result = promote(self.schedule, candidate, previous, NOW + timedelta(minutes=20))
        pair = result["games"][str(GAME["id"])]
        self.assertEqual(pair["observed_at"], NOW.isoformat())
        self.assertIn("refresh_error", pair)

    def test_future_document_and_wrong_date_fail(self):
        for changed in [dict(document(), date="2026-11-12"), dict(document(), updated_at="2026-11-15T00:00:00Z")]:
            with self.assertRaises(ValueError):
                promote(self.schedule, changed, None, NOW)


if __name__ == "__main__":
    unittest.main()
