import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from nba_context import annotate_opponents, head_to_head, normalize_event, parse_standings, team_context


def event(game_id, day, away="13", home="2", state="final", city="Boston", scores=(110, 100), phase=2):
    return {"id": str(game_id), "date": f"2026-11-{day:02d}", "startTimeUTC": f"2026-11-{day:02d}T23:00:00Z", "status": state,
            "season_type": phase, "time_valid": True, "neutral": False,
            "venue": {"name": "Sede de prueba", "city": city, "state": None, "country": "USA"},
            "awayTeam": {"id": away, "name": "Lakers" if away == "13" else "Rival", "location": "Los Angeles", "abbrev": "LAL", "logo": None, "score": scores[0] if state == "final" else None},
            "homeTeam": {"id": home, "name": "Celtics" if home == "2" else "Rival", "location": "Boston", "abbrev": "BOS", "logo": None, "score": scores[1] if state == "final" else None}}


class NBAContextTests(unittest.TestCase):
    def context(self, target, games, team="13"):
        return team_context(target, team, games, annotate_opponents(games), {}, {})

    def test_workload_includes_target_only_in_rolling_flags(self):
        target = event(10, 15, state="scheduled")
        games = [event(i, day) for i, day in enumerate([9, 10, 12, 13, 14], 1)] + [target]
        w = self.context(target, games)["workload"]
        self.assertEqual(w["rest_days"], 0)
        self.assertTrue(w["back_to_back"])
        self.assertEqual(w["previous_7"], 5)
        self.assertEqual(w["games_in_4_including_today"], 4)
        self.assertTrue(w["three_in_four"])
        self.assertEqual(w["games_in_6_including_today"], 5)
        self.assertTrue(w["four_in_six"])

    def test_target_result_and_future_never_enter_form(self):
        target = event(4, 15)
        games = [event(1, 10), event(2, 12), target, event(5, 17)]
        c = self.context(target, games)
        self.assertEqual(c["windows"]["five"]["n"], 2)
        self.assertEqual([g["id"] for g in c["last_five"]], ["1", "2"])

    def test_opponent_record_is_before_each_historical_game(self):
        games = [event(1, 10, away="3", home="2", scores=(90, 100)),
                 event(2, 11, away="13", home="2"),
                 event(3, 12, away="4", home="2", scores=(115, 100)),
                 event(4, 13, away="5", home="2", scores=(115, 100)),
                 event(5, 15, state="scheduled")]
        c = self.context(games[-1], games)
        self.assertEqual(c["windows"]["season"]["opponents_positive"], 1)

    def test_head_to_head_only_previous_final_meetings_same_phase(self):
        target = event(9, 15, state="scheduled")
        games = [event(1, 2, scores=(100, 110)),
                 event(2, 5, away="2", home="13", city="Los Angeles", scores=(90, 95)),
                 event(3, 7, away="3", home="2"),
                 event(4, 9, phase=1),
                 event(5, 11, state="scheduled"),
                 target,
                 event(6, 17)]
        meetings = head_to_head(target, games)
        self.assertEqual([m["id"] for m in meetings], ["1", "2"])
        self.assertEqual([m["winner_id"] for m in meetings], ["2", "13"])
        self.assertEqual(meetings[0]["away"], {"id": "13", "name": "Lakers", "score": 100})
        self.assertEqual(meetings[1]["venue"]["city"], "Los Angeles")

    def test_head_to_head_empty_when_not_met_yet(self):
        target = event(2, 15, state="scheduled")
        self.assertEqual(head_to_head(target, [event(1, 10, away="3", home="2"), target]), [])

    def test_postponed_and_cancelled_do_not_count_as_played(self):
        target = event(4, 15, state="scheduled")
        c = self.context(target, [event(1, 11), event(2, 13, state="cancelled"), event(3, 14, state="postponed"), target])
        self.assertEqual(c["workload"]["rest_days"], 3)
        self.assertEqual(c["windows"]["season"]["n"], 1)

    def test_unresolved_previous_game_produces_unknown_load(self):
        target = event(3, 15, state="scheduled")
        c = self.context(target, [event(1, 12), event(2, 14, state="scheduled"), target])
        self.assertIsNone(c["workload"]["previous_7"])
        self.assertIsNone(c["workload"]["back_to_back"])

    def test_venue_timezone_is_used_instead_of_home_team_zone(self):
        target = event(2, 15, state="scheduled", city="Las Vegas")
        target["neutral"] = True
        c = self.context(target, [event(1, 14, city="Phoenix"), target])
        self.assertEqual(c["travel"]["timezone_change_hours"], -1)
        self.assertEqual(c["workload"]["calendar_zone"], "America/Los_Angeles")

    def test_unknown_venue_does_not_invent_timezone_shift(self):
        target = event(2, 15, state="scheduled", city="Unknown City")
        c = self.context(target, [event(1, 14), target])
        self.assertIsNone(c["travel"]["timezone_change_hours"])
        self.assertTrue(c["workload"]["zone_estimated"])

    def test_preseason_counts_for_load_but_not_regular_form(self):
        target = event(3, 15, state="scheduled")
        c = self.context(target, [event(1, 12, phase=1), event(2, 14), target])
        self.assertEqual(c["workload"]["previous_7"], 2)
        self.assertEqual(c["windows"]["season"]["n"], 1)

    def test_zero_appearances_has_no_win_percentage(self):
        target = event(1, 15, state="scheduled")
        c = self.context(target, [target])
        self.assertIsNone(c["windows"]["five"]["win_pct"])
        self.assertIsNone(c["workload"]["rest_days"])

    def test_normalizes_both_espn_score_formats(self):
        raw = {"id": "123", "date": "2026-11-16T02:00Z", "season": {"type": 2}, "competitions": [{
            "status": {"type": {"completed": True, "state": "post"}},
            "competitors": [{"homeAway": "away", "team": {"id": "13", "name": "Lakers"}, "score": "110"},
                            {"homeAway": "home", "team": {"id": "2", "name": "Celtics"}, "score": {"value": 100.0}}]}]}
        result = normalize_event(raw)
        self.assertEqual(result["date"], "2026-11-15")
        self.assertEqual(result["awayTeam"]["score"], 110)
        raw["competitions"][0]["competitors"][0]["score"] = None
        with self.assertRaises(ValueError):
            normalize_event(raw)

    def test_final_with_tied_score_is_rejected(self):
        raw = {"id":"1","date":"2026-11-15T22:00Z","competitions":[{"status":{"type":{"completed":True}},
            "competitors":[{"homeAway":"away","team":{"id":"1"},"score":"100"},
                           {"homeAway":"home","team":{"id":"2"},"score":"100"}]}]}
        with self.assertRaises(ValueError):
            normalize_event(raw)

    def test_wrong_season_standings_rejected(self):
        with self.assertRaises(ValueError):
            parse_standings({"season":{"year":2026}}, 2027)


if __name__ == "__main__":
    unittest.main()
