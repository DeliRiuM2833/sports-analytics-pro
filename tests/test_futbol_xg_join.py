import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from datetime import datetime, timezone
import unittest
from update_futbol_xg import match,reverse_index,compatible,collect
from probe_futbol_pitchapi import regulation_totals

NOW=datetime(2026,12,9,tzinfo=timezone.utc)
def esp():
    return {"id":"1","start":"2026-12-08T19:00:00Z","complete":True,
            "home":{"id":"10","name":"Man Utd","score":2},
            "away":{"id":"20","name":"Leeds","score":1}}
def pitch(id_="m_1",t="2026-12-08T19:00:00Z",score=2):
    return {"id":id_,"time_utc":t,"status":"finished","score_home":score,"score_away":1,
            "home_team":{"id":"t_1","name":"Manchester United"},
            "away_team":{"id":"t_2","name":"Leeds United"}}
def perf():
    return {"status":"ok","start":"2026-12-08T19:00:00Z","home":"10","away":"20",
            "stats":{"10":{"goals":2},"20":{"goals":1}}}
def shots():
    return {"match_id":"m_1","periods":[{"period":"FirstHalf","shots":[{"id":"s_1","team_id":"t_1","expected_goals":.4}]},
      {"period":"SecondHalf","shots":[{"id":"s_2","team_id":"t_2","expected_goals":.2}]},
      {"period":"ExtraTime","shots":[{"id":"s_3","team_id":"t_2","expected_goals":.9}]}]}
class Join(unittest.TestCase):
    def test_supports_exact_aliases_and_utc_time(self):
        m,e=match(esp(),reverse_index([pitch()], "eng.1",NOW),"eng.1")
        self.assertIsNone(e);self.assertEqual(m["id"],"m_1")
    def test_rejects_disagreements(self):
        for wrong in [pitch(score=3),pitch(t="2026-12-08T23:00:00Z")]:
            self.assertIsNone(match(esp(),reverse_index([wrong],"eng.1",NOW),"eng.1")[0])
    def test_rejects_duplicates(self):
        self.assertIsNone(match(esp(),reverse_index([pitch(),pitch("m_2")],"eng.1",NOW),"eng.1")[0])
    def test_regulation_shot_count_is_same_source(self):
        self.assertEqual(regulation_totals(pitch(),shots()),((.4,1),(.2,1)))
    def test_performance_requires_same_score_and_utc(self):
        self.assertTrue(compatible(perf(),esp()))
        self.assertFalse(compatible(dict(perf(),start="2026-12-05T20:00:00Z"),esp()))
    def test_output_links_espn_and_pitchapi_while_preserving_team_sides(self):
        def get(path,**q):
            if path=="/leagues":return {"leagues":[{"id":"l_1","name":"Premier League","country_code":"ENG"}]}
            if path=="/leagues/l_1/matches":return {"matches":[pitch()]}
            if path=="/matches/m_1/shots":return shots()
            self.fail(path)
        j=collect(get,{"competitions":{"eng.1":{"games":[esp()]}}},
          {"competitions":{"eng.1":{"events":{"1":perf()}}}},NOW)
        row=j["competitions"]["eng.1"]["events"]["1"]
        self.assertEqual(row["pitch_id"],"m_1");self.assertEqual(row["away"]["xg"],.2)
        self.assertEqual(row["home_id"],"10");self.assertEqual(row["home_score"],2)
        self.assertEqual(len(j["competitions"]),9)
