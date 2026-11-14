"""Protecciones temporales del inventario; ejecutar desde Actions."""
import copy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from audit_model_history import assemble, audit, CONTRACT, decode_document, final_result, pregame_evidence


class HistoryAuditTests(unittest.TestCase):
    def setUp(self):
        self.game = {"id": 2026020310, "season": 20262027, "gameType": 2,
                     "gameDate": "2026-11-13", "startTimeUTC": "2026-11-14T02:00:00Z",
                     "gameState": "FUT", "gameScheduleState": "OK",
                     "awayTeam": {"id": 3}, "homeTeam": {"id": 23}}
        self.commit = "2026-11-14T01:31:00Z"
        self.document = {"schema_version": 1, "date": "2026-11-13", "updated_at": "2026-11-14T01:30:00.500Z",
                         "games": {"2026020310": {"game_id": "2026020310", "cutoff_date": "2026-11-13", "cutoff_exclusive": True,
                                                  "away": {"team_id": 3, "periods": {"season": {"expected_game_ids": ["2026020283"]}}},
                                                  "home": {"team_id": 23}}}}

    def check(self):
        return pregame_evidence("advanced", self.document, self.game, self.commit)

    def test_temporal_evidence_does_not_certify_model_quality(self):
        value, reason = self.check()
        self.assertIsNone(reason)
        self.assertIn("Disponibilidad temporal solamente", value["quality_review"])
        self.assertIsNone(value["document_coverage_verified"])

    def test_git_second_precision_is_respected(self):
        self.commit = "2026-11-14T01:30:00Z"
        self.assertIsNotNone(self.check()[0])

    def test_commit_at_or_after_start_cannot_be_pregame(self):
        self.commit = self.game["startTimeUTC"]
        self.assertEqual(self.check()[1], "committed_at_or_after_start")

    def test_poststart_observation_is_rejected_even_with_old_commit(self):
        self.document["games"]["2026020310"]["observed_at"] = "2026-11-14T02:01:00Z"
        self.assertEqual(self.check()[1], "timestamp_not_available_before_publication")

    def test_capture_later_than_commit_is_rejected(self):
        self.document["updated_at"] = "2026-11-14T01:32:00Z"
        self.assertEqual(self.check()[1], "timestamp_not_available_before_publication")

    def test_target_cannot_appear_in_feature_window(self):
        self.document["games"]["2026020310"]["away"]["periods"]["season"]["expected_game_ids"].append("2026020310")
        self.assertEqual(self.check()[1], "target_in_feature_history")

    def test_projected_live_or_postponed_schedule_is_not_pregame(self):
        self.game["gameState"] = "LIVE"
        self.assertEqual(self.check()[1], "not_pregame_in_saved_schedule")
        self.game["gameState"] = "FUT"
        self.game["gameScheduleState"] = "PPD"
        self.assertEqual(self.check()[1], "not_pregame_in_saved_schedule")

    def test_schema_team_and_start_must_match(self):
        self.document["schema_version"] = 99
        self.assertEqual(self.check()[1], "schema_unverified")
        self.document["schema_version"] = 1
        pair = self.document["games"]["2026020310"]
        pair["home"]["team_id"] = 99
        self.assertEqual(self.check()[1], "different_team")
        pair["home"]["team_id"] = 23
        pair["reference_start_time_utc"] = "2026-11-14T03:00:00Z"
        self.assertEqual(self.check()[1], "different_start_time")

    def test_naive_time_and_missing_time_are_errors(self):
        for timestamp in (None, "2026-11-14T01:30:00"):
            self.document["updated_at"] = timestamp
            with self.assertRaises(ValueError):
                self.check()

    def test_players_candidate_is_not_published_snapshot(self):
        self.document["mode"] = "candidate_only"
        value, reason = pregame_evidence("players", self.document, self.game, self.commit)
        self.assertIsNone(value)
        self.assertEqual(reason, "not_production_snapshot")

    def test_context_uses_its_own_form_reference_schema(self):
        pair = self.document["games"]["2026020310"]
        pair.pop("game_id")
        for side in ("away", "home"):
            pair[side]["form"] = {"reference_game_id": self.game["id"], "reference_start_time_utc": self.game["startTimeUTC"]}
        value, reason = pregame_evidence("context", self.document, self.game, self.commit)
        self.assertIsNotNone(value)
        self.assertIsNone(reason)
        pair["away"]["form"]["reference_game_id"] = 123
        self.assertEqual(pregame_evidence("context", self.document, self.game, self.commit)[1], "no_matching_context_reference")

    def test_unknown_schema_and_nulls_are_not_repaired(self):
        self.assertIsNone(decode_document(b'{"value": null}')["value"])
        for raw in (b'{"value": NaN}', b'[]'):
            with self.assertRaises(ValueError):
                decode_document(raw)

    def label(self, home=3, away=2, finish="SO"):
        game = copy.deepcopy(self.game)
        game.update(gameState="OFF", periodDescriptor={"periodType": finish})
        game["homeTeam"]["score"] = home
        game["awayTeam"]["score"] = away
        return final_result(game, {"updated_at": "2026-11-14T05:00:00Z"}, "2026-11-14T05:01:00Z")

    def test_final_winner_includes_overtime_and_shootout(self):
        for finish in ("REG", "OT", "SO"):
            self.assertEqual(self.label(finish=finish)["home_win_including_ot_so"], 1)
            self.assertEqual(self.label(home=2, away=3, finish=finish)["home_win_including_ot_so"], 0)

    def test_unknown_finish_is_not_assumed_to_be_regulation(self):
        self.assertIsNone(self.label(finish=None)["finish"])

    def test_ties_missing_and_boolean_scores_are_not_outcomes(self):
        self.assertIsNone(self.label(home=2, away=2))
        self.assertIsNone(self.label(home=None))
        self.assertIsNone(self.label(home=True, away=0))

    def test_duplicate_revisions_count_as_one_game(self):
        value, _ = self.check()
        gid = str(self.game["id"])
        rows = assemble({gid: {"advanced": value}}, {gid: self.label()})
        self.assertEqual(len(rows), 1)
        self.assertIsNone(rows[0]["model_training_eligible"])
        self.assertFalse(rows[0]["all_seven_inputs_and_final_result"])

    def test_rescheduled_outcome_is_not_joined_to_old_start(self):
        value, _ = self.check()
        label = self.label()
        label["start_time_utc"] = "2026-11-15T02:00:00Z"
        gid = str(self.game["id"])
        row = assemble({gid: {"advanced": value}}, {gid: label})[0]
        self.assertEqual(row["input_result_mismatches"], ["advanced"])
        self.assertEqual(row["temporally_available_inputs"], [])

    def test_no_model_metrics_or_regulation_winner_are_invented(self):
        self.assertFalse(CONTRACT["visible_regulation_winner"])
        self.assertEqual(CONTRACT["primary_target"]["id"], "home_win_including_ot_so")
        for key in ("brier_score", "mae", "calibration", "confidence"):
            self.assertIsNone(CONTRACT[key])

    def test_scan_joins_only_prior_input_to_later_final_schedule(self):
        final_game = copy.deepcopy(self.game)
        final_game.update(gameState="OFF", periodDescriptor={"periodType": "SO"})
        final_game["homeTeam"]["score"] = 3
        final_game["awayTeam"]["score"] = 2
        final_schedule = {"updated_at": "2026-11-14T05:00:00Z", "games": [final_game]}
        def fake_git(*args, **kwargs):
            if args == ("rev-parse", "--is-shallow-repository"):
                return b"false\n"
            if args == ("rev-parse", "HEAD"):
                return b"final\n"
            if args[0] == "log":
                name = args[-1]
                if name.endswith("/schedule.json"):
                    return b"final\t2026-11-14T05:01:00Z\n"
                if name.endswith("/advanced.json"):
                    return b"before\t2026-11-14T01:31:00Z\nolder\t2026-11-14T01:30:00Z\n"
                return b""
            if args[0] == "show":
                return json.dumps(final_schedule if args[1].endswith("schedule.json") else self.document).encode()
            self.fail("Consulta Git inesperada")
        with patch("audit_model_history.git", side_effect=fake_git), patch("audit_model_history.current_inventory", return_value={}), \
                patch("audit_model_history.schedule_at", return_value={"games": [self.game]}):
            report = audit(1)
        self.assertEqual(report["counts"]["unique_games_with_any_input"], 1)
        self.assertEqual(report["counts"]["games_with_input_and_final_result"], 1)
        self.assertTrue(report["files"]["advanced"]["truncated"])
        self.assertFalse(report["history_scan_complete_within_scope"])
        self.assertIsNone(report["counts"]["model_predictions_evaluated"])


if __name__ == "__main__":
    unittest.main()
