import copy
from datetime import datetime, timezone
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from update_nba_styles import REQUEST_TIMEOUT, TIME_BUDGET_SECONDS, build as _build, params_for, parse

def build(*args,**kwargs):
    kwargs.setdefault("pause",lambda _:None)
    return _build(*args,**kwargs)

KEYS=["SEASON_ID","TEAM_ID","TEAM_ABBREVIATION","PLAY_TYPE","TYPE_GROUPING","GP","POSS","PTS","POSS_PCT","PPP"]

def payload(p):
    return {"parameters":p.copy(),"resultSets":[{"name":"SynergyPlayType","headers":KEYS,"rowSet":[
        ["22026",1610612738,"BOS",p["PlayType"],p["TypeGrouping"],22,100,110,.2,1.1],
        ["22026",1610612765,"DET",p["PlayType"],p["TypeGrouping"],21,120,108,.19,.9],
    ]}]}

def context():
    g={"id":"1","startTimeUTC":"2026-12-07T00:00:00Z","season_type":2,"status":"scheduled",
       "awayTeam":{"id":"2","abbrev":"BOS"},"homeTeam":{"id":"8","abbrev":"DET"}}
    return {"date":"2026-12-06","season":{"year":2027,"label":"2026-27"},"games":[g],
            "contexts":{"1":{s:{"windows":{"season":{"n":23}}} for s in ("away","home")}}}

def at(h):
    return datetime(2026,12,6,h,tzinfo=timezone.utc)


class Styles(unittest.TestCase):
    def test_frequency_counts_and_type_directions(self):
        d=build(context(),request=payload,clock=lambda:at(14))
        self.assertEqual(d["coverage"]["full"],1)
        self.assertEqual(d["coverage"]["tables_ok"],10)
        r=d["games"]["1"]["teams"]
        self.assertEqual(r["away"]["offensive"]["transition"]["freq"],.20)
        self.assertEqual(r["home"]["defensive"]["roll"]["ppp"],.90)

    def test_reject_wrong_filters_short_sample_and_bad_ppp(self):
        p=params_for("2026-27",2,"handler","defensive")
        bad=payload(p)
        bad["parameters"]["TypeGrouping"]="offensive"
        with self.assertRaises(ValueError): parse(bad,p,2027,2)
        bad=payload(p)
        bad["resultSets"][0]["rowSet"][0][-1]=1.42
        bad["resultSets"][0]["rowSet"][1][-4]=8
        self.assertEqual(parse(bad,p,2027,2),{})

    def test_never_backfill_and_retain_valid_snapshot(self):
        c=context()
        good=build(c,request=payload,clock=lambda:at(14))
        c["games"][0]["status"]="live"
        no=build(c,request=lambda _:self.fail("Do not query after tip"),clock=lambda:at(23))
        self.assertEqual(no["games"],{})
        keep=build(c,good,request=payload,clock=lambda:at(23))
        self.assertEqual(keep["games"],good["games"])
        c["games"][0]["startTimeUTC"]="2026-12-07T00:30:00Z"
        self.assertEqual(build(c,good,request=payload,clock=lambda:at(23))["games"],{})

    def test_cutoff_straddle_and_gp_guard(self):
        c=context()
        ends=iter([at(23),datetime(2026,12,7,0,tzinfo=timezone.utc)])
        self.assertEqual(build(c,request=payload,clock=lambda:next(ends))["games"],{})
        c["contexts"]["1"]["home"]["windows"]["season"]["n"]=20
        r=build(c,request=payload,clock=lambda:at(14))["games"]["1"]
        self.assertEqual(r["teams"]["home"]["defensive"],{})


    def test_retry_once_and_network_failure_coverage(self):
        calls=[]
        def flaky(p):
            calls.append(p["PlayType"])
            if len(calls)%2:
                raise TimeoutError("read timed out")
            return payload(p)
        d=build(context(),request=flaky,clock=lambda:at(14))
        self.assertEqual(d["coverage"]["tables_ok"],10)
        self.assertEqual(d["coverage"]["tables_failed"],0)
        def down(p):
            raise TimeoutError("read timed out")
        d=build(context(),request=down,clock=lambda:at(14))
        self.assertEqual(d["coverage"]["tables_ok"],0)
        self.assertEqual(d["coverage"]["network_failed"],10)
        self.assertEqual(d["games"],{})

    def test_time_budget_stops_new_tables_and_counts_network_failures(self):
        # Worst case must end inside the 10-minute publish job even when the
        # source hangs on every request.
        self.assertLess(TIME_BUDGET_SECONDS + 2 * (REQUEST_TIMEOUT + 2), 600)
        ticks=[0]
        def advancing():
            ticks[0]+=200
            return ticks[0]
        d=build(context(),request=payload,clock=lambda:at(14),timer=advancing)
        self.assertEqual(d["coverage"]["tables_expected"],10)
        self.assertLess(d["coverage"]["tables_ok"],10)
        self.assertEqual(d["coverage"]["tables_ok"]+d["coverage"]["network_failed"],10)


if __name__=="__main__":
    unittest.main()
