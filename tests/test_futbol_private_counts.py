from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from futbol_private_counts import capture, settle
from test_futbol_corners_cards import Match

MOCK=dict(reference=10,estimate=9,p_ref=[.65,.5,.35],p_est=[.6,.45,.3])


class PrivateCapture(TestCase):
    def setUp(self):
        self.now=datetime(2026,12,9,23,tzinfo=timezone.utc)
        self.source=dict(updated_at=self.now.isoformat(),competitions={"x":dict(teams={"1":"a","2":"b"})})

    def fixture(self,key,minutes,**kwargs):
        return dict(id=key,start=(self.now+timedelta(minutes=minutes)).isoformat(),complete=False,
                    state="pre",timeValid=True,dateTBD=False,home={"id":"1"},away={"id":"2"})|kwargs

    def test_capture_only_verified_upcoming_and_no_late_start(self):
        games=[self.fixture("proper",20),self.fixture("late",14),
               self.fixture("live",30,state="in"),self.fixture("delayed",30,dateTBD=True)]
        ctx=dict(updated_at=self.now.isoformat(),competitions={"x":{"games":games}})
        with patch("futbol_private_counts.pack",return_value=[]),patch("futbol_private_counts.project",return_value=MOCK):
            snapshot=capture(ctx,self.source,self.source,self.now)
        self.assertEqual([v["fixture_id"] for v in snapshot["fixtures"].values()],["proper"])
        valid=Match("x","official",self.now+timedelta(minutes=20),"a","b",(3,4))
        with patch("futbol_private_counts.pack",return_value=[valid]):
            self.assertEqual(settle(snapshot,self.source,self.source)["corners"]["n"],1)
        with patch("futbol_private_counts.pack",return_value=[valid,valid]):
            self.assertEqual(settle(snapshot,self.source,self.source)["corners"]["n"],0)

    def test_does_not_capture_from_stale_source(self):
        old=dict(self.source,updated_at=(self.now-timedelta(days=3)).isoformat())
        with self.assertRaisesRegex(ValueError,"vigente"):
            capture(self.source,old,self.source,self.now)
