import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from update_nba_player_tracking import build,parse,query

def response(p, *, value=0, actual=3, minutes=30, gp=1):
    a,b=("AST","POTENTIAL_AST") if p["PtMeasureType"]=="Passing" else ("REB","REB_CHANCES")
    return {"parameters":p,"resultSets":[{"headers":["PLAYER_ID","PLAYER_NAME","TEAM_ID","TEAM_ABBREVIATION","GP","MIN",a,b],
                     "rowSet":[[27,"J. Núñez",1610612756,"PHX",gp,minutes,actual,value]]}]}

class Tracking(unittest.TestCase):
    def test_dates_and_games_must_be_honored(self):
        p=query("2026-12-04","2026-27","Regular Season","Passing")
        r=response(p);r["parameters"]={**p,"DateTo":"12/05/2026"}
        with self.assertRaises(ValueError):parse(r,p,"Passing")
        with self.assertRaises(ValueError):parse(response(p,gp=2),p,"Passing")
        self.assertEqual(parse(response(p),p,"Passing")["PHX|jnunez"][3],0)

    def test_cutoff_same_eastern_day_and_match_only_verified(self):
        away={"id":"21","abbrev":"PHX"};home={"id":"10","abbrev":"HOU"}
        g={"id":"90","season_type":2,"startTimeUTC":"2026-12-06T20:30Z","awayTeam":away,"homeTeam":home}
        p={"schema_version":1,"date":"2026-12-06","fields":["ast","reb"],"games":{"90":{"cutoff":g["startTimeUTC"],"teams":{
            "away":{"team_id":"21","games":[["11","2026-12-05","HOU",False],["12","2026-12-06","HOU",False]],
                    "players":[{"name":"J Nunez","id":"123","rows":[[0,1800,1,3,5],[1,1800,1,3,5]]}]},
            "home":{"team_id":"10","games":[],"players":[]}
        }}}}
        con={"date":p["date"],"season":{"label":"2026-27"},"sport":"NBA","games":[g]}
        histories={gid:{**g,"status":"final","time_valid":True,"startTimeUTC":start} for gid,start in [
            ("11","2026-12-05T02:00Z"),("12","2026-12-06T02:00Z")]}
        requests=[]
        def fetch(q):
            requests.append(q["DateFrom"])
            return response(q,actual=3,value=0)
        d=build(con,p,request=fetch,history=histories)
        self.assertEqual(set(requests),{"12/04/2026","12/05/2026"})
        self.assertEqual(d["games"]["90"]["teams"]["away"]["players"]["123"],{"11":[0,None],"12":[0,None]})
        histories["12"]["startTimeUTC"]="2026-12-06T18:00Z"
        d=build(con,p,request=fetch,history=histories)
        self.assertEqual(d["games"]["90"]["teams"]["away"]["players"]["123"],{"11":[0,None]})
if __name__=="__main__":unittest.main()
