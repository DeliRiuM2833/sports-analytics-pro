import copy
import csv
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from player_metrics import (MP_FIELDS, frequencies, historical_units, money_row, official_row,
                            period, player_report, selected_history)
from player_sources import fetch_money, fetch_nhl_report

F = json.loads((ROOT / "tests/fixtures/player-appearances.json").read_text(encoding="utf-8"))
PID = F["money"][0]["playerId"]


def appearance(gid="2026020113", date="2026-10-15", seconds=600, shots=2, team="NYR"):
    return {"player_id":PID,"game_id":gid,"date":date,"team":team,"opponent":"BOS","home_away":"H",
            "name":"Jugador de muestra","seconds":seconds,"goals":0,"assists":0,"points":0,"shots":shots}


def matched_money(row, situation="all", xg=.5):
    raw = dict(F["money"][0])
    raw.update(playerId=row["player_id"],gameId=row["game_id"],gameDate=row["date"].replace("-",""),
               playerTeam=row["team"],situation=situation,icetime=str(row["seconds"]),I_F_goals=str(row["goals"]),
               I_F_points=str(row["points"]),I_F_primaryAssists=str(row["assists"]),I_F_secondaryAssists="0",
               I_F_shotsOnGoal=str(row["shots"]),I_F_shotAttempts=str(row["shots"]+2),I_F_xGoals=str(xg))
    return money_row(raw)


