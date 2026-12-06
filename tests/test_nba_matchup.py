import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1] / "scripts"))
from nba_context import pending_opponent, normalize_event
from nba_matchup import STATS, build, parse_page, summarize, zone


def shot(tid,aid,x,y,v=2,made=True):
    return dict(teamId=tid,actionId=aid,xLegacy=x,yLegacy=y,shotDistance=round((x*x+y*y)**.5/10),
                isFieldGoal=1,shotValue=v,shotResult="Made" if made else "Missed",subType="Layup")


def example():
    teams={"awayTeam":("AAA","1",20),"homeTeam":("BBB","2",30)}
    g={"gameId":"0022600001","gameStatus":3,"gameTimeUTC":"2026-12-05T00:00:00Z","postgameCharts":{}}
    event={"id":"100","startTimeUTC":g["gameTimeUTC"]}
    for i,(side,(abbr,tid,score)) in enumerate(teams.items(),1):
        event[side]={"abbrev":abbr,"id":tid,"score":score}
        g[side]={"teamId":i,"teamTricode":abbr,"score":score,"statistics":dict(zip(STATS,[1,2,0,1]))}
        g["postgameCharts"][side]={"teamId":i,"statistics":{"pointsFastBreak":i*3,"points":score}}
    rows=[shot(1,1,0,20),shot(1,2,234,30,3,False),shot(2,3,5,70),shot(2,4,54,240,3,False)]
    return {"game":g,"playByPlay":{"gameId":g["gameId"],"actions":rows}},event


class Tactical(unittest.TestCase):
    def test_zone_boundaries(self):
        for (x,y,v),expected in [
            ((0,40,2),"rim"),((0,41,2),"paint"),((80,130,2),"paint"),((81,130,2),"mid"),
            ((220,89,3),"corner"),((-224,90,3),"corner"),((219,100,3),"arc"),((220,91,3),"arc"),
            ((240,-54,3),"unknown"),((0,0,3),"unknown"),((0,0,2),"rim")]:
            with self.subTest(expected=expected,xy=(x,y,v)):
                self.assertEqual(zone(shot(1,1,x,y,v)),expected)
        self.assertEqual(zone({**shot(1,1,0,0),"subType":"Jump Shot"}),"unknown")
        self.assertEqual(zone({**shot(1,1,80,0),"shotDistance":0}),"unknown")

    def test_matches_official_and_keeps_sides(self):
        page,g=example()
        box=parse_page(page,g,page["game"]["gameId"])
        w=summarize([g,{"id":"missing"}],{g["id"]:box},"2")
        self.assertEqual((w["expected"],w["verified"]),(2,1))
        self.assertEqual(w["for"]["zones"]["paint"],[1,1])
        self.assertEqual(w["against"]["zones"]["corner"],[0,1])
        self.assertEqual(w["against"]["fast_break"],[3,1])
        self.assertEqual(w["for"]["fast_break"],[6,1])
        page["game"]["postgameCharts"]["homeTeam"]["teamId"]=42
        self.assertIsNone(parse_page(page,g,page["game"]["gameId"])["home"]["fast_break"])

    def test_fails_closed(self):
        page,g=example()
        for altered in [
            {**page["game"],"gameStatus":2},
            {**page["game"],"gameTimeUTC":"2026-12-06T00:00:00Z"},
        ]:
            with self.assertRaises(ValueError):
                parse_page({**page,"game":altered},g,page["game"]["gameId"])
        for mutation in ("drop","duplicate","wrong-score","wrong-shot-value","wrong-id"):
            pp,ev=copy.deepcopy(page),copy.deepcopy(g)
            a=pp["playByPlay"]["actions"]
            if mutation=="drop": a.pop()
            if mutation=="duplicate": a[0]["actionId"]=a[1]["actionId"]
            if mutation=="wrong-score": ev["awayTeam"]["score"]=42
            if mutation=="wrong-shot-value": a[0]["shotValue"]=3
            if mutation=="wrong-id": pp["playByPlay"]["gameId"]="0022601234"
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                parse_page(pp,ev,page["game"]["gameId"])

    def test_tbd_does_not_invalidate_the_rest_of_an_espn_schedule(self):
        event={"id":"401937080","date":"2026-12-08T05:00Z","competitions":[{
            "status":{"type":{"name":"STATUS_SCHEDULED","state":"pre","completed":False}},
            "competitors":[{"homeAway":"away","team":{"id":"24","abbreviation":"SA"}},
                           {"homeAway":"home","team":{"id":"-1","abbreviation":"TBD"}}]}]}
        self.assertTrue(pending_opponent(event))
        invalid=copy.deepcopy(event)
        invalid["competitions"][0]["competitors"][1]["team"]["id"]="bad"
        self.assertFalse(pending_opponent(invalid))
        with self.assertRaises(ValueError):
            normalize_event(invalid)
        resolved=copy.deepcopy(event)
        resolved["competitions"][0]["competitors"][1]["team"].update(id="6",abbreviation="DAL")
        self.assertFalse(pending_opponent(resolved))
        self.assertEqual(normalize_event(resolved)["homeTeam"]["id"],"6")
        live=copy.deepcopy(event)
        live["competitions"][0]["status"]["type"].update(name="STATUS_IN_PROGRESS",state="in")
        self.assertFalse(pending_opponent(live))

    def test_cutoff_and_fixed_windows(self):
        from unittest.mock import patch
        page,game=example()
        target={**game,"id":"200","status":"scheduled","startTimeUTC":"2026-12-06T00:00:00Z","season_type":2}
        history=[{**game,"id":str(i),"startTimeUTC":f"2026-12-0{i}T00:00:00Z",
                  "status":"final","time_valid":True,"season_type":2} for i in range(1,8)]
        pool={e["id"]:e for e in history[:5]}
        histories={(tid,2):history for tid in ("1","2")}
        box=parse_page(page,game,page["game"]["gameId"])
        contexts={"200":{s:{"windows":{"season":{"n":5}}} for s in ("away","home")}}
        with patch("nba_matchup.collect_history",return_value=(histories,pool)):
            result=build({"date":"2026-12-05","games":[target],"contexts":contexts},None,
                         read=lambda g:box,nba=lambda *_:self.fail("Cached games must not download"))
        w=result["games"]["200"]["teams"]["away"]["windows"]["five"]
        self.assertEqual((w["expected"],w["verified"],w["for"]["attempts"]),(5,5,10))


if __name__=="__main__":
    unittest.main()
