import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from update_futbol_lineups import match_ids, normalize, side

K="2026-12-09T20:00Z"
G={"id":"123","start":K,"home":{"id":"1","score":1},"away":{"id":"2","score":0}}
H={"teams":{"1":"t_HOME","2":"t_AWAY"}}
F={"id":"m_MATCH","status":"not_started","time_utc":K,"home_team":{"id":"t_HOME"},"away_team":{"id":"t_AWAY"}}

def xi(confirmed=True):
    return {"confirmed":confirmed,"formation":"4-3-3",
            "starters":[{"player_id":"p_"+str(i),"name":"Player "+str(i),"position_id":i,"shirt_number":i+1} for i in range(11)]}

class Lineups(unittest.TestCase):
    def test_explicit_true_false_or_missing(self):
        self.assertEqual(side(xi())["status"],"confirmed")
        v=xi();v["starters"][10]["position_id"]=105
        self.assertEqual(side(v)["starters"][-1]["slot"],105)
        self.assertEqual(side(xi(False))["status"],"projected")
        self.assertEqual(side(xi("true"))["status"],"missing")
        v=xi();v["starters"][-1]=v["starters"][0]
        self.assertEqual(side(v)["status"],"missing")
        self.assertIsNone(side(xi())["absences"])
    def test_no_orientation_guess(self):
        p={"match_id":"m_MATCH","home_team":{"id":"t_HOME"},"away_team":{"id":"t_AWAY"},"home":xi()}
        self.assertEqual(normalize(p,"m_MATCH",("t_HOME","t_AWAY"))["away"]["status"],"missing")
        self.assertIsNone(normalize(p,"m_MATCH",("t_AWAY","t_HOME")))
        self.assertIsNone(normalize(p,"m_WRONG",("t_HOME","t_AWAY")))
    def test_join_is_unique_and_timed(self):
        self.assertEqual(len(match_ids(H,[G],[F],"pre")),1)
        self.assertEqual(match_ids(H,[G],[F,dict(F,id="m_OTHER")],"pre"),[])
        self.assertEqual(match_ids(H,[G],[dict(F,time_utc="2026-12-09T21:00Z")],"pre"),[])
        self.assertEqual(match_ids(H,[G],[dict(F,status="finished")],"pre"),[])
        other={**G,"id":"124"}
        self.assertEqual(match_ids(H,[G,other],[F],"pre"),[])
    def test_final_requires_score(self):
        m={"status":"verified","start":K,"home":"t_HOME","away":"t_AWAY","score":[1,0]}
        self.assertEqual(len(match_ids(H,[G],[("m_MATCH",m)],"post")),1)
        self.assertEqual(match_ids(H,[G],[("m_MATCH",{**m,"score":[0,1]})],"post"),[])