class PlayerMetrics(unittest.TestCase):
    def test_actual_nhl_sample_uses_per_game_time(self):
        row = official_row(F["nhl"][0])
        self.assertEqual(row["seconds"], F["nhl"][0]["timeOnIcePerGame"])
        self.assertNotIn("timeOnIce", F["nhl"][0])

    def test_weighted_per60_not_average_of_game_rates(self):
        rows=[appearance(),appearance("2026020200","2026-10-20",seconds=1200)]
        indexed={(r["player_id"],r["game_id"],"all"):matched_money(r) for r in rows}
        data=period(rows,indexed,"general")
        self.assertEqual(data["metrics"]["sog_per60"],8)
        self.assertEqual(data["metrics"]["shots_per_appearance"],2)
        self.assertEqual(data["sample_minutes"],30)

    def test_missing_money_preserves_official_stats_and_not_partial_advanced_sum(self):
        rows=[appearance(),appearance("2026020200","2026-10-20")]
        indexed={(PID,rows[0]["game_id"],"all"):matched_money(rows[0])}
        data=period(rows,indexed,"general")
        self.assertEqual(data["totals"]["shots"],4)
        self.assertIsNone(data["totals"]["ixg"])
        self.assertEqual(data["available_games_by_field"]["ixg"],1)
        self.assertFalse(data["coverage_verified"])

    def test_source_difference_not_reconciled_by_inventing_counts(self):
        row=appearance();money=matched_money(row);money["shots"]=1
        data=period([row],{(PID,row["game_id"],"all"):money},"general")
        self.assertEqual(data["totals"]["shots"],2)
        self.assertIsNone(data["totals"]["ixg"])
        self.assertEqual(data["issues"][0]["reason"],"source_difference_shots")

    def test_suspect_official_counts_preserve_identity_and_raw_values(self):
        raw=dict(F["nhl"][0],goals=1,shots=0,points=F["nhl"][0]["assists"]+1)
        with self.assertRaisesRegex(ValueError,"Contadores NHL"):
            official_row(raw)
        row=official_row(raw,strict=False)
        self.assertEqual(row["game_id"],str(raw["gameId"]))
        self.assertIsNone(row["goals"]);self.assertIsNone(row["shots"])
        self.assertEqual(row["raw_reported_values"]["goals"],1)
        self.assertEqual(row["raw_reported_values"]["shots"],0)
        self.assertTrue(row["quality_issues"])

    def test_bad_record_not_removed_from_last_five(self):
        rows=[appearance(f"2026020{i:03d}",f"2026-10-{i:02d}") for i in range(1,6)]
        raw=dict(F["nhl"][0],playerId=int(PID),gameId=2026020006,gameDate="2026-10-06",
                 goals=1,shots=0,assists=0,points=1)
        rows.append(official_row(raw,strict=False))
        report=player_report({"id":PID,"name":"Prueba"},rows,{}, {},"2026-11-13","2026020310")
        selected=report["periods"]["last5"]
        self.assertEqual(selected["sample_appearances"],5)
        self.assertEqual(selected["situations"]["general"]["expected_game_ids"][-1],"2026020006")
        self.assertIsNone(selected["situations"]["general"]["totals"]["shots"])
        frequency=selected["frequencies"]["shots"][0]
        self.assertEqual(frequency["sample"],5);self.assertEqual(frequency["available_sample"],4)
        self.assertIsNone(frequency["historical_frequency"])
        self.assertIsNone(frequency["over_count"])
        self.assertTrue(report["official_quality_issues"])

    def test_missing_official_time_is_not_substituted_with_zero(self):
        raw=dict(F["nhl"][0],timeOnIcePerGame=None)
        row=official_row(raw,strict=False)
        data=period([row],{},"general")
        self.assertIsNone(row["seconds"])
        self.assertIsNone(data["sample_minutes"])
        self.assertTrue(data["issues"])

    def test_real_zero_special_minutes_not_missing(self):
        raw=next(r for r in F["money"] if r["situation"]=="5on4")
        row=appearance(gid=raw["gameId"],seconds=461,shots=0)
        data=period([row],{(PID,row["game_id"],"5on4"):money_row(raw)},"5v4")
        self.assertEqual(data["totals"]["shots"],0)
        self.assertEqual(data["sample_minutes"],0)
        self.assertEqual(data["status"],"zero_minutes")
        self.assertIsNone(data["metrics"]["sog_per60"])
        self.assertEqual(data["sample_appearances"],1)
        self.assertEqual(data["games_with_situation_time"],0)

    def test_missing_situation_not_zero(self):
        data=period([appearance()],{},"5v4")
        self.assertIsNone(data["totals"]["shots"])
        self.assertIsNone(data["sample_minutes"])
        self.assertEqual(data["status"],"partial")

    def test_positive_production_without_minutes_rejected(self):
        raw=dict(next(r for r in F["money"] if r["situation"]=="5on4"),I_F_shotsOnGoal="1")
        with self.assertRaises(ValueError):money_row(raw)

    def test_player_history_includes_previous_team_and_excludes_cutoff_and_target(self):
        rows=[appearance(),appearance("2026020200","2026-10-20",team="BUF"),
              appearance("2026020310","2026-11-12"),appearance("2026020311","2026-11-13"),appearance("2026020400","2026-11-14")]
        selected=selected_history(rows,PID,"2026-11-13","2026020310")
        self.assertEqual([r["team"] for r in selected],["NYR","BUF"])

    def test_duplicate_official_appearance_fails(self):
        with self.assertRaises(ValueError):selected_history([appearance(),appearance()],PID,"2026-11-13","2026020310")

    def test_no_sample_not_numerical_zero(self):
        data=period([],{},"general")
        self.assertEqual(data["status"],"no_sample")
        self.assertIsNone(data["totals"]["shots"])

    def test_on_off_percent_uses_sums_not_average_percentages(self):
        rows=[appearance(),appearance("2026020200","2026-10-20")]
        a,b=matched_money(rows[0]),matched_money(rows[1])
        a.update(on_xgf=.5,on_xga=1.5);b.update(on_xgf=3.5,on_xga=1.5)
        data=period(rows,{(PID,rows[0]["game_id"],"all"):a,(PID,rows[1]["game_id"],"all"):b},"general")
        self.assertAlmostEqual(data["metrics"]["on_xgf_pct"],4/7*100)

    def test_props_descriptive_frequency_only(self):
        rows=[appearance(shots=0),appearance("2026020200",shots=3)]
        entries=frequencies(rows)["shots"]
        value=next(r for r in entries if r["line"]==2.5)
        self.assertEqual(value["over_count"],1);self.assertEqual(value["sample"],2)
        self.assertEqual(value["historical_frequency"],.5);self.assertIsNone(value["modeled_probability"])

    def test_unit_ids_remain_strings_and_use_team_game_windows(self):
        raw=F["line"];games=[{"game_id":raw["gameId"],"date":"2026-10-02"}]
        data=historical_units([raw],"NYR",games,"2026-11-13","2026020310")
        unit=data["last5"]["units"][0]
        self.assertEqual(unit["line_id"],raw["lineId"]);self.assertIsInstance(unit["line_id"],str)
        self.assertGreater(int(unit["line_id"]),2**53)
        self.assertEqual(data["last5"]["team_sample_games"],1)
        self.assertAlmostEqual(unit["sample_minutes"],float(raw["icetime"])/60)

    def test_pagination_reads_all_pages_and_tracks_other_teams(self):
        rows=F["nhl"]
        def fetch(url):
            start=int(parse_qs(urlsplit(url).query)["start"][0])
            return {"data":rows[start:start+3],"total":len(rows)},{"url":url,"checked_at":"2026-11-13T20:00:00Z"}
        selected,team_games,meta=fetch_nhl_report("summary","20262027",2,{str(rows[0]["playerId"])},fetch)
        self.assertEqual(meta["pages"],2);self.assertEqual(meta["total_records"],len(rows))
        self.assertEqual(len(selected),1);self.assertTrue(team_games["NYR"])

    def test_pagination_does_not_ignore_changed_total(self):
        calls=[]
        def fetch(url):
            calls.append(url)
            return {"data":F["nhl"][:3],"total":6 if len(calls)==1 else 7},{"url":url,"checked_at":"2026-11-13T20:00:00Z"}
        with self.assertRaisesRegex(ValueError,"cambió"):
            fetch_nhl_report("summary","20262027",2,set(),fetch)

    def test_unrelated_bad_counters_do_not_block_selected_player(self):
        bad=dict(F["nhl"][0],goals=1,shots=0,points=F["nhl"][0]["assists"]+1)
        good=F["nhl"][1]
        def fetch(url):
            return {"data":[bad,good],"total":2},{"url":url,"checked_at":"2026-11-13T20:00:00Z"}
        selected,_,meta=fetch_nhl_report("summary","20262027",2,{str(good["playerId"])},fetch)
        self.assertEqual(len(selected),1)
        self.assertEqual(meta["quality_issues"],[])

    def test_selected_bad_record_kept_and_audited(self):
        bad=dict(F["nhl"][0],goals=1,shots=0,points=F["nhl"][0]["assists"]+1)
        def fetch(url):
            return {"data":[bad],"total":1},{"url":url,"checked_at":"2026-11-13T20:00:00Z"}
        selected,_,meta=fetch_nhl_report("summary","20262027",2,{str(bad["playerId"])},fetch)
        self.assertEqual(len(selected),1)
        self.assertIsNone(next(iter(selected.values()))["shots"])
        self.assertEqual(meta["quality_issues"][0]["raw_reported_values"]["shots"],0)

    def test_all_situation_last5_is_last_five_appearances(self):
        rows=[appearance(f"2026020{i:03d}",f"2026-10-{i:02d}") for i in range(1,8)]
        player={"id":PID,"name":"Jugador"}
        result=player_report(player,rows,{}, {},"2026-11-13","2026020310")
        ids=result["periods"]["last5"]["situations"]["5v5"]["expected_game_ids"]
        self.assertEqual(ids,[r["game_id"] for r in rows[-5:]])

    def test_zip_loader_keeps_player_appearance_with_previous_team(self):
        raw=dict(F["money"][0],playerTeam="BUF")
        text=io.StringIO();writer=csv.DictWriter(text,fieldnames=sorted(raw));writer.writeheader();writer.writerow(raw)
        binary=io.BytesIO()
        with zipfile.ZipFile(binary,"w",zipfile.ZIP_DEFLATED) as archive:archive.writestr("2026.csv",text.getvalue())
        class Response(io.BytesIO):
            headers={}
            def geturl(self):return "https://peter-tanner.com/test.zip"
        with patch("player_sources.open_moneypuck",return_value=Response(binary.getvalue())):
            selected,errors,meta=fetch_money("skaters","20262027",2,{PID},{"NYR"})
        self.assertEqual(selected[(PID,raw["gameId"],"all")]["team"],"BUF")
        self.assertFalse(errors);self.assertTrue(meta["read_to_end"])

    def test_zip_loader_preserves_large_line_id(self):
        raw=F["line"]
        text=io.StringIO();writer=csv.DictWriter(text,fieldnames=sorted(raw));writer.writeheader();writer.writerow(raw)
        binary=io.BytesIO()
        with zipfile.ZipFile(binary,"w",zipfile.ZIP_DEFLATED) as archive:archive.writestr("2026.csv",text.getvalue())
        class Response(io.BytesIO):
            headers={}
            def geturl(self):return "https://peter-tanner.com/test.zip"
        with patch("player_sources.open_moneypuck",return_value=Response(binary.getvalue())):
            selected,errors,_=fetch_money("lines","20262027",2,set(),{"NYR"})
        self.assertEqual(next(iter(selected.values()))["lineId"],raw["lineId"])
        self.assertFalse(errors)


if __name__=="__main__":
    unittest.main()
