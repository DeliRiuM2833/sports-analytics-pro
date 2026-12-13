from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import nba_lineups as n

P=["Hugo González","Derrick White","Paul George","Neemias Queta","Jayson Tatum"]
Q=P[:-1]+["Mike Conley"]
G={"id":"401909452","status":"scheduled","startTimeUTC":"2026-12-06T00:30Z",
   "awayTeam":{"id":"2","abbrev":"BOS"},"homeTeam":{"id":"8","abbrev":"DET"}}
T=datetime(2026,12,6,0,20,tzinfo=timezone.utc)
def row(state,names):return {"state":state,"players":names}
def espn(state="pre"):
    box=[]
    for side in n.SIDES:
        box.append({"team":{"id":G[side+"Team"]["id"]},"statistics":[{"athletes":[
            {"starter":True,"athlete":{"displayName":p}} for p in P]}]})
    return {"header":{"competitions":[{"id":G["id"],"date":G["startTimeUTC"],"status":{"type":{
        "state":state,"name":"STATUS_SCHEDULED"}},"competitors":[
            {"homeAway":s,"id":G[s+"Team"]["id"]} for s in n.SIDES]}]},"boxscore":{"players":box}}

class LineupTests(unittest.TestCase):
    def test_names_can_vary_in_order_and_accents(self):
        d=n.resolve({n.NBA:row("explicit",P),n.ESPN:row("explicit",list(reversed(["Hugo Gonzalez",*P[1:]])))})
        self.assertEqual(d["state"],"confirmed")
        self.assertEqual(len(d["agreement"]),2)
    def test_expected_publications_are_not_votes(self):
        d=n.resolve({n.NBA:row("projected",P),n.ROTO:row("projected",P),n.ESPN:row("explicit",P)})
        self.assertEqual(d["state"],"one_source")
        self.assertEqual(n.resolve({n.ROTO:row("projected",P)})["state"],"projected")
    def test_conflict_and_latest_official_out(self):
        self.assertEqual(n.resolve({n.NBA:row("explicit",P),n.ESPN:row("explicit",Q)})["state"],"disputed")
        self.assertEqual(n.resolve({n.NBA:row("explicit",P),n.ESPN:row("explicit",P)},["Hugo Gonzalez"])["state"],"disputed")
        self.assertFalse(n.lineup(P[:4]+P[:1]))
    def test_espn_validates_identity_and_phase(self):
        self.assertEqual(n.parse_espn(espn(),G),({"away":P,"home":P},True))
        self.assertEqual(n.parse_espn(espn("in"),G),({},False))
        with self.assertRaises(ValueError):n.parse_espn(espn(),{**G,"id":"999999999"})
    def test_nba_excludes_live_or_historical_flags(self):
        match={"gameId":"0022601201"}
        box={"gameId":match["gameId"],"gameStatus":1,"period":0,
             **{s+"Team":{"teamTricode":G[s+"Team"]["abbrev"],"players":[
                 {"name":p,"starter":"1"} for p in P]} for s in n.SIDES}}
        self.assertEqual(n.parse_nba({"game":box},match,G),({"away":P,"home":P},True))
        box.update(gameStatus=2,period=1)
        self.assertEqual(n.parse_nba({"game":box},match,G),({},False))
    def test_rotowire_uses_explicit_status_and_full_names_and_date(self):
        people="".join(f'<li class="lineup__player"><a href="/basketball/player/x" title="{p}">Short name</a></li>' for p in P)
        lists=''.join(f'<ul class="lineup__list {c}"><li class="lineup__status">{v}</li>{people}<li class="lineup__title">MAY NOT PLAY</li><li><a href="/basketball/player/p" title="Not A Starter">Injury list</a></li></ul>'
                      for c,v in [("is-visit","Expected Lineup"),("is-home","Confirmed Lineup")])
        parser=n.Roto();parser.feed(f'<div class="page-title__secondary">Starting lineups for December 5, 2026</div><div class="lineup is-nba"><div class="lineup__time">7:30 PM ET</div><a class="lineup__team is-visit"><div class="lineup__abbr">BOS</div></a><a class="lineup__team is-home"><div class="lineup__abbr">DET</div></a>{lists}</div>')
        self.assertEqual(n.roto_match(parser,G),{"away":row("projected",P),"home":row("explicit",P)})
        self.assertEqual(n.roto_match(parser,{**G,"startTimeUTC":"2026-12-06T01:00Z"}),{})
    def test_no_backfill_at_tipoff(self):
        def no_request(*_):self.fail("no requests after tip")
        cutoff=n.instant(G["startTimeUTC"])
        result=n.build({"date":"2026-12-05","games":[G],"contexts":{}},{},no_request,lambda:cutoff)
        self.assertEqual(result["games"],{})
    def test_stale_rows_mirror_the_45_minute_display_rule(self):
        cutoff=n.instant(G["startTimeUTC"])
        def result(checked):
            return {"games":{G["id"]:{"checked_at":checked.isoformat(),"cutoff":G["startTimeUTC"]}}}
        # Checked 46 minutes ago, tipoff still ahead: the page hides it.
        self.assertEqual(n.stale_rows(result(cutoff-timedelta(hours=2)),cutoff-timedelta(minutes=74)),[G["id"]])
        # Fresh check, and a check that is old only after tipoff: not stale.
        self.assertEqual(n.stale_rows(result(cutoff-timedelta(minutes=30)),cutoff-timedelta(minutes=10)),[])
        self.assertEqual(n.stale_rows(result(cutoff-timedelta(hours=3)),cutoff+timedelta(minutes=5)),[])
        self.assertEqual(n.stale_rows({"games":{"x":{"checked_at":"bad","cutoff":G["startTimeUTC"]}}},cutoff),[])
    def test_fetch_outage_is_not_a_confirmed_source(self):
        def failed(*_):raise OSError("offline")
        self.assertIsNone(n.collect(G,{},n.Roto(),[],failed,lambda:T))
if __name__=="__main__":unittest.main()
