"""Build the NBA on/off report separately from all other feeds."""
import argparse
import json
from pathlib import Path

from nba_onoff import build
from update_nba_context import ROOT, atomic_json, fetch, validate
from update_nba_rotation import signature


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--data",type=Path,default=ROOT/"data"/"nba")
    p.add_argument("--cache",type=Path,default=ROOT/".nba-onoff-cache-v1")
    a=p.parse_args()
    a.cache.mkdir(parents=True,exist_ok=True)

    def read(g):
        try:
            row=json.loads((a.cache/(g["id"]+".json")).read_text())
            return row["result"] if row["identity"]==signature(g) else None
        except (OSError,ValueError,KeyError):
            return None

    def write(g,result):
        atomic_json(a.cache/(g["id"]+".json"),{"identity":signature(g),"result":result})

    context=validate(json.loads((a.data/"context.json").read_text()))
    report=build(context,fetch,read_cache=read,write_cache=write,
                 on_error=lambda g,e: print(f"{g['id']} excluido: {type(e).__name__}: {e}",flush=True))
    coverage=report["coverage"]
    if report["games"] and not any(team["windows"] is not None for game in report["games"].values()
                                   for team in game["teams"].values()):
        raise ValueError("No se pudo verificar ningún calendario de equipo. Se conserva la publicación previa.")
    if coverage["expected"] and not coverage["verified"]:
        raise ValueError("No se pudo reproducir ningún partido. Se conserva la publicación previa.")
    atomic_json(a.data/"onoff.json",report)
    print(f"{report['date']}: {coverage['verified']}/{coverage['expected']} partidos reproducidos.",flush=True)


if __name__=="__main__":
    main()
