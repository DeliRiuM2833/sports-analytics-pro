import sys
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from nba_players import FIELDS, PAIRS, COUNTS, parse_players, statline, team_report, build

def values(**override):
    data=dict.fromkeys(COUNTS.values(),"0")
    data.update(dict.fromkeys(PAIRS.values(),"0-0"))
    data.update({"minutes":"48",**override})
    return data

def make_box():
    v1=values(points="5", **{PAIRS["fg"]:"2-4",PAIRS["tp"]:"1-2","rebounds":"2","offensiveRebounds":"1","defensiveRebounds":"1"})
    keys=list(v1)
    def row(i,v,played=True):
        return {"athlete":{"id":i,"displayName":f"Player {i}"},"didNotPlay":not played,"starter":played,"stats":list(v.values()) if played else []}
    groups=[{"team":{"id":tid},"statistics":[{"keys":keys,"athletes":[row(tid*100+i,v1 if i==1 else values(),i<6) for i in range(1,7)]}]} for tid in (1,2)]
    totals={"points":5,"fgm":2,"fga":4,"threem":1,"threea":2,"ftm":0,"fta":0,"tov":0}
    return {"boxscore":{"players":groups}},{"minutes":48,"teams":{"1":totals,"2":totals}}

def game(gid,day):
    return {"id":gid,"startTimeUTC":f"2026-12-{day:02d}T20:30Z","date":f"2026-12-{day:02d}","time_valid":True,
        "status":"final","season_type":2,"awayTeam":{"id":"1","abbrev":"ONE"},"homeTeam":{"id":"2","abbrev":"TWO"}}

class Players(unittest.TestCase):
    def test_rebounds_and_shooting_validate(self):
        for v in (values(rebounds="3"),values(points="1"),values(**{PAIRS["fg"]:"2-1"})):
            with self.assertRaises(ValueError):statline(v)

    def test_dnp_is_not_a_zero_appearance(self):
        raw,clock=make_box()
        with patch("nba_players.parse_box",return_value=clock):
            by_team=parse_players(raw,{})
        self.assertIsNone(by_team["1"]["106"]["play"])
        self.assertEqual(by_team["1"]["102"]["play"][2+FIELDS.index("pts")],0)
        self.assertEqual(by_team["1"]["101"]["play"][2+FIELDS.index("usage_num")],400*2880)
        past=[game("2",2),game("1",1)]
        out=team_report("1",past,{"1":None,"2":by_team},{"players":[{"player":"101, Player","status":"Out"}]})
        self.assertEqual((out["verified"],out["expected"]),(1,2))
        self.assertEqual(next(x for x in out["players"] if x["id"]=="106")["rows"],[])
        self.assertEqual(next(x for x in out["players"] if x["id"]=="101")["status"],"Out")

    def test_box_totals_check(self):
        raw,clock=make_box()
        raw["boxscore"]["players"][0]["statistics"][0]["athletes"].pop(0)
        with patch("nba_players.parse_box",return_value=clock):
            with self.assertRaises(ValueError):parse_players(raw,{})

    def test_preserves_exact_cutoff_and_counts(self):
        raw,clock=make_box()
        with patch("nba_players.parse_box",return_value=clock):data=parse_players(raw,{})
        now=game("2",2);past=game("1",1);future=game("3",3);same={**now,"id":"4"}
        ctx={"games":[now],"date":now["date"],"contexts":{"2":{side:{"windows":{"season":{"n":1}}}
                              for side in ("away","home")}}}
        history={(i,2):[future,past,same,now] for i in ("1","2")}
        with patch("nba_players.collect_boxes",return_value=(history,{"1":data,"2":data,"3":data,"4":data})):
            result=build(ctx,None)
        self.assertEqual(result["games"]["2"]["teams"]["home"]["games"],[["1","2026-12-01","ONE",True]])

if __name__=="__main__":unittest.main()
