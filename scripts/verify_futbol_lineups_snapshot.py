"""Validate football XI snapshots and reject temporal and identity regressions."""
import argparse
from pathlib import Path
from collections import Counter
from datetime import timedelta
from refresh_futbol_lineups import SIDES,aligned,when,ident,approved,read

def audit(data,context,prior=None):
    if data.get("schema_version")!=1 or data.get("source")!="PitchAPI" or not (updated:=when(data.get("updated_at"))):
        raise ValueError("Formato de alineaciones inválido")
    if set(data["competitions"])!=set(context["competitions"]):raise ValueError("Competiciones no coinciden")
    photos=data.get("portraits",{})
    if not isinstance(photos,dict) or not all(ident(pid,"p") and approved(url) for pid,url in photos.items()):
        raise ValueError("Foto no verificada")
    count=Counter()
    for code, group in data["competitions"].items():
        schedules={str(g["id"]):g for g in context["competitions"][code]["games"]}
        if prior:
            for gid,row in prior["competitions"].get(code,{}).get("games",{}).items():
                g=schedules.get(gid)
                if row.get("phase")=="pre" and when(row["kickoff"])>=updated-timedelta(days=30) and (g is None or aligned(row,g)):
                    current=group["games"].get(gid)
                    if any(row[s]["status"]=="confirmed" and (not current or row[s]!=current[s]) for s in SIDES):
                        raise ValueError("Se perdería un once confirmado antes del partido")
        for gid,row in group["games"].items():
            t=when(row.get("observed_at")); start=when(row.get("kickoff"))
            phase=row.get("phase")
            if not gid.isdecimal() or not t or not start or t>updated or phase not in {"pre","post"} or (phase=="pre")!=(t<start):
                raise ValueError("Captura cronológica inválida")
            if not ident(row.get("pitch_id"),"m") or row.get("home_id")==row.get("away_id"):
                raise ValueError("Asociación de partido inválida")
            if (g:=schedules.get(gid)) and not aligned(row,g) and (not prior or prior["competitions"][code]["games"].get(gid)!=row):
                raise ValueError("No coinciden fecha y equipos para una ficha nueva")
            used=set()
            for s in SIDES:
                a=row[s]; status=a["status"]; ids=[p["id"] for p in a["starters"]]
                if status not in {"missing","projected","confirmed"} or a.get("absences") is not None:
                    raise ValueError("Estado o bajas no verificados")
                if (status!="missing" and (len(ids)!=11 or len(set(ids))!=11) or status=="missing" and ids
                    or any(not ident(pid,"p") for pid in ids) or used&set(ids)):
                    raise ValueError("Once incompleto o con IDs duplicados")
                if phase=="post" and status=="projected":
                    raise ValueError("Un final no puede publicarse como proyectado")
                used.update(ids)
                count[phase+"_"+status]+=1
    if not count["pre_confirmed"] and not count["pre_projected"]:raise ValueError("No hay onces válidos")
    return dict(count)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("snapshot",type=Path)
    p.add_argument("--previous",type=Path)
    a=p.parse_args()
    print("Captura de alineaciones verificada:",audit(read(a.snapshot),read("data/futbol/context.json"),
        read(a.previous) if a.previous and a.previous.is_file() else None))
