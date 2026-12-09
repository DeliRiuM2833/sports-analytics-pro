import copy
from datetime import datetime, timezone
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from update_futbol_tactics import fresh_inputs, keep_complete, preserved, valid_row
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
    def test_previous_date_is_never_used_as_todays_input(self):
        c,h,d=fixture()
        h["updated_at"]="2026-12-09T03:30:00Z" # Still Dec 8 in Caracas.
        self.assertFalse(fresh_inputs(h,c,NOW))
        with self.assertRaisesRegex(ValueError,"no son de hoy"):
            verify(d,h,c,daily=True)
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
