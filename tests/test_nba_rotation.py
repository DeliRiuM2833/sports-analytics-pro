import unittest
from copy import deepcopy
from unittest.mock import patch

from test_nba_performance import fixture, raw
from nba_rotation import build, parse_rotation, window


def box(game):
    report = raw(game)
    report["plays"] = []
    report["boxscore"]["players"] = []
    for side, offset in (("away", 100), ("home", 200)):
        tid = game[side+"Team"]["id"]
        roster = [{"athlete": {"id": str(offset+i), "displayName": f"Jugador {offset+i}"},
                   "starter": i < 5, "didNotPlay": i==7,
                   "stats": [] if i==7 else [v]} for i,v in
                  enumerate(["40:00", "40:00", "37:00", "37:00", "37:00", "43:00", "31:00", "0"])]
        report["boxscore"]["players"].append({"team": {"id": tid},
                                              "statistics": [{"keys": ["minutes"], "athletes": roster}]})
        for i, a, b in ((0, 5, 0), (1, 6, 1)):
            report["plays"].append({"type": {"id": "584"}, "period": {"number": 1},
                                    "clock": {"displayValue": "6:30"}, "team": {"id": tid},
                                    "participants":[{"athlete":{"id":str(offset+p)}} for p in (a,b)]})
    return report


class Rotation(unittest.TestCase):
    def test_overtime_and_shared_first_entry(self):
        g=fixture()
        parsed=parse_rotation(box(g),g)
        self.assertEqual(parsed["1"]["first"], ["105", "106"])
        self.assertEqual(parsed["1"]["players"]["105"]["seconds"], 43*60)
        self.assertIsNone(parsed["1"]["players"]["107"]["seconds"])

    def test_partial_first_change_never_claims_a_starter_entered_from_bench(self):
        g=fixture()
        r=box(g)
        r["plays"][0]["participants"][0]["athlete"]["id"]="102"
        self.assertIsNone(parse_rotation(r,g)["1"]["first"])
        self.assertEqual(parse_rotation(r,g)["2"]["first"], ["205", "206"])

    def test_wrong_minutes_live_and_wrong_identity_rejected(self):
        g=fixture()
        for mutate in (
            lambda r: r["boxscore"]["players"][0]["statistics"][0]["athletes"][0].update(stats=["33"]),
            lambda r: r["boxscore"]["players"][0]["statistics"][0]["athletes"][0].update(stats=[]),
            lambda r: r["header"]["competitions"][0]["status"]["type"].update(completed=False),
            lambda r: r["boxscore"]["players"][0]["team"].update(id="399"),
        ):
            r=box(g); mutate(r)
            with self.assertRaises(ValueError): parse_rotation(r,g)

    def test_rotation_comparison_uses_minutes_per_appearance_and_official_name_order(self):
        matches=[fixture(str(i)) for i in range(7)]
        games={}
        for i in range(6):
            group={"first": ["2"], "players": {
                "1":{"name":"Cade Cunningham","seconds":1800 if i in (0,1,5) else None,"starter":i in (0,1,5)},
                "2":{"name":"Banco Útil","seconds":(24 if i in (0,1,5) else 31)*60,"starter":False},
                "3":{"name":"Juan Otro","seconds":900 if i in (0,1,5) else 1200,"starter":False},
            }}
            if i==4: group["players"].pop("1")
            games[str(i)]={"1":group}
        w=window(matches,games,"1",{"state":"reported","players":[
            {"player":"Cunningham, Cade","status":"Out"},{"player":"Otro, Juan","status":"Out"}]})
        self.assertEqual((w["expected"],w["verified"],w["first_sample"]),(7,6,6))
        a=w["absences"][0]
        self.assertEqual((a["present"],a["absent"]),(3,3))
        self.assertEqual(len(a["players"]), 1)
        self.assertEqual(a["players"][0]["difference"], 7.0)
        self.assertEqual(next(p for p in w["players"] if p["id"]=="1")["minutes"],30.0)
        self.assertEqual(window(matches[:5],games,"1",{"players":[{"player":"Cunningham, Cade","status":"Out"}]})
                         ["absences"][0]["players"], [])

    def test_earliest_start_after_cutoff_and_wrong_competition_not_used(self):
        current=fixture("200","2026-12-05T00:00:00Z")
        prior=fixture("100")
        later=fixture("300","2026-12-06T00:00:00Z")
        wrong={**fixture("101"), "season_type":1}
        context={"date":"2026-12-05","games":[current],"contexts":{"200":{
            side:{"windows":{"season":{"n":1}}} for side in ("away","home")}}}
        histories={(tid,2): [prior,current,later,wrong] for tid in ("1","2")}
        rosters={g["id"]:parse_rotation(box(g),g) for g in (prior,later,wrong)}
        with patch("nba_rotation.collect_boxes",return_value=(histories,rosters)):
            r=build(context,None)
        self.assertEqual(r["games"]["200"]["teams"]["away"]["windows"]["five"]["verified"],1)


if __name__ == "__main__":
    unittest.main()
