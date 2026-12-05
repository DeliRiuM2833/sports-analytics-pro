"""Build an independent NBA performance snapshot from the published context."""
import argparse
import json
from pathlib import Path

from nba_performance import build
from update_nba_context import ROOT, atomic_json, fetch, validate


def signature(g):
    return [g["startTimeUTC"],*[g[k][v] for k in ("awayTeam","homeTeam") for v in ("id","score")]]


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--data",type=Path,default=ROOT/"data"/"nba")
    p.add_argument("--cache",type=Path,default=ROOT/".nba-box-cache-v1")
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
    report=build(context,fetch,read,write)
    c=report["coverage"]
    if report["games"] and not any(row["windows"] is not None
            for g in report["games"].values() for row in g["teams"].values()):
        raise ValueError("Ningún calendario de equipo tiene cobertura verificada.")
    if c["expected"] and not c["verified"]:
        raise ValueError("No se pudo verificar ningún box score. Se conserva el informe anterior.")
    atomic_json(a.data/"performance.json",report)
    print(f"{report['date']}: {len(report['games'])} fichas, {c['verified']}/{c['expected']} box scores.")
if __name__=="__main__":
    main()
