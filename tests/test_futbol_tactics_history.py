import sys
from datetime import datetime, timezone
from pathlib import Path
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from update_futbol_tactics import select_jobs

class TestTacticalHistory(unittest.TestCase):
    def test_latest_five_per_team_precedes_deeper_window_without_using_future_finals(self):
        events={}
        for day in range(1,12):
            events["m_A"+str(day)]={"start":f"2026-12-{day:02d}T15:00Z","home":"t_A","away":"t_C","status":"verified"}
            events["m_B"+str(day)]={"start":f"2026-12-{day:02d}T15:00Z","home":"t_D","away":"t_B","status":"verified"}
        events["m_A8"]["status"]="incomplete"
        g={"id":"1","state":"pre","start":"2026-12-10T20:00Z","home":{"id":"a"},"away":{"id":"b"}}
        ctx={"schema_version":1,"source":"ESPN","competitions":{"e":{"games":[g]}}}
        h={"competitions":{"e":{"events":events,"teams":{"a":"t_A","b":"t_B"}}}}
        sample,checks=select_jobs(h,ctx,datetime(2026,12,9,12,tzinfo=timezone.utc),cap=9)
        self.assertEqual({mid for _,mid,_ in sample},{"m_A7","m_A6","m_A5","m_A4","m_B8","m_B7","m_B6","m_B5","m_B4"})
        self.assertEqual(len(checks[0][3]["home"]),4)
        self.assertEqual(len(checks[0][3]["away"]),5)
    def test_skip_placeholders_and_games_already_underway(self):
        g={"id":"1","state":"in","start":"2026-12-09T13:00Z","home":{"id":"a"},"away":{"id":"b"}}
        ctx={"schema_version":1,"source":"ESPN","competitions":{"e":{"games":[g,dict(g,id="2",state="pre",dateTBD=True)]}}}
        h={"competitions":{"e":{"events":{},"teams":{"a":"t_A","b":"t_B"}}}}
        self.assertEqual(select_jobs(h,ctx,datetime(2026,12,9,12,tzinfo=timezone.utc)),([],[]))
