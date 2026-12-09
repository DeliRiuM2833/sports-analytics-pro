import unittest
from scripts.update_futbol_performance import normalize, number

class PerformanceTests(unittest.TestCase):
    def sample(self):
        kickoff="2026-12-08T20:00:00Z"
        expected={"id":"99","start":kickoff,"neutral":False,"home":{"id":"1"},"away":{"id":"2"}}
        details={"header":{"id":"99","season":{"year":2026},"competitions":[{"date":kickoff,
          "status":{"type":{"name":"STATUS_FULL_TIME","completed":True}},"competitors":[
          {"id":"1","homeAway":"home","score":"0"},{"id":"2","homeAway":"away","score":"2"}]}]},
          "boxscore":{"teams":[{"team":{"id":"1"},"statistics":[{"name":"totalShots","displayValue":"7"}]},
             {"team":{"id":"2"},"statistics":[{"name":"totalShots","displayValue":"8"},
             {"name":"shotsOnTarget","displayValue":"5"}]}]}}
        return details,expected
    def test_missing_xg_is_null_and_real_zero_is_not_missing(self):
        d,e=self.sample()
        row=normalize(d,e)
        self.assertIsNone(row["stats"]["1"]["xg"])
        self.assertIsNone(row["stats"]["1"]["sot"])
        self.assertEqual(row["stats"]["1"]["goals"],0)
        self.assertEqual(row["stats"]["2"]["sot"],5)
    def test_excludes_extra_time_and_rejects_fixture_mismatch(self):
        d,e=self.sample()
        d["header"]["competitions"][0]["status"]["type"]["name"]="STATUS_FINAL_AET"
        self.assertEqual(normalize(d,e)["status"],"no_regulation_total")
        e["home"]["id"]="3"
        with self.assertRaises(ValueError): normalize(d,e)
    def test_numeric_sanity(self):
        self.assertIsNone(number("—"))
        self.assertIsNone(number("7.2"))
        self.assertEqual(number("0.7",False),0.7)
