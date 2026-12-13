import copy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from nba_model_v02 import VERSION, aggregate, capture, compare, injury_adjustments, name_key
from update_nba_model_v02 import run

NOW = datetime(2026, 12, 6, 17, tzinfo=timezone.utc)
G = {"id": "401937096", "date": "2026-12-06", "startTimeUTC": "2026-12-06T20:30Z",
     "status": "scheduled", "time_valid": True, "season_type": 2, "neutral": False,
     "awayTeam": {"id": "21", "name": "Phoenix", "score": 0},
     "homeTeam": {"id": "10", "name": "Houston", "score": 0}}


def context(away_workload=None, home_workload=None, away_travel=None, home_travel=None,
            away_official=None, home_official=None):
    def side(team, workload, travel, official):
        return {"team_id": team, "cutoff": G["startTimeUTC"],
                "workload": workload or {"rest_days": 1, "back_to_back": False,
                                         "three_in_four": False},
                "travel": travel or {"timezone_change_hours": 0.0},
                "official_availability": official or {"state": "clear", "players": []}}
    return {"date": G["date"], "sport": "NBA", "schema_version": 1,
            "updated_at": NOW.isoformat(), "games": [G],
            "contexts": {G["id"]: {
                "away": side("21", away_workload, away_travel, away_official),
                "home": side("10", home_workload, home_travel, home_official)}}}


def stats(side):
    row = {"ortg": 109 if side == "away" else 117, "drtg": 110, "pace": 99, "points": 113}
    return {"team_id": G[side + "Team"]["id"],
            "windows": {"all": {k: {"expected": n, "verified": n, "stats": row}
                                for k, n in (("ten", 10), ("season", 22))}}}


P = {"date": G["date"], "schema_version": 1, "updated_at": NOW.isoformat(),
     "games": {G["id"]: {"cutoff": G["startTimeUTC"],
                         "teams": {s: stats(s) for s in ("away", "home")}}}}

STAR_ON = [2160000, 2400, 2100, 2000, 2000]   # ortg 120, drtg 105
STAR_OFF = [720000, 1050, 1120, 1000, 1000]   # ortg 105, drtg 112


def onoff_doc(played_season=22, on=STAR_ON, off=STAR_OFF):
    team = {"team_id": "10", "players": {"7": "Sam Star"},
            "windows": {"season": {"expected": 22, "verified": 22, "players": {
                "7": {"on": {"games": played_season, "values": on},
                      "off": {"games": played_season, "values": off},
                      "absent": {"games": 0, "values": [0] * 5}}}}}}
    away = {"team_id": "21", "players": {}, "windows": {"season": {
        "expected": 22, "verified": 22, "players": {}}}}
    return {"date": G["date"], "schema_version": 1, "updated_at": NOW.isoformat(),
            "games": {G["id"]: {"cutoff": G["startTimeUTC"],
                                "teams": {"away": away, "home": team}}}}


def rotation_doc(played_season=22, played_ten=10, minutes=36.0):
    def window(verified, played):
        return {"expected": verified, "verified": verified, "players": [
            {"id": "9", "name": "Sam Star", "played": played, "starts": played,
             "bench": 0, "minutes": minutes, "first": 0}]}
    team = {"team_id": "10", "windows": {"season": window(22, played_season),
                                         "ten": window(10, played_ten)}}
    away = {"team_id": "21", "windows": {"season": {"expected": 22, "verified": 22,
                                                    "players": []},
                                         "ten": {"expected": 10, "verified": 10,
                                                 "players": []}}}
    return {"date": G["date"], "schema_version": 1, "updated_at": NOW.isoformat(),
            "games": {G["id"]: {"cutoff": G["startTimeUTC"],
                                "teams": {"away": away, "home": team}}}}


OUT = {"state": "reported", "players": [{"player": "Star, Sam", "status": "Out"}]}


