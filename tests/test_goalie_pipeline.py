"""Casos sintéticos para ejecutar exclusivamente desde GitHub Actions."""
import copy
import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from goalie_sources import index_moneypuck, normalize_official, official_appearances
from update_goalies import build, build_goalie, write_atomic


def official(day=1, pid="7", started=1, seconds=3600):
    return {"playerId": pid, "gameId": f"202602{day:04d}", "gameDate": f"2026-11-{day:02d}",
            "gamesPlayed": 1, "gamesStarted": started, "timeOnIce": seconds,
            "shotsAgainst": 20 if seconds else 0, "goalsAgainst": 1 if seconds else 0,
            "goalieFullName": "Portero de prueba", "teamAbbrev": "TBL", "opponentTeamAbbrev": "BUF",
            "homeRoad": "R"}


def mp(day=1, pid="7", situation="all", seconds=3600):
    return {"playerId": pid, "gameId": f"202602{day:04d}", "gameDate": f"202611{day:02d}",
            "situation": situation, "icetime": str(seconds), "xGoals": "2" if seconds else "0",
            "goals": "1" if seconds else "0", "ongoal": "20" if seconds else "0"}


def data(days):
    return index_moneypuck([mp(day, situation=sit) for day in days for sit in ("all", "5on5", "4on5")])


def player():
    return {"id": "7", "name": "Portero de prueba", "headshot": None}


