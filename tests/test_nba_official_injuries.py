import sys
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from nba_official_injuries import CDN, ET, INDEX, enrich, listing, parse

AT=datetime(2026,12,5,17,45,tzinfo=ET)
URL=CDN+"Injury-Report_2026-12-05_05_45PM.pdf"
AFTER=CDN+"Injury-Report_2026-12-05_08_00PM.pdf"
REPORT="""Injury Report: 12/05/26 05:45 PM
Game Date    Game Time    Matchup   Team                 Player Name     Current Status   Reason
12/05/2026   07:30 (ET)   BOS@DET   Boston Celtics                        NOT YET SUBMITTED
                                    Detroit Pistons     Sample, One     Out         Illness
Page 1 of 2

Injury Report: 12/05/26 05:45 PM
                                                        Sample, Two     Available
             10:00 (ET)   MEM@POR   Memphis Grizzlies                    NONE
                                    Portland Trail Blazers   Sample, Three      Questionable     Injury
Page 2 of 2
"""
def fixture():
    return {"sources":{"official_injuries":{}},"warnings":[],"games":[
        {"id":"1","startTimeUTC":"2026-12-06T00:30:00+00:00","homeTeam":{"abbrev":"DET"},
         "awayTeam":{"abbrev":"BOS"},"status":"scheduled"}],
        "contexts":{"1":{"home":{"availability":[]},"away":{"availability":[]}}}}

class Official(unittest.TestCase):
    def test_rows_across_pages_and_no_report(self):
        d=parse(REPORT,AT)
        rows=d[("2026-12-05","BOS","DET")]
        self.assertEqual(rows["BOS"]["state"],"not_submitted")
        self.assertEqual([p["status"] for p in rows["DET"]["players"]],["Out","Available"])
        self.assertEqual(d[("2026-12-05","MEM","POR")]["MEM"]["state"],"clear")

    def test_rejects_mismatched_publication_time(self):
        with self.assertRaises(ValueError):
            parse(REPORT,AT.replace(hour=19))

    def test_exact_day_matchup_and_no_posttip(self):
        d=fixture();calls=[]
        def fetch(url,n):
            calls.append(url)
            if url==INDEX:return f'<a href="{AFTER}">after</a><a href="{URL}">before</a>'.encode()
            return REPORT.encode()
        enrich(d,AT.replace(hour=21),fetch,lambda b:b.decode())
        self.assertNotIn(AFTER,calls)
        self.assertEqual(d["contexts"]["1"]["away"]["official_availability"]["state"],"not_submitted")
        self.assertEqual(d["sources"]["official_injuries"]["covered_teams"],1)
        self.assertEqual(d["sources"]["official_injuries"]["status"],"partial")
        self.assertEqual(d["contexts"]["1"]["home"]["official_availability"]["published_at"],AT.isoformat())

    def test_source_failure_keeps_espn(self):
        d=fixture()
        def offline(url,n):raise OSError("timeout")
        enrich(d,AT,offline)
        self.assertEqual(d["sources"]["official_injuries"]["status"],"error")
        self.assertEqual(d["contexts"]["1"]["away"],{"availability":[]})
        self.assertTrue(d["warnings"])

    def test_ignores_nonofficial_links_and_sorts_am_pm(self):
        raw=f'{URL} {AFTER} https://elsewhere.example/{URL.split("/")[-1]}'
        self.assertEqual([url for _,url in listing(raw.encode())],[AFTER,URL])

if __name__=="__main__":
    unittest.main()
