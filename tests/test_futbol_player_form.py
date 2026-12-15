import copy
from datetime import datetime, timedelta, timezone
import sys
import unittest
sys.path.insert(0,"scripts")
from update_futbol_player_form import capture_is_current, hydrate, require_fresh_sources, select, valid_row, fixture_counts, sources_fresh

NOW=datetime(2026,12,9,16,tzinfo=timezone.utc)

def example():
    events={}
    for i in range(12):
        events[f"m_{i}"]={"home":"t_a","away":"t_b","start":(NOW-timedelta(days=1+i)).isoformat(),"status":"verified"}
    h={"source":"PitchAPI","updated_at":NOW.isoformat(),"competitions":{"eng":{"season":"26","league_id":"l_a","events":events,"teams":{"a":"t_a","b":"t_b"}}}}
    games=[{"id":str(i),"start":(NOW+timedelta(hours=i)).isoformat(),"state":"pre","home":{"id":"a"},"away":{"id":"b"}} for i in (1,2,3,4)]
    games.append({**games[-1],"id":"unmapped","away":{"id":"c"}})
    c={"date":"2026-12-09","updated_at":NOW.isoformat(),"competitions":{"eng":{"games":games}}}
    return h,c

def record(h):
    base=h["competitions"]["eng"]["events"]["m_0"]
    players={}
    for side in ("home","away"):
        for i in range(11):
            players[f"p_{side}{i}"]={"name":f"P {i}","team":base[side],"minutes":90,"keeper":i==0,"metrics":{"xg":0}}
    return {**base,"players":players}

class PlayerCache(unittest.TestCase):
    def test_all_matches_no_double_download(self):
        h,c=example()
        tasks,fixtures,eligible,missing=select(h,c,NOW)
        self.assertEqual(len(fixtures["eng"]),4)
        self.assertEqual(eligible["eng"],5)
        self.assertEqual(missing["eng"],1)
        self.assertEqual([t[1] for t in tasks],[f"m_{i}" for i in range(10)])
    def test_accept_cache_and_report_missing(self):
        h,c=example()
        row=record(h)
        p={"source":"PitchAPI","schema_version":1,"competitions":{"eng":{"season":"26","league_id":"l_a","events":{"m_0":row}}}}
        groups=hydrate(p,h,set(),NOW)
        self.assertIn("m_0",groups["eng"]["events"])
        counts=fixture_counts(select(h,c,NOW)[1],groups)
        self.assertEqual(counts["eng"]["1"],{"home":1,"away":1})
        altered=copy.deepcopy(p)
        altered["competitions"]["eng"]["events"]["m_0"]["home"]="t_wrong"
        self.assertFalse(hydrate(altered,h,set(),NOW)["eng"]["events"])
    def test_validate_range_and_disallow_old_sources(self):
        h,c=example(); source=h["competitions"]["eng"]["events"]["m_0"]; row=record(h)
        self.assertTrue(valid_row("m_0",row,source,NOW))
        row["players"]["p_home0"]["metrics"]["xg"]="0"
        self.assertFalse(valid_row("m_0",row,source,NOW))
        self.assertTrue(sources_fresh(h,c,NOW))
        h["updated_at"]=(NOW-timedelta(days=1)).isoformat()
        self.assertTrue(sources_fresh(h,c,NOW)) # Freshness is age, not the date.
        h["updated_at"]=(NOW-timedelta(hours=36,seconds=1)).isoformat()
        self.assertFalse(sources_fresh(h,c,NOW))
    def test_freshness_by_age_and_recapture_after_input_refresh(self):
        h,c=example()
        # Refreshed Dec 8 late in Caracas, used Dec 9: only ~12.5 h old.
        c["date"]="2026-12-08"
        c["updated_at"]="2026-12-09T03:30:00+00:00"
        h["updated_at"]="2026-12-09T03:45:00+00:00"
        self.assertTrue(sources_fresh(h,c,NOW))
        h["updated_at"]=(NOW-timedelta(hours=36,seconds=1)).isoformat()
        with self.assertRaisesRegex(SystemExit,"demasiado viejos"):
            require_fresh_sources(h,c,NOW)
        h,c=example()
        previous={"updated_at":NOW.isoformat()}
        self.assertTrue(capture_is_current(previous,h,c,NOW))
        h["updated_at"]=(NOW+timedelta(minutes=30)).isoformat()
        self.assertFalse(capture_is_current(previous,h,c,NOW+timedelta(hours=1)))
