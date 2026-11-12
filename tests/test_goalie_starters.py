"""Anuncios sintéticos de prueba; el selector no participa en su cálculo."""
import copy
import json
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from goalie_starters import build_starters, extract_page_props

GAME = {"id": 2026020293, "startTimeUTC": "2026-11-12T00:00:00Z",
        "awayTeam": {"id": 14, "abbrev": "TBL"}, "homeTeam": {"id": 7, "abbrev": "BUF"}}
SCHEDULE = {"date": "2026-11-11", "games": [GAME]}
CHECKED = "2026-11-11T23:30:00+00:00"
NOW = datetime(2026, 11, 11, 23, 30, tzinfo=timezone.utc)


def props():
    return {"date": "2026-11-11", "data": [{
        "date": "2026-11-11", "dateGmt": "2026-11-12T00:00:00.000Z",
        "awayTeamAbbreviation": "TBL", "homeTeamAbbreviation": "BUF",
        "awayGoalieName": "Andrei Vasilevskiy", "awayGoalieId": 2413,
        "awayNewsStrengthName": "Likely", "awayNewsCreatedAt": "2026-11-11T20:00:00Z",
        "awayNewsSourceName": "Autor de prueba", "awayNewsSourceUrl": "https://example.com/news",
        "homeGoalieName": "Portero de prueba", "homeGoalieId": 12,
        "homeNewsStrengthName": "Confirmed", "homeNewsCreatedAt": "2026-11-11T21:00:00Z",
        "awayMoneyline": 1.8, "homeMoneyline": 2.1, "homeGoalieFantasySalary": 100,
    }]}


def stats():
    return {"date": "2026-11-11", "games": {"2026020293": {
        "status": "ok", "reference_start_time_utc": GAME["startTimeUTC"],
        "away": {"team_id": 14, "goalies": {
            "8476883": {"id": "8476883", "name": "Andrei Vasilevskiy", "headshot": None}}},
        "home": {"team_id": 7, "goalies": {
            "99": {"id": "99", "name": "Portero de prueba", "headshot": None}}},
    }}}


def result(page=None, roster=None, previous=None, now=NOW, checked=CHECKED):
    return build_starters(SCHEDULE, page or props(), stats() if roster is None else roster,
                          checked, previous=previous, now=now)


def pair(document):
    return document["games"]["2026020293"]


