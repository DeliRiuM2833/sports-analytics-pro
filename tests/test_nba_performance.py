import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from nba_performance import COUNTS, PAIRS, make_windows, metrics, parse_box

def fixture(gid="123", time="2026-12-02T00:00:00Z", neutral=False, side="away"):
    identities = {s+"Team":{"id":str(i),"score":score} for s,i,score in
                  [(side,1,121),("home" if side=="away" else "away",2,125)]}
    return {"id":gid,"startTimeUTC":time,"season_type":2,"neutral":neutral,
            "status":"final","time_valid":True,**identities}

def raw(g):
    def pair(name,value):
        return {"name":name,"displayValue":value}
    h=[]; box=[]
    for side in ("home","away"):
        t=g[side+"Team"]
        h.append({"team":{"id":t["id"]},"score":str(t["score"]),"homeAway":side,"linescores":[{}]*5})
        fs=("48-98","17-41","8-12") if t["id"]=="1" else ("45-87","16-38","19-35")
        stats=[pair(k,v) for k,v in zip(PAIRS.values(),fs)]
        stats += [pair(k,v) for k,v in zip(COUNTS.values(),("7","42","13") if t["id"]=="1" else ("6","39","11"))]
        box.append({"team":{"id":t["id"]},"statistics":stats})
    return {"header":{"competitions":[{"id":g["id"],"date":g["startTimeUTC"],"status":{"type":{"completed":True}},
                                       "competitors":h}]},"boxscore":{"teams":box}}

class Performance(unittest.TestCase):
    def test_box_score_and_overtime(self):
        g=fixture(); b=parse_box(raw(g),g)
        self.assertEqual(b["minutes"],53)
        self.assertEqual(b["teams"]["1"]["fga"],98)
        self.assertEqual(b["teams"]["2"]["points"],125)

    def test_reject_box_wrong_score_or_in_progress(self):
        g=fixture()
        for change in ("score","live"):
            r=raw(g);c=r["header"]["competitions"][0]
            if change=="score": c["competitors"][0]["score"]="140"
            else: c["status"]["type"]["completed"]=False
            with self.assertRaises(ValueError):parse_box(r,g)

    def test_weighted_efficiency_and_opponent_volume(self):
        g=fixture();b=parse_box(raw(g),g)
        f,a=b["teams"]["1"],b["teams"]["2"]
        m=metrics([(f,a,53),(a,f,48)])
        self.assertEqual(m["efg"],round((93+.5*33)/185,4))
        self.assertEqual(m["fgm"],46.5)
        self.assertEqual(m["opp_fta"],23.5)
        self.assertEqual(m["net"],0)
        self.assertAlmostEqual(m["pace"],48*((98+.44*12-7+13)+(87+.44*35-6+11))/101,places=3)

    def test_no_backfill_for_missing_recent_score_and_no_future(self):
        past=fixture()
        neutral=fixture("124","2026-12-01T00:00:00Z",True)
        later=fixture("125","2026-12-04T00:00:00Z")
        target=fixture("126","2026-12-03T00:00:00Z")
        w=make_windows(target,"away",[past,neutral,target,later],{"124":parse_box(raw(neutral),neutral)})
        self.assertEqual(w["all"]["five"]["expected"],2)
        self.assertEqual(w["all"]["five"]["verified"],1)
        self.assertIsNone(w["all"]["five"]["stats"])
        self.assertEqual(w["split"]["five"]["expected"],1)

    def test_venue_split_and_early_season(self):
        g=fixture(side="home")
        new=fixture("456","2026-12-03T00:00:00Z")
        w=make_windows(new,"away",[g],{g["id"]:parse_box(raw(g),g)})
        self.assertEqual(w["all"]["ten"]["expected"],1)
        self.assertEqual(w["split"]["five"]["expected"],0)
        self.assertIsNone(w["split"]["five"]["stats"])

if __name__=="__main__":
    unittest.main()