class ModelV02(unittest.TestCase):
    def test_no_context_means_exactly_the_v01_forecast(self):
        r = capture(G, context(), P, onoff_doc(), rotation_doc(), NOW)
        self.assertEqual(r["version"], VERSION)
        self.assertEqual(r["forecast"], r["base_forecast"])
        self.assertEqual(r["adjustments"]["points"], {"away": 0.0, "home": 0.0})

    def test_star_out_moves_forecast_against_his_team(self):
        r = capture(G, context(home_official=OUT), P, onoff_doc(), rotation_doc(), NOW)
        adj = r["adjustments"]["home"]
        self.assertTrue(adj["injuries"][0]["applied"])
        self.assertLess(adj["injury_points_own"], 0)
        self.assertGreater(adj["injury_points_opponent"], 0)
        self.assertLess(adj["margin"], -2)
        self.assertLess(r["forecast"]["home_win"], r["base_forecast"]["home_win"])
        self.assertLess(r["forecast"]["points"]["home"], r["base_forecast"]["points"]["home"])
        self.assertGreater(r["forecast"]["points"]["away"], r["base_forecast"]["points"]["away"])

    def test_long_term_absence_is_not_counted_twice(self):
        fresh = capture(G, context(home_official=OUT), P, onoff_doc(), rotation_doc(), NOW)
        stale = capture(G, context(home_official=OUT), P, onoff_doc(),
                        rotation_doc(played_season=5, played_ten=0), NOW)
        self.assertLess(abs(stale["adjustments"]["home"]["margin"]),
                        abs(fresh["adjustments"]["home"]["margin"]) / 3)

    def test_questionable_counts_half_of_out(self):
        team_onoff = onoff_doc()["games"][G["id"]]["teams"]["home"]
        team_rotation = rotation_doc(minutes=24.0)["games"][G["id"]]["teams"]["home"]
        mild_on = [2160000, 2240, 2160, 2000, 2000]
        mild_off = [720000, 1080, 1100, 1000, 1000]
        team_onoff["windows"]["season"]["players"]["7"]["on"]["values"] = mild_on
        team_onoff["windows"]["season"]["players"]["7"]["off"]["values"] = mild_off
        out = injury_adjustments(OUT, team_onoff, team_rotation, 99.0)
        doubtful = injury_adjustments(
            {"state": "reported", "players": [{"player": "Star, Sam", "status": "Questionable"}]},
            team_onoff, team_rotation, 99.0)
        self.assertAlmostEqual(doubtful[0], out[0] / 2, delta=0.01)
        self.assertAlmostEqual(doubtful[1], out[1] / 2, delta=0.01)

    def test_back_to_back_and_travel_are_small_and_separate(self):
        b2b = {"rest_days": 0, "back_to_back": True, "three_in_four": False}
        r = capture(G, context(away_workload=b2b), P, onoff_doc(), rotation_doc(), NOW)
        self.assertEqual(r["adjustments"]["away"]["rest_margin"], -1.0)
        self.assertEqual(r["adjustments"]["points"], {"away": -0.5, "home": 0.5})
        self.assertGreater(r["forecast"]["home_win"], r["base_forecast"]["home_win"])
        east = capture(G, context(away_travel={"timezone_change_hours": 3.0}),
                       P, onoff_doc(), rotation_doc(), NOW)
        self.assertEqual(east["adjustments"]["away"]["travel_margin"], -0.45)
        rested = {"rest_days": 2, "back_to_back": False, "three_in_four": False}
        absorbed = capture(G, context(away_workload=rested,
                                      away_travel={"timezone_change_hours": 3.0}),
                           P, onoff_doc(), rotation_doc(), NOW)
        self.assertEqual(absorbed["adjustments"]["away"]["travel_margin"], 0.0)

    def test_missing_context_data_does_not_break_or_invent(self):
        r = capture(G, context(home_official=OUT), P, {}, {}, NOW)
        self.assertIsNotNone(r)
        self.assertEqual(r["adjustments"]["home"]["injury_points_own"], 0.0)
        self.assertIn("home", r["adjustments"]["coverage"]["injuries_unavailable"])
        self.assertEqual(r["forecast"], r["base_forecast"])
        unknown = {"state": "unknown", "players": []}
        r2 = capture(G, context(home_official=unknown), P, onoff_doc(), rotation_doc(), NOW)
        self.assertEqual(r2["adjustments"]["coverage"]["official"]["home"], "unknown")
        self.assertEqual(r2["forecast"], r2["base_forecast"])
        stale = onoff_doc()
        stale["updated_at"] = (NOW - timedelta(days=2)).isoformat()
        r3 = capture(G, context(home_official=OUT), P, stale, rotation_doc(), NOW)
        self.assertFalse(r3["adjustments"]["coverage"]["onoff"])
        self.assertEqual(r3["adjustments"]["home"]["injury_points_own"], 0.0)

    def test_official_name_suffixes_match_rotation_names(self):
        self.assertEqual(name_key("Murphy III, Trey"), name_key("Trey Murphy"))
        self.assertEqual(name_key("Fox, De'Aaron"), name_key("De'Aaron Fox"))

    def test_evaluation_compares_v02_v01_and_references(self):
        r = capture(G, context(home_official=OUT), P, onoff_doc(), rotation_doc(), NOW)
        final = copy.deepcopy(G)
        final["status"] = "final"
        final["homeTeam"]["score"] = 100
        final["awayTeam"]["score"] = 112
        self.assertIsNone(compare(r, final, None))
        e = compare(r, final, NOW + timedelta(minutes=1))
        self.assertEqual(set(e["errors"]), {"model", "base_v01", "baseline"})
        self.assertEqual(e["errors"]["baseline"]["brier"], 0.25)
        agg = aggregate([e])
        self.assertEqual(agg["games"], 1)
        self.assertIn("paired_delta_vs_v01", agg)
        self.assertIsNone(aggregate([])["metrics"]["model"]["brier"])

    def test_registry_is_separate_from_v01_and_immutable(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            docs = {"context": context(home_official=OUT), "performance": P,
                    "onoff": onoff_doc(), "rotation": rotation_doc()}
            for name, doc in docs.items():
                (root / (name + ".json")).write_text(json.dumps(doc))
            status = run(root, clock=lambda: NOW, preview=True)
            self.assertTrue(status["preview"])
            self.assertFalse((root / "model_v02_registry").exists())
            run(root, clock=lambda: NOW)
            record = root / "model_v02_registry" / (G["id"] + ".json")
            original = record.read_text()
            self.assertFalse((root / "model_registry").exists())
            self.assertFalse((root / "model_status.json").exists())
            invalid = run(root, clock=lambda: NOW + timedelta(minutes=15),
                          evidence=lambda p: None)
            self.assertEqual(invalid["games"][G["id"]]["state"], "publication_unverified")
            accepted = run(root, clock=lambda: NOW + timedelta(minutes=15),
                           evidence=lambda p: NOW + timedelta(seconds=1))
            self.assertEqual(accepted["games"][G["id"]]["state"], "captured")
            self.assertEqual(record.read_text(), original)
            self.assertEqual(accepted["model"], VERSION)


if __name__ == "__main__":
    unittest.main()