class GoalieStartersTests(unittest.TestCase):
    def test_statuses_and_provider_id_are_separate_from_nhl_id(self):
        document = result()
        self.assertTrue(document["coverage_verified"])
        self.assertTrue(document["identity_verified"])
        self.assertEqual(pair(document)["away"]["status"], "projected")
        self.assertEqual(pair(document)["home"]["status"], "confirmed")
        self.assertEqual(pair(document)["away"]["player_id"], "8476883")
        self.assertEqual(pair(document)["away"]["source_player_id"], "2413")
        serialized = json.dumps(document).lower()
        self.assertNotIn("moneyline", serialized)
        self.assertNotIn("fantasysalary", serialized)

    def test_named_candidate_without_strength_is_pending(self):
        page = props(); page["data"][0]["awayNewsStrengthName"] = None
        row = pair(result(page))["away"]
        self.assertEqual(row["status"], "pending")
        self.assertEqual(row["goalie_name"], "Andrei Vasilevskiy")

    def test_unknown_status_fails_closed(self):
        page = props(); page["data"][0]["awayNewsStrengthName"] = "Undocumented"
        row = pair(result(page))["away"]
        self.assertEqual(row["status"], "pending")
        self.assertEqual(row["status_reason"], "unrecognized_status")

    def test_unique_normalized_name_required(self):
        page = props(); page["data"][0]["awayGoalieName"] = "ANDRÉI VASILEVSKIY"
        self.assertEqual(pair(result(page))["away"]["player_id"], "8476883")
        registry = stats()
        registry["games"]["2026020293"]["away"]["goalies"]["777"] = {
            "id": "777", "name": "Andrei Vasilevskiy", "headshot": None}
        row = pair(result(page, registry))["away"]
        self.assertIsNone(row["player_id"])
        self.assertEqual(row["identity_status"], "ambiguous")

    def test_unknown_or_other_team_goalie_is_not_assigned_an_id(self):
        page = props(); page["data"][0]["awayGoalieName"] = "Portero de prueba"
        document = result(page)
        self.assertIsNone(pair(document)["away"]["player_id"])
        self.assertFalse(document["identity_verified"])
        self.assertEqual(pair(document)["away"]["status"], "projected")

    def test_date_teams_and_utc_start_bind_the_fixture(self):
        for key, value in (("awayTeamAbbreviation", "PHI"),
                           ("homeTeamAbbreviation", "EDM"),
                           ("dateGmt", "2026-11-12T01:00:00Z"),
                           ("date", "2026-11-10")):
            page = props(); page["data"][0][key] = value
            with self.subTest(key=key):
                self.assertEqual(pair(result(page))["source_status"], "no_listing")

    def test_duplicate_listings_are_rejected(self):
        page = props(); page["data"].append(copy.deepcopy(page["data"][0]))
        with self.assertRaisesRegex(ValueError, "duplicados"):
            result(page)

    def test_future_news_cannot_confirm_a_goalie(self):
        page = props(); page["data"][0]["homeNewsCreatedAt"] = "2026-11-12T00:01:00Z"
        row = pair(result(page))["home"]
        self.assertEqual(row["status"], "pending")
        self.assertEqual(row["status_reason"], "future_or_poststart_news")

    def test_prestart_snapshot_is_frozen_and_new_poststart_claim_is_ignored(self):
        old = result()
        page = props(); page["data"][0]["awayGoalieName"] = "Otro portero"
        after = datetime(2026, 11, 12, 1, tzinfo=timezone.utc)
        current = result(page, previous=old, now=after, checked="2026-11-12T01:00:00Z")
        self.assertTrue(pair(current)["frozen"])
        self.assertEqual(pair(current)["away"]["goalie_name"], "Andrei Vasilevskiy")
        self.assertEqual(pair(current)["checked_at"], CHECKED)
        absent = result(page, now=after, checked="2026-11-12T01:00:00Z")
        self.assertEqual(pair(absent)["status"], "no_pregame_snapshot")
        self.assertIsNone(pair(absent)["away"]["goalie_name"])

    def test_missing_listing_does_not_refresh_old_confirmation_time(self):
        old = result()
        page = {"date": SCHEDULE["date"], "data": []}
        newer = datetime(2026, 11, 11, 23, 45, tzinfo=timezone.utc)
        current = result(page, previous=old, now=newer, checked=newer.isoformat())
        self.assertEqual(pair(current)["checked_at"], CHECKED)
        self.assertEqual(pair(current)["source_status"], "no_listing")
        self.assertEqual(pair(current)["last_attempt_at"], newer.isoformat())

    def test_extractor_rejects_wrong_date_and_duplicate_scripts(self):
        html = '<script id="__NEXT_DATA__" type="application/json">' + json.dumps({
            "props": {"pageProps": props()}}) + '</script>'
        self.assertEqual(len(extract_page_props(html, SCHEDULE["date"])["data"]), 1)
        with self.assertRaises(ValueError):
            extract_page_props(html, "2026-11-12")
        with self.assertRaises(ValueError):
            extract_page_props(html + html, SCHEDULE["date"])

    def test_stale_or_wrong_fixture_roster_does_not_supply_identity(self):
        registry = stats(); registry["date"] = "2026-11-10"
        self.assertIsNone(pair(result(roster=registry))["away"]["player_id"])
        registry = stats(); registry["games"]["2026020293"]["reference_start_time_utc"] = "2026-11-12T01:00:00Z"
        self.assertIsNone(pair(result(roster=registry))["away"]["player_id"])


if __name__ == "__main__":
    unittest.main()
