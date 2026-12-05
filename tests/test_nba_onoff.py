import copy
import unittest
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from nba_onoff import clock, replay, summarize


def fixture(ot=False):
    periods=5 if ot else 4
    a=h=0
    teams={}
    players={}
    games={}
    actions=[]
    pages=["NATIONAL BASKETBALL ASSOCIATION\nFriday, December 4, 2026\n"]
    code="20261204/VISHOM"
    for side,prefix,base in (("away","Visitantes",10),("home","Locales",20)):
        tid=base
        players[side]=[{"personId":base*100+i,"firstName":"A" if side=="away" else "B","familyName":v,
                        "statistics":{"minutes":f"{periods*6 if i in (0,5) else 48+(5 if ot else 0)}:00"}}
                       for i,v in enumerate(("Uno","Dos","Tres","Cuatro","Cinco","Seis"))]
        if ot:
            for i in (0,5):
                players[side][i]["statistics"]["minutes"]="26:30"
        teams[side+"Team"]={"teamId":tid,"teamTricode":code[-6:-3] if side=="away" else code[-3:],
                            "teamName":prefix,"players":players[side],"inactives":[],"periods":[],
                            "statistics":{"fieldGoalsAttempted":periods,"freeThrowsAttempted":periods*2 if side=="away" else 0,
                                          "reboundsOffensive":0,"turnovers":0}}
        games[side+"Team"]={"id":str(tid),"abbrev":teams[side+"Team"]["teamTricode"],"score":None}
    for q in range(1,periods+1):
        end=int(q>4)
        full="PT05M00.00S" if end else "PT12M00.00S"
        half="PT02M30.00S" if end else "PT06M00.00S"
        half_book="02:30" if end else "06:00"
        def play(kind,sub,t, tid, text=""):
            actions.append({"actionType":kind,"subType":sub,"period":q,"clock":t,"teamId":tid,"personId":0,
                            "scoreHome":str(h) if kind!="Substitution" else "",
                            "scoreAway":str(a) if kind!="Substitution" else "","description":text})
        play("period","start",full,0)
        h+=2
        play("Made Shot","Jump Shot","PT04M00.00S" if end else "PT08M00.00S",20)
        a+=1
        play("Free Throw","Free Throw 1 of 2",half,10)
        play("Substitution","",half,10,"SUB: Seis FOR Uno")
        play("Substitution","",half,20,"SUB: Seis FOR Uno")
        a+=1
        play("Free Throw","Free Throw 2 of 2",half,10)
        a+=2
        play("Made Shot","Jump Shot","PT01M00.00S",10)
        play("period","end","PT00M00.00S",0)
        for side,score in (("away",4),("home",2)):
            teams[side+"Team"]["periods"].append({"period":q,"score":score})
        quarter=["1st QUARTER","2nd QUARTER","3rd QUARTER","4th QUARTER","1st OVERTIME"][q-1]
        draw=lambda hh,aa: f"{hh}-{aa}    "+("TIE" if hh==aa else f"{hh-aa:+}")
        pages.append(f"{quarter}\nLocales Starters: B.Uno B.Dos B.Tres B.Cuatro B.Cinco\n"
                     f"Visitantes Starters: A.Uno A.Dos A.Tres A.Cuatro A.Cinco\n"
                     f"08:00   Shot                  {draw(h,a-4)}\n"
                     f"{half_book}    First       {draw(h,a-3)}\n"
                     f"{half_book}                        SUB: A.Seis FOR A.Uno\n"
                     f"{half_book}    SUB: B.Seis FOR B.Uno\n"
                     f"{half_book}    Last        {draw(h,a-2)}\n"
                     f"01:00                           {draw(h,a)}     Shot")
    for side,score in (("away",a),("home",h)):
        teams[side+"Team"]["score"]=games[side+"Team"]["score"]=score
    g={"gameId":"0022609999","gameCode":code,"gameStatus":3,"period":periods,"gameTimeUTC":"2026-12-05T00:00:00Z",**teams}
    page={"game":g,"playByPlay":{"gameId":g["gameId"],"actions":actions}}
    exp={"id":"1","startTimeUTC":g["gameTimeUTC"],**games}
    return page,"\f".join(pages),exp


class OnOff(unittest.TestCase):
    def test_order_on_equal_clock(self):
        page,book,g=fixture()
        box=replay(page,book,g)
        team=box["teams"]["10"]
        self.assertEqual(team["totals"],[288000,16,8,8,4])
        self.assertEqual(team["players"]["1000"]["on"],[144000,4,8,0,4])
        self.assertEqual(team["players"]["1000"]["off"],[144000,12,0,8,0])
        # Wrong ordering after the first shot changes players' scoring even though minutes and final match.
        page["playByPlay"]["actions"][2],page["playByPlay"]["actions"][3]=page["playByPlay"]["actions"][3],page["playByPlay"]["actions"][2]
        with self.assertRaisesRegex(ValueError,"Minutos o reparto"):
            replay(page,book,g)

    def test_extra_period_counts(self):
        p,b,g=fixture(ot=True)
        self.assertEqual(replay(p,b,g)["teams"]["10"]["totals"][0],318000)
        self.assertEqual(clock("PT00M14.80S"),1480)

    def test_wrong_game_wrong_minutes_and_missing_book_lineup(self):
        p,b,g=fixture()
        bad=copy.deepcopy(g);bad["awayTeam"]["score"]=999
        with self.assertRaises(ValueError):
            replay(p,b,bad)
        wrong=copy.deepcopy(p)
        wrong["game"]["awayTeam"]["players"][0]["statistics"]["minutes"]="23:00"
        with self.assertRaisesRegex(ValueError,"Minutos"):
            replay(wrong,b,g)
        with self.assertRaisesRegex(ValueError,"Falta un quinteto"):
            replay(p,b.split("\f4th QUARTER")[0],g)

    def test_absent_vs_bench_and_coverage(self):
        p,b,g=fixture()
        x=replay(p,b,g)
        y=copy.deepcopy(x)
        y["teams"]["10"]["players"].pop("1000")
        y["teams"]["10"]["absent"]["1000"]="A Uno"
        rows=summarize([{"id":"1"},{"id":"2"},{"id":"3"}],{"1":x,"2":y},"10",{"1000":"A Uno",**{id:v["name"] for id,v in x["teams"]["10"]["players"].items()}})
        self.assertEqual((rows["expected"],rows["verified"]),(3,2))
        a=rows["players"]["1000"]
        self.assertEqual([a[k]["games"] for k in ("on","off","absent")],[1,1,1])
        self.assertEqual(a["absent"]["values"][0],288000)
        self.assertEqual(a["off"]["values"][0],144000)


if __name__=="__main__":
    unittest.main()
