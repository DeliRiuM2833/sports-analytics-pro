"""Prevent incomplete or regressed football snapshots from reaching main."""
import argparse
from datetime import datetime
import json
import math
from pathlib import Path

from update_futbol_xg import CODES
from probe_futbol_pitchapi import ident


def require(ok, why):
    if not ok:
        raise ValueError(why)


def stamp(value):
    dt = datetime.fromisoformat(value)
    require(dt.tzinfo is not None, "falta zona horaria")
    return dt


def verify(new, old=None):
    require(new["schema_version"] == 1 and new["source"] == "PitchAPI", "esquema inesperado")
    comps = new["competitions"]
    updated = stamp(new["updated_at"])
    if old is not None:
        require(updated > stamp(old["updated_at"]), "captura sin actualizar")
    require(set(comps) == set(CODES), "faltan competiciones")
    for code, league in comps.items():
        require(not league.get("issue") and ident(league["league_id"],"l"), code+": fuente incompleta")
        rows = league["events"]
        names = league["teams"]
        require(len(set(names.values())) == len(names) and all(i.isdecimal() and ident(t,"t") for i,t in names.items()),
                code+": equipos no válidos")
        valid = set()
        club_ids = set()
        seen = set()
        for match_id, row in rows.items():
            require(ident(match_id,"m"), code+": identificador inválido")
            if row["status"] != "verified":
                continue
            valid.add(match_id)
            date = stamp(row["start"])
            h,a = row["home"],row["away"]
            require(ident(h,"t") and ident(a,"t") and h!=a and date < updated, code+": partido no válido")
            key = (date,h,a)
            require(key not in seen, code+": partido duplicado")
            seen.add(key)
            club_ids.update((h,a))
            for side in ("home","away"):
                m=row["metrics"][side]
                require(all(type(m[k]) is int and m[k]>=0 for k in ("goals","shots","sot"))
                   and m["shots"]>=m["sot"] and m["shots"]>0 and
                   type(m["xg"]) in (int,float) and math.isfinite(m["xg"]) and 0<=m["xg"]<=m["shots"], code+": métricas inválidas")
        require(bool(valid), code+": sin partidos verificados")
        if old is None:
            continue
        prior = old["competitions"][code]
        require(prior["league_id"]==league["league_id"], code+": cambió la competición")
        before=int(prior["season"][:4]); after=int(league["season"][:4])
        require(before<=after<=before+1, code+": temporada inesperada")
        if before!=after:
            continue
        # Do not replace sound history with missing, rekeyed, or partial data.
        for id_, v in prior["events"].items():
            if v["status"]!="verified": continue
            require(id_ in valid, code+": se perdería una ficha verificada")
            if rows[id_]["signature"]==v["signature"]:
                require(rows[id_]["metrics"]==v["metrics"], code+": cambió una métrica en caché")
        for id_, t in prior["teams"].items():
            if t in club_ids:
                require(names.get(id_)==t, code+": vínculo de equipo cambiado o ausente")
    return sum(v["status"]=="verified" for c in comps.values() for v in c["events"].values())


def read(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("snapshot")
    p.add_argument("--previous")
    a=p.parse_args()
    try:
        verified=verify(read(a.snapshot),read(a.previous) if a.previous else None)
    except (KeyError, ValueError, TypeError, OSError) as e:
        raise SystemExit("No se publica: "+str(e)) from None
    print(f"Verificados {verified} partidos en nueve competiciones.")
