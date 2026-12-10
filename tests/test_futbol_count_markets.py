from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import test_futbol_corners_cards as experiment


class MarketReviewTests(TestCase):
    def test_excludes_mismatched_ids_refuses_missing_counts_and_preserves_zero(self):
        start="2026-09-01T23:00:00+00:00"
        row=dict(start=start,home="a",away="b",regulation=True,
                 signature=[start,"a","b",1,0],
                 metrics=dict(home=dict(corners=0,yellow_cards=1),away=dict(corners=3)))
        official=dict(status="verified",signature=row["signature"])
        src=lambda events:dict(source="PitchAPI",competitions={"x":dict(events=events,season="26",league_id="l")})
        self.assertEqual(experiment.pack(src({"g":row}),src({"g":official}),"corners")[0].counts,(0,3))
        self.assertFalse(experiment.pack(src({"g":row}),src({"g":official}),"yellow_cards"))
        official["signature"]=[start,"a","b",0,1]
        self.assertFalse(experiment.pack(src({"g":row}),src({"g":official}),"corners"))
        official["signature"]=row["signature"]
        row["regulation"]=False
        self.assertFalse(experiment.pack(src({"g":row}),src({"g":official}),"corners"))

    def test_never_uses_same_caracas_day_other_competition_or_future_game(self):
        start=datetime(2026,9,20,23,tzinfo=timezone.utc)
        match=lambda offset,**kw:experiment.Match(kw.get("league","x"),str(offset),start+offset,"a","b",kw.get("counts",(3,3)))
        target=match(timedelta())
        older=[match(timedelta(days=-n)) for n in range(30,0,-1)]
        first=experiment.project(target,older,(5.5,6.5,7.5))
        self.assertIsNotNone(first)
        extra=[match(timedelta(hours=-4),counts=(20,20)),match(timedelta(days=1),counts=(20,20)),
               match(timedelta(days=-1),league="z",counts=(20,20))]
        self.assertEqual(first,experiment.project(target,older+extra,(5.5,6.5,7.5)))

    def test_low_team_sample_means_no_forecast(self):
        start=datetime(2026,9,20,23,tzinfo=timezone.utc)
        target=experiment.Match("x","g",start,"debut","b",(4,4))
        prior=[experiment.Match("x",str(n),start-timedelta(days=n),"a","b",(4,4)) for n in range(1,31)]
        self.assertIsNone(experiment.project(target,prior,(5.5,6.5,7.5)))

    def test_poisson_and_overdispersed_totals_decrease_across_lines(self):
        for alpha in (0,.04,.2):
            p=[experiment.over_probability(9.8,alpha,line) for line in (8.5,9.5,10.5)]
            self.assertTrue(1>p[0]>p[1]>p[2]>0)

    def test_small_sample_is_never_marked_ready(self):
        start=datetime(2026,9,20,23,tzinfo=timezone.utc)
        matches=[experiment.Match("x","g",start,"a","b",(5,5))]
        with patch.object(experiment,"project",return_value=dict(reference=8,estimate=10,p_ref=[.5]*3,p_est=[1,1,0])):
            result=experiment.audit(matches,matches[0].day,(8.5,9.5,10.5))
        self.assertEqual(result["verdict"],"muestra_insuficiente")
