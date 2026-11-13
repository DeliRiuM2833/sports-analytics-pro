"""Pruebas con evidencia reducida de la revisión de fuentes en Actions."""
import copy
import json
from pathlib import Path
import sys
from datetime import timedelta
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from lineup_data import (build_document, combine_team, dfo_observation, espn_observation,
                         group_result, identify, instant, metadata, nhl_observation, registry)
from build_lineups_candidate import article_date

F = json.loads((ROOT / "tests/fixtures/lineup-sources.json").read_text(encoding="utf-8"))
GAME = F["game"]
NOW = instant(F["observed_at"]) + timedelta(minutes=1)
START = instant(GAME["startTimeUTC"])


def observations(side="away"):
    players = registry(F["rosters"][side])
    team, other = GAME[side + "Team"], GAME[("home" if side == "away" else "away") + "Team"]
    return players, [
        dfo_observation(F["dfo"][side], F["metadata"]["dfo_" + side], team, players, NOW, START),
        nhl_observation(F["article_text"], F["metadata"]["nhl"], team, other, players, NOW, START),
        espn_observation(F["espn"], F["metadata"]["espn"], team, players, NOW, START),
    ]


def team_pair():
    result = {}
    for side in ("away", "home"):
        players, sources = observations(side)
        result[side] = combine_team(GAME[side + "Team"], players, sources)
    return result


class LineupData(unittest.TestCase):
    def test_captured_sources_are_readable_but_not_confirmed(self):
        players, sources = observations()
        self.assertTrue(all(s["status"] == "observed" for s in sources))
        team = combine_team(GAME["awayTeam"], players, sources)
        self.assertNotEqual(team["lineup_status"], "confirmed")
        self.assertTrue(all(g["status"] != "confirmed" for g in team["special_units"]))

    def test_names_use_official_aliases_and_dorsal(self):
        players = registry(F["rosters"]["away"])
        self.assertEqual(identify("Gabriel Perreault", players, "f1", 94)["player_id"], "8484210")
        self.assertEqual(identify("Joe Veleno", players)["player_id"], "8480813")
        self.assertEqual(identify("Matthew Roberson", players, "d3")["identity_status"], "unmatched")

    def test_same_name_needs_position_or_number(self):
        players = registry(F["rosters"]["home"])
        self.assertEqual(identify("Elias Pettersson", players)["identity_status"], "ambiguous")
        self.assertEqual(identify("Elias Pettersson", players, "f1")["player_id"], "8480012")
        self.assertEqual(identify("Elias Pettersson", players, "d1")["player_id"], "8483678")

    def test_equal_projections_do_not_become_confirmed(self):
        _, sources = observations()
        first = copy.deepcopy(sources[0])
        second = copy.deepcopy(first)
        second.update(provider="NHL", origin_url="https://www.nhl.com/news/test")
        result = group_result("f1", 3, [first, second])
        self.assertEqual(result["support_count"], 2)
        self.assertEqual(result["status"], "projected")

    def test_explicit_match_and_distinct_origins_required(self):
        _, sources = observations()
        first = copy.deepcopy(sources[0])
        second = copy.deepcopy(first)
        second.update(provider="NHL", explicitly_confirmed=True, game_match_verified=True)
        self.assertEqual(group_result("f1", 3, [first, second])["status"], "projected")
        second["origin_url"] = "https://www.nhl.com/news/announcement"
        self.assertEqual(group_result("f1", 3, [first, second])["status"], "confirmed")
        second["groups"]["f1"][0]["player_id"] = "1234567"
        self.assertEqual(group_result("f1", 3, [first, second])["status"], "disputed")

    def test_provider_cannot_vote_twice(self):
        players, sources = observations()
        with self.assertRaisesRegex(ValueError, "proveedor"):
            combine_team(GAME["awayTeam"], players, [sources[0], sources[0]])

    def test_chytil_discrepancy_not_available_from_projection(self):
        players, sources = observations("home")
        team = combine_team(GAME["homeTeam"], players, sources)
        injury = next(p for p in team["injuries"] if p["player_id"] == "8480078")
        self.assertEqual(injury["status"], "disputed")
        self.assertIn("ESPN", [e["provider"] for e in injury["evidence"]])
        self.assertTrue(injury["projected_by"])

    def test_espn_active_flag_does_not_cancel_injury(self):
        players, sources = observations("home")
        entry = next(p for p in sources[2]["injuries"] if p["player_id"] == "8480078")
        self.assertEqual(entry["availability"], "unavailable")
        self.assertFalse(sources[2]["announced_available"])

    def test_pp_pk_are_published_and_separate(self):
        _, sources = observations()
        self.assertEqual(len(sources[0]["groups"]["pp1"]), 5)
        self.assertEqual(len(sources[0]["groups"]["pk1"]), 4)
        self.assertNotIn("pp1", sources[1]["groups"])
        self.assertFalse(sources[0]["explicitly_confirmed"])

    def test_article_publication_and_opponent_must_match(self):
        self.assertEqual(article_date(F["article_html"]), F["metadata"]["nhl"]["reported_at"])
        players = registry(F["rosters"]["away"])
        meta = dict(F["metadata"]["nhl"], reported_at=None)
        result = nhl_observation(F["article_text"], meta, GAME["awayTeam"], GAME["homeTeam"], players, NOW, START)
        self.assertEqual(result["status"], "unavailable")
        other = {"commonName": {"default": "Bruins"}}
        result = nhl_observation(F["article_text"], F["metadata"]["nhl"], GAME["awayTeam"], other, players, NOW, START)
        self.assertEqual(result["reason"], "opponent_not_matched_in_article")

    def test_source_after_start_cannot_vote(self):
        meta = dict(F["metadata"]["dfo_away"], checked_at=START.isoformat())
        self.assertEqual(metadata("Daily Faceoff", meta, START, START)["status"], "unavailable")

    def test_no_capture_is_not_rebuilt_after_start(self):
        document = build_document({"date": "2026-11-13", "games": [GAME]},
                                  {str(GAME["id"]): team_pair()}, now=START + timedelta(minutes=1))
        pair = document["games"][str(GAME["id"])]
        self.assertEqual(pair["status"], "no_pregame_snapshot")
        self.assertNotIn("away", pair)

    def test_started_capture_frozen_without_mutation(self):
        schedule = {"date": "2026-11-13", "games": [GAME]}
        old = build_document(schedule, {str(GAME["id"]): team_pair()}, now=NOW)
        original = copy.deepcopy(old)
        new = build_document(schedule, {}, old, START + timedelta(minutes=1))
        pair = new["games"][str(GAME["id"])]
        self.assertTrue(pair["frozen"])
        self.assertEqual(pair["away"], old["games"][str(GAME["id"])]["away"])
        self.assertEqual(old, original)

    def test_missing_roster_not_complete_coverage(self):
        result = build_document({"date": "2026-11-13", "games": [GAME]}, {}, now=NOW)
        self.assertFalse(result["structural_coverage_complete"])
        self.assertFalse(result["all_lineups_confirmed"])


if __name__ == "__main__":
    unittest.main()
