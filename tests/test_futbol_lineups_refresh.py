import json
from copy import deepcopy
from datetime import datetime,timedelta
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from refresh_futbol_lineups import anchor_games,merge_row,refresh,when
from verify_futbol_lineups_snapshot import audit

class TestWindow(unittest.TestCase):
    def setUp(self):
        self.c=json.loads(Path("data/futbol/context.json").read_text())
        self.h=json.loads(Path("data/futbol/history.json").read_text())
        self.old=json.loads(Path("data/futbol/lineups.json").read_text())
        code=self.code="uefa.champions";gid=self.gid="401915282"
        # Replay the pre-kickoff snapshot, even after the live calendar moves on.
        game=next(g for g in self.c["competitions"][code]["games"] if g["id"]==gid)
        self.g={**deepcopy(game),"state":"pre","complete":False,"dateTBD":False}
        self.row=self.old["competitions"][code]["games"][gid]
        self.now=when(self.row["observed_at"])
    def test_confirmed_is_never_queried_again(self):
        c=deepcopy(self.c)
        c["competitions"][self.code]["games"]=[self.g]
        self.assertFalse(anchor_games(c,self.old,self.now))
        self.assertFalse(anchor_games(self.c,self.old,when(self.row["kickoff"])+timedelta(days=30)))
    def test_one_outage_never_replaces_confirmed(self):
        x=deepcopy(self.row);x["home"]["status"]="projected"
        self.assertEqual(merge_row(self.row,x,self.g),self.row)
        x["observed_at"]=self.row["kickoff"]
        self.assertEqual(merge_row(self.row,x,self.g),self.row)
    def test_two_polls_switch_projected_to_confirmed_in_actual_match(self):
        c=deepcopy(self.c);c["competitions"][self.code]["games"]=[self.g]
        c["competitions"]={self.code:c["competitions"][self.code]}
        h=self.h["competitions"][self.code]
        pid=self.row["pitch_id"]
        ids={s:h["teams"][self.g[s]["id"]] for s in ("home","away")}
        previous=deepcopy(self.old)
        prev=previous["competitions"][self.code]["games"][self.gid]
        prev["home"]["status"]="projected";prev["away"]["status"]="projected"
        called=[]
        def source(path,**query):
            called.append(path)
            if path.endswith("/matches"):
                self.assertEqual(query,{"status":"upcoming"})
                return {"league":{"id":h["league_id"]},"matches":[{"id":pid,"status":"upcoming",
                    "time_utc":self.g["start"],**{s+"_team":{"id":ids[s]} for s in ids}}]}
            assert path.endswith("/"+pid+"/lineups")
            return {"match_id":pid,**{s+"_team":{"id":ids[s]} for s in ids},**{s:{
                "confirmed":True,"formation":self.row[s]["formation"],"starters":[
                {"player_id":x["id"],"name":x["name"],"position_id":x["slot"]}
                for x in self.row[s]["starters"]]} for s in ids}}
        result,total,changed=refresh(source,c,self.h,previous,self.now,lambda:self.now)
        self.assertEqual((total,changed),(1,1))
        self.assertEqual(len(called),2)
        result_row=result["competitions"][self.code]["games"][self.gid]
        self.assertEqual([result_row[s]["status"] for s in ids],["confirmed","confirmed"])
        self.assertEqual(refresh(source,c,self.h,result,self.now,lambda:self.now),(None,0,0))
        self.assertEqual(len(called),2)
        later=when(self.row["kickoff"])
        self.assertEqual(refresh(source,c,self.h,previous,self.now,lambda:later),(None,1,0))
    def test_live_and_final_games_are_not_polled(self):
        c=deepcopy(self.c)
        for state in ("in","post"):
            with self.subTest(state=state):
                c["competitions"][self.code]["games"]=[{**self.g,"state":state,"complete":state=="post"}]
                self.assertFalse(anchor_games(c,{"competitions":{}},self.now))
    def test_seed_passes_validation(self):
        v=audit(self.old,self.c)
        self.assertGreaterEqual(v.get("pre_confirmed",0),4)
