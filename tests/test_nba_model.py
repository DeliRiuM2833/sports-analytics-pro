import copy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from nba_model import capture, compare, aggregate
from update_nba_model import run

NOW=datetime(2026,12,6,17,tzinfo=timezone.utc)
G={"id":"401937096","date":"2026-12-06","startTimeUTC":"2026-12-06T20:30Z",
   "status":"scheduled","time_valid":True,"season_type":2,"neutral":False,
   "awayTeam":{"id":"21","name":"Phoenix","score":0},"homeTeam":{"id":"10","name":"Houston","score":0}}
C={"date":G["date"],"sport":"NBA","schema_version":1,"updated_at":NOW.isoformat(),"games":[G]}
def stats(side):
    row={"ortg":109 if side=="away" else 117,"drtg":110,"pace":99,"points":113}
    return {"team_id":G[side+"Team"]["id"],"windows":{"all":{k:{"expected":n,"verified":n,"stats":row}
            for k,n in (("ten",10),("season",22))}}}
P={"date":G["date"],"schema_version":1,"updated_at":NOW.isoformat(),"games":{G["id"]:{
    "cutoff":G["startTimeUTC"],"teams":{s:stats(s) for s in ("away","home")}
}}}

class Model(unittest.TestCase):
    def test_forecast_is_coherent_and_deterministic(self):
        r=capture(G,C,P,NOW)
        self.assertEqual(r,capture(G,C,P,NOW))
        f=r["forecast"]
        self.assertEqual(sum(f["bins"]),f["simulations"])
        self.assertTrue(.50<f["home_win"]<1)
        self.assertAlmostEqual(sum(f["points"].values()),f["total"],delta=.11)

    def test_requires_real_pregame_inputs_and_complete_team_window(self):
        self.assertIsNone(capture(G,C,P,datetime(2026,12,6,20,21,tzinfo=timezone.utc)))
        self.assertIsNone(capture(dict(G,status="live"),C,P,NOW))
        self.assertIsNone(capture(G,C,dict(P,date="2026-12-05"),NOW))
        self.assertIsNone(capture(G,C,dict(P,updated_at=(NOW+timedelta(seconds=1)).isoformat()),NOW))
        p=copy.deepcopy(P);p["games"][G["id"]]["teams"]["away"]["windows"]["all"]["season"]["verified"]=20
        self.assertIsNone(capture(G,C,p,NOW))

    def test_evaluation_uses_same_identity_and_timely_publication(self):
        r=capture(G,C,P,NOW)
        f=copy.deepcopy(G);f["status"]="final";f["homeTeam"]["score"]=110;f["awayTeam"]["score"]=103
        self.assertIsNone(compare(r,f,None))
        self.assertIsNone(compare(r,f,datetime(2026,12,6,20,29,tzinfo=timezone.utc)))
        self.assertIsNone(compare(r,dict(f,startTimeUTC="2026-12-06T21:00Z"),NOW))
        high_resolution={**r,"captured_at":(NOW+timedelta(microseconds=734_000)).isoformat()}
        self.assertIsNotNone(compare(high_resolution,f,NOW))
        self.assertIsNone(compare(high_resolution,f,NOW-timedelta(seconds=1)))
        e=compare(r,f,NOW+timedelta(minutes=1))
        self.assertEqual(e["errors"]["baseline"],{"brier":.25,"mae_team":6.5,"mae_total":13})
        self.assertEqual(aggregate([e])["games"],1)
        self.assertIsNone(aggregate([])["metrics"]["model"]["brier"])

    def test_registry_remains_immutable_and_preview_cannot_add_record(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            for src,name in ((C,"context"),(P,"performance")):(root/(name+".json")).write_text(json.dumps(src))
            status=run(root,clock=lambda:NOW,preview=True)
            self.assertTrue(status["preview"])
            self.assertFalse((root/"model_registry").exists())
            run(root,clock=lambda:NOW)
            p=root/"model_registry"/(G["id"]+".json");original=p.read_text()
            invalid=run(root,clock=lambda:NOW+timedelta(minutes=15),evidence=lambda p:None)
            self.assertEqual(invalid["games"][G["id"]]["state"],"publication_unverified")
            accepted=run(root,clock=lambda:NOW+timedelta(minutes=15),evidence=lambda p:NOW+timedelta(seconds=1))
            self.assertEqual(accepted["games"][G["id"]]["state"],"captured")
            self.assertEqual(p.read_text(),original)
            c=copy.deepcopy(C);c["games"][0]["startTimeUTC"]="2026-12-06T21:30Z"
            (root/"context.json").write_text(json.dumps(c))
            stat=run(root,clock=lambda:NOW+timedelta(minutes=20))
            self.assertEqual(stat["games"][G["id"]]["state"],"fixture_changed")
            self.assertEqual(p.read_text(),original)

if __name__=="__main__":unittest.main()
