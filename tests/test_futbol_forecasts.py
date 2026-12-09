import copy
import sys
import unittest
from datetime import datetime,timedelta,timezone
sys.path.insert(0,"scripts")
from update_futbol_forecasts import build,markets,validate,predict,MODEL

NOW=datetime(2026,12,9,15,tzinfo=timezone.utc)
KICK=NOW+timedelta(hours=5)
GAME={"id":"100","start":KICK.isoformat(),"state":"pre","neutral":False,"home":{"id":"11"},"away":{"id":"22"}}

def input_data():
    game=copy.deepcopy(GAME)
    c={"schema_version":1,"source":"ESPN","updated_at":NOW.isoformat(),"competitions":{"e":{"games":[game]}}}
    rows={}
    for i in range(24):
        h,a=("t_local","t_road") if i%2==0 else ("t_road","t_local")
        rows[f"m_{i}"]=event(h,a,NOW-timedelta(days=1+i),2 if i%3 else 1,1)
    g={"season":"2026","league_id":"l_test","teams":{"11":"t_local","22":"t_road"},"events":rows}
    h={"schema_version":1,"source":"PitchAPI","updated_at":NOW.isoformat(),"competitions":{"e":g}}
    return c,h

def event(home,away,time,a,b):
    return {"home":home,"away":away,"start":time.isoformat(),"status":"verified","score":[a,b],
            "metrics":{"home":{"goals":a,"xg":1.5,"shots":10},"away":{"goals":b,"xg":.9,"shots":8}}}

class ForecastTests(unittest.TestCase):
    def test_markets(self):
        m=markets(1.65,1.05)
        self.assertAlmostEqual(sum(m["p_1x2"]),1)
        self.assertTrue(.50<m["over_2_5"]<.51)
        self.assertTrue(.48<m["home_over_1_5"]<.50)
        self.assertTrue(.26<m["home_minus_1_5"]<.28)
        self.assertEqual([len(m["totals"][k]) for k in ("match","home","away")],[6,4,4])
        self.assertAlmostEqual(m["totals"]["match"][2],m["over_2_5"])
        self.assertAlmostEqual(m["totals"]["home"][1],m["home_over_1_5"])
        self.assertAlmostEqual(m["totals"]["away"][1],m["away_over_1_5"])
        self.assertTrue(all(all(a>b for a,b in zip(v,v[1:])) for v in m["totals"].values()))
    def test_freeze_and_result(self):
        c,h=input_data(); d=build(c,h,None,NOW);validate(d,NOW)
        self.assertEqual(len(d["forecasts"]),1)
        original=copy.deepcopy(d["forecasts"])
        self.assertEqual(next(iter(original.values()))["model"],MODEL)
        early=build(c,h,d,NOW+timedelta(hours=1))
        self.assertEqual(early["forecasts"],original)
        g=c["competitions"]["e"]["games"][0];g.update(complete=True,state="post");g["home"]["score"]=2;g["away"]["score"]=1
        h["competitions"]["e"]["events"]["m_final"]=event("t_local","t_road",KICK,2,1)
        done=build(c,h,d,KICK+timedelta(hours=3))
        validate(done,KICK+timedelta(hours=3))
        self.assertEqual(done["forecasts"],original)
        self.assertEqual(done["evaluation"]["overall"]["n"],1)
        self.assertFalse(done["evaluation"]["overall"]["first_review"])
        self.assertIn("baseline",done["evaluation"]["overall"])
        # No forecast can be minted retrospectively.
        fresh=build(c,h,None,KICK+timedelta(hours=3))
        self.assertEqual(fresh["forecasts"],{})
    def test_no_prorroga_no_mismatched_score(self):
        c,h=input_data(); d=build(c,h,None,NOW)
        g=c["competitions"]["e"]["games"][0];g.update(complete=True,state="post");g["home"]["score"]=3;g["away"]["score"]=2
        x=event("t_local","t_road",KICK,3,2);x["status"]="not90"
        h["competitions"]["e"]["events"]["m_final"]=x
        self.assertEqual(build(c,h,d,KICK+timedelta(hours=3))["results"],{})
        x["status"]="verified";g["away"]["score"]=1
        self.assertEqual(build(c,h,d,KICK+timedelta(hours=3))["results"],{})
    def test_neutral_and_sample(self):
        c,h=input_data();group=h["competitions"]["e"];g={**GAME,"neutral":True}
        self.assertFalse(predict(g,group,NOW)[0]["home_advantage"])
        group["events"]=dict(list(group["events"].items())[:4])
        self.assertIsNone(predict(g,group,NOW)[0])
    def test_freshness_and_insufficient_time(self):
        c,h=input_data();a=build(c,h,None,KICK-timedelta(minutes=10))
        self.assertEqual(a["forecasts"],{})
        h["updated_at"]=(NOW-timedelta(days=3)).isoformat()
        with self.assertRaises(ValueError):build(c,h,None,NOW)
