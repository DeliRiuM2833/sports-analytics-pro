"""Regresiones de los formatos observados en el artefacto de Actions."""
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from probe_player_sources import (
    archive_identifier_fields, dictionary_tables, joined_time_samples, missing_nhl_fields,
)

FIXTURE = json.loads((ROOT / "tests/fixtures/player-source-schemas.json").read_text(encoding="utf-8"))


class PlayerSourceSchemas(unittest.TestCase):
    def test_captured_skater_file_uses_player_team(self):
        fields = archive_identifier_fields("skaters", FIXTURE["moneypuck_skaters_columns"])
        self.assertEqual(fields, {"team": "playerTeam", "subject": "playerId"})

    def test_captured_lines_use_line_id_and_not_player_id(self):
        fields = archive_identifier_fields("lines", FIXTURE["moneypuck_lines_columns"])
        self.assertEqual(fields, {"team": "playerTeam", "subject": "lineId"})
        broken = [x for x in FIXTURE["moneypuck_lines_columns"] if x != "lineId"] + ["playerId"]
        with self.assertRaisesRegex(ValueError, "lineId"):
            archive_identifier_fields("lines", broken)

    def test_absent_team_field_fails_without_substituting(self):
        columns = [x for x in FIXTURE["moneypuck_skaters_columns"] if x != "playerTeam"]
        with self.assertRaisesRegex(ValueError, "playerTeam"):
            archive_identifier_fields("skaters", columns)

    def test_captured_nhl_summary_and_time_are_different_reports(self):
        self.assertEqual(missing_nhl_fields("nhl_skater_summary", FIXTURE["nhl_summary_rows"]), [])
        self.assertEqual(missing_nhl_fields("nhl_skater_timeonice", FIXTURE["nhl_timeonice_rows"]), [])
        self.assertNotIn("timeOnIce", FIXTURE["nhl_summary_rows"][0])

    def test_missing_time_cannot_become_zero(self):
        row = dict(FIXTURE["nhl_summary_rows"][0])
        row.pop("timeOnIcePerGame")
        self.assertIn("timeOnIcePerGame", missing_nhl_fields("nhl_skater_summary", [row]))

    def test_time_comparison_joins_identity_not_row_order(self):
        rows = FIXTURE["nhl_summary_rows"][:2]
        times = [{"playerId": row["playerId"], "gameId": row["gameId"],
                  "teamAbbrev": row["teamAbbrev"], "gamesPlayed": 1,
                  "timeOnIce": row["timeOnIcePerGame"]} for row in reversed(rows)]
        checks = joined_time_samples(rows, times)["matched_appearances"]
        self.assertEqual(len(checks), 2)
        self.assertTrue(all(row["matches"] for row in checks))
        times[0]["timeOnIce"] += 10
        checks = joined_time_samples(rows, times)["matched_appearances"]
        self.assertEqual(sum(not row["matches"] for row in checks), 1)

    def test_multiple_appearances_do_not_compare_average_and_total(self):
        row = dict(FIXTURE["nhl_summary_rows"][0])
        row["gamesPlayed"] = 2
        with self.assertRaisesRegex(ValueError, "una sola aparición"):
            joined_time_samples([row], [{**row, "timeOnIce": row["timeOnIcePerGame"] * 2}])

    def test_dictionary_skips_preamble(self):
        text = ('*****MoneyPuck.com Player and Team Data******,\n,\n'
                'General Terms,Description\nI_F,Individual For\n,\n'
                'Column Name,Description\nicetime,Ice time in seconds\n'
                'I_F_xGoals,Expected Goals\n')
        columns, terms = dictionary_tables(text)
        self.assertEqual([row["name"] for row in columns], ["icetime", "I_F_xGoals"])
        self.assertEqual(terms, [{"name": "I_F", "description": "Individual For"}])


if __name__ == "__main__":
    unittest.main()
