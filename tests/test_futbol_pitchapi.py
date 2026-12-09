import unittest
from datetime import datetime, timezone
from scripts.probe_futbol_pitchapi import LEAGUES, league_for, regulation_xg, run, settled

FIXTURE={"id":"m_001","status":"finished","time_utc":"2026-12-01T19:00:00Z",
         "home_team":{"id":"t_1"},"away_team":{"id":"t_2"},"score_home":2,"score_away":1}
def sheet(match_id="m_001"):
    return {"match_id":match_id,"periods":[
        {"period":"FirstHalf","shots":[{"id":"s_a","team_id":"t_1","expected_goals":0.52}]},
        {"period":"SecondHalf","shots":[{"id":"s_b","team_id":"t_2","expected_goals":0.71}]},
        {"period":"ExtraTimeFirstHalf","shots":[{"id":"s_c","team_id":"t_1","expected_goals":0.25}]},
    ]}

class Probe(unittest.TestCase):
    def test_catalogue_never_matches_a_different_serie_a(self):
        _,names,countries=LEAGUES[2]
        catalog=[{"id":"l_brazil","name":"Serie A","country_code":"BRA"},
                 {"id":"l_italy","name":"Serie A","country_code":"ITA"}]
        self.assertEqual(league_for(catalog,names,countries)["id"],"l_italy")
    def test_regulation_only_and_fixture_id(self):
        self.assertEqual(regulation_xg(FIXTURE,sheet()),(0.52,0.71))
        self.assertIsNone(regulation_xg(FIXTURE,sheet("m_002")))
    def test_missing_or_double_counted_shot_is_not_zero(self):
        a=sheet();a["periods"][1]["shots"][0]["expected_goals"]=None
        self.assertIsNone(regulation_xg(FIXTURE,a))
        a=sheet();a["periods"][1]["shots"][0]["id"]="s_a"
        self.assertIsNone(regulation_xg(FIXTURE,a))
    def test_upcoming_final_lookalike_is_excluded(self):
        now=datetime(2026,12,2,tzinfo=timezone.utc)
        self.assertTrue(settled(FIXTURE,now))
        self.assertFalse(settled(dict(FIXTURE,status="not_started"),now))
        self.assertFalse(settled(dict(FIXTURE,time_utc="2027-12-01T19:00:00Z"),now))
    def test_report_retains_missing_competitions(self):
        def get(path,**query):
            if path=="/leagues":return {"leagues":[{"id":"l_1","name":"Premier League","country_code":"ENG"}]}
            if path=="/leagues/l_1/matches":return {"matches":[FIXTURE]}
            if path=="/matches/m_001/shots":return sheet()
            self.fail(path)
        rows=run(get,now=datetime(2026,12,2,tzinfo=timezone.utc))
        self.assertEqual(len(rows),9)
        self.assertEqual(rows[0][1:3],(1,1))
        self.assertEqual(rows[1][1:3],(0,0))
