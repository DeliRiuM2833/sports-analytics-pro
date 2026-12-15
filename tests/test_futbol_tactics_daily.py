import copy
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from update_futbol_tactics import capture_is_current, fresh_inputs, keep_complete, preserved, require_fresh_inputs, valid_row
from verify_futbol_tactics_snapshot import verify

NOW=datetime(2026,12,9,13,tzinfo=timezone.utc)
ASOF=NOW.isoformat()

def fixture():
    games={}
    metrics={}
    for i in range(1,6):
        day=f"2026-12-0{i}T20:00:00+00:00"
        row={"start":day,"home":"t_H","away":"t_A","signature":[day,"t_H","t_A",1,0]}
        games[f"m_R{i}"]={**row,"status":"verified"}
        metrics[f"m_R{i}"]={**row,"regulation":True,"metrics":{"home":{"open_xg":0.7},"away":{"open_xg":0}}}
    sides={"a":"t_A","h":"t_H"}
    context={"schema_version":1,"source":"ESPN","date":"2026-12-09","updated_at":"2026-12-09T10:00:00Z","competitions":{
        "e":{"games":[{"state":"pre","id":"1","home":{"id":"h"},"away":{"id":"a"},"start":"2026-12-09T20:00:00+00:00"}]}}}
    extra={"league_id":"l_E","season":"2026/2027"}
    history={"updated_at":"2026-12-09T11:00:00Z","competitions":{"e":{**extra,"teams":sides,"events":games}}}
    snapshot={"schema_version":1,"source":"PitchAPI","selection_as_of":ASOF,"updated_at":ASOF,
              "competitions":{"e":{**extra,"events":metrics}},
              "fixture_coverage":{"e":{"1":{"start":"2026-12-09T20:00:00+00:00","open_xg_last5":{"home":5,"away":5}}}},
              "coverage":{"both_three":1,"both_five":1,"fixtures":1}}
    return context,history,snapshot

class TestTacticalDaily(unittest.TestCase):
    def test_valid_capture_accepts_explicit_zero(self):
        c,h,d=fixture()
        self.assertEqual(verify(d,h,c,daily=True)["both_five"],1)
    def test_inputs_from_before_caracas_midnight_are_fresh_by_age(self):
        c,h,d=fixture()
        # Refreshed Dec 8 late in Caracas, used Dec 9 morning: only ~9.5 h old.
        c["date"]="2026-12-08"
        c["updated_at"]="2026-12-09T03:30:00Z"
        h["updated_at"]="2026-12-09T03:45:00Z"
        self.assertTrue(fresh_inputs(h,c,NOW))
    def test_stale_inputs_fail_visibly_instead_of_silent_skip(self):
        c,h,d=fixture()
        h["updated_at"]=(NOW-timedelta(hours=36,seconds=1)).isoformat()
        self.assertFalse(fresh_inputs(h,c,NOW))
        with self.assertRaisesRegex(SystemExit,"demasiado viejos"):
            require_fresh_inputs(h,c,NOW)
        with self.assertRaisesRegex(ValueError,"demasiado viejos"):
            verify(d,h,c,daily=True)
        h["updated_at"]=(NOW-timedelta(hours=36)).isoformat()
        self.assertTrue(fresh_inputs(h,c,NOW))
        h["updated_at"]=(NOW+timedelta(hours=1)).isoformat()
        self.assertFalse(fresh_inputs(h,c,NOW))
    def test_recapture_when_inputs_refresh_after_todays_capture(self):
        c,h,d=fixture() # Inputs 10:00/11:00Z, capture 13:00Z Caracas morning.
        self.assertTrue(capture_is_current(d,h,c,NOW))
        h["updated_at"]="2026-12-09T12:30:00Z" # Still before the capture.
        self.assertTrue(capture_is_current(d,h,c,NOW+timedelta(hours=1)))
        h["updated_at"]="2026-12-09T13:30:00Z" # Refreshed after it, same day.
        self.assertFalse(capture_is_current(d,h,c,NOW+timedelta(hours=1)))
        self.assertFalse(capture_is_current(None,h,c,NOW))
    def test_mislabeled_sample_and_mismatched_signature_are_rejected(self):
        c,h,d=fixture()
        d["coverage"]["both_five"]=0
        with self.assertRaisesRegex(ValueError,"Cobertura"):
            verify(d,h,c)
        d["coverage"]["both_five"]=1
        d["competitions"]["e"]["events"]["m_R1"]["signature"]=["wrong"]
        with self.assertRaisesRegex(ValueError,"partido o métricas"):
            verify(d,h,c)
    def test_partial_provider_error_does_not_remove_verified_fields(self):
        c,h,d=fixture()
        old=d["competitions"]["e"]["events"]["m_R1"]
        new={**old,"metrics":{"home":{"corners":3},"away":{"corners":4}}}
        found=keep_complete(old,new)
        self.assertEqual(found["metrics"]["away"],{"corners":4,"open_xg":0})
        self.assertTrue(valid_row(found,h["competitions"]["e"]["events"]["m_R1"],NOW))
        altered=copy.deepcopy(d)
        altered["updated_at"]="2026-12-09T13:10:00+00:00"
        del altered["competitions"]["e"]["events"]["m_R1"]
        with self.assertRaisesRegex(ValueError,"perdería"):
            verify(altered,h,c,previous=d)
    def test_changed_source_invalidates_cache_entry(self):
        c,h,d=fixture()
        h["competitions"]["e"]["events"]["m_R1"]["signature"]=["corregida"]
        self.assertNotIn("m_R1",preserved(d,h,NOW)["e"])
