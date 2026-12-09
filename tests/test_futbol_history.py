import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from update_futbol_history import anchors, refresh, summary
from probe_futbol_pitchapi import APIError
NOW=datetime(2026,12,9,tzinfo=timezone.utc)
D="2026-12-08T19:00:00Z"
def m(i="m_1",d=D,a="t_1",b="t_2"):
    return {"id":i,"time_utc":d,"status":"finished","score_home":2,"score_away":1,
            "home_team":{"id":a,"name":"Manchester United"},
            "away_team":{"id":b,"name":"Leeds United"}}
def fixture(i="m_1"):
    return {"match_id":i,"periods":[{"period":"FirstHalf","shots":[{"id":"s_1","team_id":"t_1","is_on_target":True,"expected_goals":.6}]},
        {"period":"SecondHalf","shots":[{"id":"s_2","team_id":"t_2","is_on_target":False,"expected_goals":.2}]}]}
ES={"id":"1","start":D,"complete":True,"neutral":False,"home":{"id":"10","name":"Man Utd","score":2},"away":{"id":"20","name":"Leeds","score":1}}
CT={"competitions":{"eng.1":{"games":[ES]}}}
EMPTY={"competitions":{}}
class TestHistory(unittest.TestCase):
    def get_api(self, matches, requests, unavailable=False):
        def get(path,**_):
            if path=="/leagues":return {"leagues":[{"id":"l_eng","name":"Premier League","country_code":"ENG"}]}
            if path=="/leagues/l_eng/matches":
                if unavailable:raise APIError("HTTP 503")
                return {"league":{"id":"l_eng","season":"2026/2027"},"matches":matches}
            requests.append(path)
            return fixture(path.split("/")[-2])
        return get
    def test_build_incremental_and_no_duplicate_requests(self):
        req=[]
        old=refresh(self.get_api([m()],req),CT,EMPTY,EMPTY,now=NOW)
        self.assertEqual(len(req),1)
        req.clear()
        current=refresh(self.get_api([m(),m("m_2","2026-12-08T21:00:00Z")],req),CT,EMPTY,EMPTY,old,now=NOW)
        self.assertEqual(req,["/matches/m_2/shots"])
        self.assertEqual(len(current["competitions"]["eng.1"]["events"]),2)
        self.assertEqual(current["refresh"]["eng.1"]["reused"],1)
    def test_outage_preserves_last_good_and_partial_catalog_retains_old(self):
        old=refresh(self.get_api([m()],[]),CT,EMPTY,EMPTY,now=NOW)
        closed=refresh(self.get_api([],[],True),CT,EMPTY,EMPTY,old,now=NOW)
        self.assertEqual(closed["competitions"]["eng.1"]["events"],old["competitions"]["eng.1"]["events"])
        current=refresh(self.get_api([m("m_2","2026-12-08T21:00:00Z")],[]),CT,EMPTY,EMPTY,old,now=NOW)
        self.assertIn("m_1",current["competitions"]["eng.1"]["events"])
    def test_conflicted_identity_is_not_reused(self):
        x=anchors("eng.1",[ES],[m(),m("m_2",a="t_3")],NOW,{"10":"t_1"})
        # Both candidates have identical scheduled attributes, so neither can anchor.
        self.assertEqual(x[1],{})
        distinct=dict(ES,start="2026-12-08T22:00:00Z")
        links,_=anchors("eng.1",[ES,distinct],[m(),m("m_2","2026-12-08T22:00:00Z",a="t_3")],NOW,{"10":"t_1"})
        self.assertNotIn("10",links)
    def test_coverage_aliases_still_require_same_result_and_kickoff(self):
        es = {**ES, "home":{"id":"1","name":"Deportivo","score":2},
              "away":{"id":"2","name":"Racing","score":1}}
        p = m()
        p["home_team"]["name"] = "Deportivo A Coruña"
        p["away_team"]["name"] = "Racing Santander"
        self.assertEqual(anchors("esp.1",[es],[p],NOW)[0], {"1":"t_1","2":"t_2"})
        self.assertEqual(anchors("eng.1",[es],[p],NOW)[0], {})
        self.assertEqual(anchors("esp.1",[es],[dict(p,score_home=1)],NOW)[0], {})
        self.assertEqual(anchors("esp.1",[es],[dict(p,time_utc="2026-12-08T20:00:00Z")],NOW)[0], {})
        duplicate = {**p,"id":"m_3","home_team":{"id":"t_3","name":"Deportivo A Coruña"}}
        self.assertEqual(anchors("esp.1",[es],[p,duplicate],NOW)[0], {})
    def test_extra_time_not_counted_as_ninety(self):
        raw=fixture();raw["periods"].append({"period":"ExtraTimeFirstHalf","shots":[]})
        self.assertEqual(summary(m(),raw),("not90",None))
