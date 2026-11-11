"""Datos sintéticos de prueba, separados de las estadísticas reales."""
import sys
import unittest
from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "scripts")
)
from goalie_metrics import build_periods


def row(day, situation="all", seconds=3600, xga=2, goals=1, shots=20):
    return {
        "playerId": "7",
        "gameId": f"202602{day:04d}",
        "gameDate": f"202611{day:02d}",
        "situation": situation,
        "icetime": str(seconds),
        "xGoals": str(xga),
        "goals": str(goals),
        "ongoal": str(shots),
    }


def periods(rows):
    return build_periods(
        rows, "7", "2026-11-11", "2026020011"
    )


class GoalieMetricsTests(unittest.TestCase):
    def test_rates_use_totals_instead_of_average_percentages(self):
        data = periods([
            row(1, seconds=3600, xga=3, goals=2, shots=10),
            row(2, seconds=1800, xga=2, goals=1, shots=30),
        ])["season"]["situations"]["all"]

        self.assertEqual(data["status"], "ok")
        self.assertAlmostEqual(data["metrics"]["sv_pct"], 92.5)
        self.assertAlmostEqual(data["metrics"]["gsax"], 2)
        self.assertAlmostEqual(data["metrics"]["gsax_per60"], 2 / 1.5)
        self.assertAlmostEqual(data["metrics"]["gaa"], 2)
        self.assertAlmostEqual(data["metrics"]["xga_per60"], 5 / 1.5)

    def test_windows_cutoff_and_same_appearances_in_every_situation(self):
        rows = []
        for day in range(1, 13):
            if day == 9:
                rows.append(
                    row(day, seconds=0, xga=0, goals=0, shots=0)
                )
            else:
                rows.append(row(day))

            if day in (9, 10):
                rows.append(row(day, "4on5", 0, 0, 0, 0))
            else:
                rows.append(row(day, "4on5", 60, .2, 0, 2))

        result = periods(rows)
        expected = [
            f"202602{day:04d}" for day in (10, 8, 7, 6, 5)
        ]

        self.assertEqual(result["season"]["sample_games"], 9)
        self.assertEqual(result["last10"]["sample_games"], 9)
        self.assertFalse(result["last10"]["window_satisfied"])
        self.assertEqual(result["last5"]["game_ids"], expected)

        pk = result["last5"]["situations"]["4on5"]
        self.assertEqual(pk["game_ids"], expected)
        self.assertEqual(pk["situation_appearances"], 4)

    def test_missing_situation_is_not_zero(self):
        data = periods([
            row(1), row(2),
            row(1, "4on5", 60, .2, 0, 2),
        ])["last5"]["situations"]["4on5"]

        self.assertEqual(data["status"], "partial")
        self.assertEqual(
            data["missing_game_ids"], ["2026020002"]
        )
        self.assertIsNone(data["totals"]["icetime"])
        self.assertIsNone(data["metrics"]["gsax"])

    def test_present_zero_time_situation_has_no_performance_rates(self):
        data = periods([
            row(1), row(1, "4on5", 0, 0, 0, 0),
        ])["last5"]["situations"]["4on5"]

        self.assertEqual(data["status"], "no_participation")
        self.assertEqual(data["missing_game_ids"], [])
        self.assertEqual(data["totals"]["icetime"], 0)
        self.assertTrue(
            all(v is None for v in data["metrics"].values())
        )

    def test_missing_counter_is_not_replaced_with_zero(self):
        source = row(1)
        source["xGoals"] = ""
        data = periods([source])["last5"]["situations"]["all"]

        self.assertEqual(data["status"], "partial")
        self.assertIsNone(data["metrics"]["gsax"])
        self.assertIsNone(data["totals"]["xGoals"])
        self.assertAlmostEqual(data["metrics"]["sv_pct"], 95)

    def test_short_appearance_without_shots_counts(self):
        result = periods([
            row(1, seconds=30, xga=0, goals=0, shots=0)
        ])
        self.assertEqual(result["last5"]["sample_games"], 1)

        data = result["last5"]["situations"]["all"]
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["metrics"]["gaa"], 0)
        self.assertIsNone(data["metrics"]["sv_pct"])

    def test_no_appearances_and_negative_gsax_are_distinct(self):
        empty = periods([
            row(1, seconds=0, xga=0, goals=0, shots=0)
        ])
        self.assertEqual(empty["last5"]["sample_games"], 0)
        self.assertEqual(
            empty["last5"]["situations"]["all"]["status"],
            "no_appearances",
        )

        poor = periods([row(1, xga=.5, goals=2, shots=10)])
        self.assertAlmostEqual(
            poor["last5"]["situations"]["all"]["metrics"]["gsax"],
            -1.5,
        )

    def test_duplicates_and_invalid_counters_fail(self):
        with self.assertRaises(ValueError):
            periods([row(1), row(1)])

        for field, value in (
            ("icetime", ""),
            ("icetime", "-1"),
            ("xGoals", "NaN"),
            ("ongoal", "inf"),
        ):
            with self.subTest(field=field, value=value):
                source = row(1)
                source[field] = value
                with self.assertRaises(ValueError):
                    periods([source])


if __name__ == "__main__":
    unittest.main()
