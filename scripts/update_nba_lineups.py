"""Publish the NBA lineup view without changing the official injury bulletin."""
from argparse import ArgumentParser
from datetime import datetime, timezone
import json
from pathlib import Path

from nba_context import CARACAS, instant
from nba_lineups import PROVIDERS, SIDES, build, resolve, stale_rows
from update_nba_context import ROOT, atomic_json, validate

def check(result, context):
    assert result["date"]==context["date"] and result["schema_version"]==1
    games={g["id"]:g for g in context["games"]}
    for gid,r in result["games"].items():
        g=games[gid];cut=instant(g["startTimeUTC"]);t=instant(r["checked_at"])
        assert r["pregame"] is True and r["cutoff"]==g["startTimeUTC"] and t<cut
        for s in SIDES:
            team=r[s]
            assert team["team_id"]==g[s+"Team"]["id"] and set(team["sources"])==set(PROVIDERS)
            assert all(instant(v["checked_at"])<=t for v in team["sources"].values())
            if team["state"]=="confirmed":
                proof=resolve(team["sources"])
                assert proof["state"]=="confirmed" and proof["agreement"]==team["agreement"] and proof["players"]==team["players"]

def main():
    p=ArgumentParser();p.add_argument("--output",type=Path,default=ROOT/"data/nba/lineups.json")
    p.add_argument("--diagnostic",action="store_true")
    a=p.parse_args();now=datetime.now(CARACAS)
    c=validate(json.loads((ROOT/"data/nba/context.json").read_text()))
    if c["date"]!=now.date().isoformat():
        print("El calendario NBA aún no corresponde a la jornada de Caracas; no se publica.")
        return
    prev=json.loads(a.output.read_text()) if a.output.exists() else {}
    d=build(c,prev);check(d,c)
    for gid,row in d["games"].items():
        print(gid, " | ".join(f"{s} {row[s]['state']} "+str({k:y["state"] for k,y in row[s]["sources"].items()}) for s in SIDES))
    print(f"{d['date']}: {len(d['games'])} partidos con lectura prepartido de {len(c['games'])} en el calendario")
    stale=stale_rows(d,datetime.now(timezone.utc))
    if stale:
        print(f"::warning::Quintetos sin revalidar hace más de 45 minutos en {len(stale)} partido(s): {', '.join(stale)}. La página los oculta hasta la próxima consulta exitosa.")
    if not a.diagnostic and (d["date"]!=prev.get("date") or d["games"]!=prev.get("games")):atomic_json(a.output,d)
if __name__=="__main__":main()
