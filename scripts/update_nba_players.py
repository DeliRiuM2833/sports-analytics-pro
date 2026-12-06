"""Build an independent NBA player snapshot from the published context."""
import argparse
import json
import os
import tempfile
from datetime import datetime
from pathlib import Path

from nba_context import CARACAS
from nba_players import build
from update_nba_context import ROOT, atomic_json, fetch, validate


def signature(g):
    return [g["startTimeUTC"],*[g[k][v] for k in ("awayTeam","homeTeam") for v in ("id","score")]]


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--data",type=Path,default=ROOT/"data"/"nba")
    p.add_argument("--cache",type=Path,default=ROOT/".nba-players-cache-v2")
    p.add_argument("--require-today",action="store_true")
    a=p.parse_args()
    a.cache.mkdir(parents=True,exist_ok=True)
    def read(g):
        try:
            row=json.loads((a.cache/(g["id"]+".json")).read_text())
            return row["box"] if row["game"]==signature(g) else None
        except (OSError,ValueError,KeyError):
            return None
    def write(g,b):
        atomic_json(a.cache/(g["id"]+".json"),{"game":signature(g),"box":b})
    context=validate(json.loads((a.data/"context.json").read_text()))
    if a.require_today and context["date"] != datetime.now(CARACAS).date().isoformat():
        print("El calendario aún no cambió de jornada; se conserva el informe anterior.")
        return
    report=build(context,fetch,read,write)
    c=report["coverage"]
    if report["games"] and not any(row["verified"] > 0
            for g in report["games"].values() for row in g["teams"].values()):
        raise ValueError("Ningún calendario de equipo tiene cobertura verificada.")
    if c["expected"] and not c["verified"]:
        raise ValueError("No se pudo verificar ningún box score individual. Se conserva el informe anterior.")
    path=a.data/"players.json"
    temp=None
    try:
        with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=path.parent,delete=False) as f:
            temp=Path(f.name)
            json.dump(report,f,ensure_ascii=False,separators=(",",":"),allow_nan=False)
            f.write("\n")
        os.replace(temp,path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
    print(f"{report['date']}: {len(report['games'])} fichas, {c['verified']}/{c['expected']} box scores.")
if __name__=="__main__":
    main()