class GoaliePipelineTests(unittest.TestCase):
    def test_pagination_downloads_every_page(self):
        calls = []
        def fetch(url):
            params = parse_qs(urlsplit(url).query)
            self.assertEqual(json.loads(params["sort"][0]), [
                {"property": "gameId", "direction": "ASC"},
                {"property": "playerId", "direction": "ASC"},
            ])
            offset = int(params["start"][0])
            calls.append(offset)
            batch = [official(1, str(pid)) for pid in range(offset + 1, min(offset + 101, 206))]
            return {"data": batch, "total": 205}, {"checked_at": "2026-11-11T10:00:00Z"}
        rows, meta = official_appearances(20262027, fetch=fetch)
        self.assertEqual(len(rows), 205)
        self.assertEqual(calls, [0, 100, 200])
        self.assertEqual(meta["pages"], 3)

    def test_duplicate_pages_and_changing_total_fail(self):
        def duplicate(url):
            return {"data": [official()] * 2, "total": 2}, {}
        with self.assertRaisesRegex(ValueError, "duplicada"):
            official_appearances(20262027, fetch=duplicate)
        def drift(url):
            offset = int(parse_qs(urlsplit(url).query)["start"][0])
            return {"data": [official(1, str(i)) for i in range(1, 101)] if not offset else [],
                    "total": 101 if not offset else 102}, {}
        with self.assertRaisesRegex(ValueError, "cambió"):
            official_appearances(20262027, fetch=drift)

    def test_exact_nhl_windows_include_relief_and_keep_missing_latest(self):
        nhl = [normalize_official(official(day, started=int(day != 6))) for day in range(1, 7)]
        result = build_goalie(player(), nhl, data(range(1, 6)), "2026-11-11", "2026020011")
        window = result["periods"]["last5"]
        self.assertEqual(window["game_ids"], [f"202602{day:04d}" for day in (6, 5, 4, 3, 2)])
        self.assertEqual(window["starts"], 4)
        self.assertEqual(window["relief_appearances"], 1)
        self.assertFalse(window["coverage_verified"])
        self.assertIn("2026020006", window["counter_mismatches"])
        self.assertTrue(all(v is None for v in window["situations"]["all"]["metrics"].values()))
        self.assertEqual(window["situations"]["4on5"]["game_ids"], window["game_ids"])

    def test_counter_disagreement_preserves_source_metrics_and_audit(self):
        source = [mp(situation=s) for s in ("all", "5on5", "4on5")]
        source[0]["ongoal"] = "21"
        nhl = [normalize_official(official())]
        result = build_goalie(player(), nhl, index_moneypuck(source), "2026-11-11", "2026020011")
        period = result["periods"]["last5"]
        self.assertTrue(period["coverage_verified"])
        self.assertFalse(period["counter_agreement"])
        self.assertEqual(period["metric_source"], "MoneyPuck")
        self.assertAlmostEqual(period["situations"]["all"]["metrics"]["sv_pct"], 20/21*100)
        self.assertEqual(period["situations"]["all"]["metrics"]["gsax"], 1)
        self.assertEqual(period["counter_differences"]["2026020001"]["ongoal"],
                         {"moneypuck": 21, "nhl": 20, "difference": 1, "unit": "tiros"})
        self.assertFalse(result["recent_games"][0]["moneypuck_verified"])
        self.assertTrue(result["recent_games"][0]["moneypuck_appearance_matched"])

    def test_time_disagreement_keeps_each_source_denominator(self):
        official_row = official(seconds=958)
        official_row.update(shotsAgainst=2, goalsAgainst=0)
        source = []
        for sit, seconds, xga, shots in (("all", 985, .533, 2),
                                         ("5on5", 698, .13, 1),
                                         ("4on5", 119, .402, 1)):
            item = mp(situation=sit, seconds=seconds)
            item.update(xGoals=str(xga), goals="0", ongoal=str(shots))
            source.append(item)
        result = build_goalie(player(), [normalize_official(official_row)],
                              index_moneypuck(source), "2026-11-11", "2026020011")
        period = result["periods"]["season"]
        self.assertTrue(period["coverage_verified"])
        self.assertFalse(period["counter_agreement"])
        self.assertAlmostEqual(period["situations"]["all"]["metrics"]["gsax_per60"], .533*3600/985)
        self.assertEqual(result["workload"]["last14"]["seconds"], 958)
        self.assertEqual(result["recent_games"][0]["moneypuck"]["icetime"], 985)
        self.assertEqual(period["counter_differences"]["2026020001"]["icetime"]["difference"], 27)

    def test_wrong_source_date_still_blocks_all_situations(self):
        source = [mp(situation=s) for s in ("all", "5on5", "4on5")]
        source[0]["gameDate"] = "20261102"
        result = build_goalie(player(), [normalize_official(official())],
                              index_moneypuck(source), "2026-11-11", "2026020011")
        period = result["periods"]["last5"]
        self.assertFalse(period["coverage_verified"])
        self.assertIn("date", period["counter_mismatches"]["2026020001"])
        for sample in period["situations"].values():
            self.assertTrue(all(value is None for value in sample["metrics"].values()))

    def test_goal_disagreement_never_mixes_nhl_goals_with_moneypuck_xga(self):
        source = [mp(situation=s) for s in ("all", "5on5", "4on5")]
        source[0]["goals"] = "2"
        result = build_goalie(player(), [normalize_official(official())],
                              index_moneypuck(source), "2026-11-11", "2026020011")
        period = result["periods"]["season"]
        self.assertFalse(period["counter_agreement"])
        self.assertEqual(period["situations"]["all"]["metrics"]["gsax"], 0)
        self.assertEqual(result["recent_games"][0]["gsax"], 0)
        self.assertEqual(result["recent_games"][0]["goals_against"], 1)
        self.assertEqual(result["recent_games"][0]["moneypuck"]["goals"], 2)

    def test_source_warning_count_is_not_tripled_by_periods(self):
        game = {"id": 2026020011, "season": 20262027, "startTimeUTC": "2026-11-12T00:00:00Z",
                "awayTeam": {"id": 14, "abbrev": "TBL"}, "homeTeam": {"id": 7, "abbrev": "BUF"}}
        schedule = {"date": "2026-11-11", "games": [game]}
        other = dict(player(), id="8", name="Otro portero de prueba")
        rosters = {("TBL", 20262027): ([player()], {}), ("BUF", 20262027): ([other], {})}
        source = [mp(situation=s) for s in ("all", "5on5", "4on5")]
        source[0]["ongoal"] = "21"
        result = build(schedule, [normalize_official(official())], index_moneypuck(source),
                       rosters, {}, now=datetime(2026, 11, 11, 10, tzinfo=timezone.utc))
        self.assertTrue(result["coverage_verified"])
        self.assertEqual(result["source_discrepancy_count"], 1)
        self.assertEqual(result["source_discrepancies"][0]["values"]["ongoal"]["difference"], 1)

    def test_missing_situation_is_not_replaced_with_zero(self):
        source = index_moneypuck([mp()])
        result = build_goalie(player(), [normalize_official(official())], source, "2026-11-11", "2026020011")
        window = result["periods"]["season"]
        self.assertTrue(window["situations"]["all"]["coverage_verified"])
        self.assertFalse(window["situations"]["4on5"]["coverage_verified"])
        self.assertIsNone(window["situations"]["4on5"]["totals"]["icetime"])

    def test_nhl_zero_time_appearance_counts_but_has_no_rates(self):
        nhl = [normalize_official(official(started=0, seconds=0))]
        source = index_moneypuck([mp(situation=s, seconds=0) for s in ("all", "5on5", "4on5")])
        result = build_goalie(player(), nhl, source, "2026-11-11", "2026020011")
        period = result["periods"]["season"]
        self.assertEqual(period["sample_games"], 1)
        self.assertEqual(period["relief_appearances"], 1)
        self.assertTrue(period["coverage_verified"])
        self.assertEqual(period["situations"]["all"]["status"], "no_participation")
        self.assertTrue(all(v is None for v in period["situations"]["all"]["metrics"].values()))

    def test_workload_and_target_exclusion(self):
        nhl = [normalize_official(official(day)) for day in range(1, 12)]
        result = build_goalie(player(), nhl, data(range(1, 12)), "2026-11-11", "2026020011")
        self.assertEqual(result["periods"]["season"]["sample_games"], 10)
        self.assertEqual(result["workload"]["last7"]["appearances"], 7)
        self.assertEqual(result["workload"]["last14"]["appearances"], 10)
        self.assertEqual(result["workload"]["full_rest_days"], 0)
        self.assertTrue(result["workload"]["appeared_previous_day"])
        self.assertNotIn("2026020011", result["periods"]["season"]["game_ids"])

    def test_no_appearances_is_complete_but_not_small_zero_performance(self):
        result = build_goalie(player(), [], {}, "2026-11-11", "2026020011")
        period = result["periods"]["last5"]
        self.assertTrue(period["coverage_verified"])
        self.assertFalse(period["window_satisfied"])
        self.assertEqual(period["situations"]["all"]["status"], "no_appearances")
        self.assertIsNone(period["situations"]["all"]["metrics"]["gsax"])

    def test_future_and_cross_phase_rows_cannot_enter_windows(self):
        source = [mp(1), mp(11)]
        playoff = mp(2)
        playoff["gameId"] = "2026030002"
        source.append(playoff)
        nhl = [normalize_official(official(1)), normalize_official(official(11))]
        extra = normalize_official(official(2)); extra["game_id"] = "2026030002"; nhl.append(extra)
        result = build_goalie(player(), nhl, index_moneypuck(source), "2026-11-11", "2026020011")
        self.assertEqual(result["periods"]["season"]["game_ids"], ["2026020001"])

    def test_pregame_snapshot_freezes_and_does_not_reconstruct_roster(self):
        game = {"id": 2026020011, "season": 20262027, "startTimeUTC": "2026-11-12T00:00:00Z",
                "awayTeam": {"id": 14, "abbrev": "TBL"}, "homeTeam": {"id": 7, "abbrev": "BUF"}}
        schedule = {"date": "2026-11-11", "games": [game]}
        rosters = {(team, 20262027): ([player()], {"checked_at": "2026-11-11T10:00:00Z"})
                   for team in ("TBL", "BUF")}
        before = datetime(2026, 11, 11, 10, tzinfo=timezone.utc)
        after = datetime(2026, 11, 12, 1, tzinfo=timezone.utc)
        first = build(schedule, [], {}, rosters, {}, now=before)
        second = build(schedule, [], {}, {}, {}, previous=first, now=after)
        self.assertTrue(second["games"]["2026020011"]["frozen"])
        self.assertEqual(second["games"]["2026020011"]["observed_at"], before.isoformat())
        absent = build(schedule, [], {}, {}, {}, now=after)["games"]["2026020011"]
        self.assertEqual(absent["status"], "no_pregame_snapshot")
        self.assertEqual(absent["home"]["goalies"], {})
        changed = copy.deepcopy(schedule)
        changed["games"][0]["startTimeUTC"] = "2026-11-11T23:00:00Z"
        invalid = build(changed, [], {}, {}, {}, previous=first, now=after)
        self.assertEqual(invalid["games"]["2026020011"]["status"], "no_pregame_snapshot")

    def test_quality_never_invents_unverified_shot_denominators(self):
        result = build_goalie(player(), [normalize_official(official())], data([1]), "2026-11-11", "2026020011")
        quality = result["periods"]["season"]["situations"]["all"]["quality"]
        self.assertFalse(quality["shot_denominator_verified"])
        self.assertIsNone(quality["totals"]["highDangerShots"])

    def test_failed_atomic_serialization_keeps_last_good_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "goalies.json"
            path.write_text('{"last_good":true}')
            with self.assertRaises(ValueError):
                write_atomic(path, {"invalid": float("nan")})
            self.assertEqual(json.loads(path.read_text()), {"last_good": True})
            self.assertEqual(list(Path(tmp).glob("*.tmp")), [])


if __name__ == "__main__":
    unittest.main()
