"""Reject tactical captures with stale inputs, bad identities or lost verified values."""
import argparse
import collections
import json
from pathlib import Path

from update_futbol_tactics import SIDES, fresh_inputs, preserved, select_jobs, stamp, valid_row

def require(ok, why):
    if not ok:raise ValueError(why)

def verify(data,history,context,previous=None,daily=False):
    require(data.get("schema_version")==1 and data.get("source")=="PitchAPI","Formato de captura incorrecto")
    captured=stamp(data.get("selection_as_of"))
    updated=stamp(data.get("updated_at"))
    require(captured and updated and captured<=updated,"Fecha de captura inválida")
    if daily:require(fresh_inputs(history,context,captured),"Archivos de origen demasiado viejos para esta captura")
    if previous:
        require(updated>stamp(previous.get("updated_at")),"Captura sin avance temporal")
    leagues=data.get("competitions",{})
    require(set(leagues)==set(history["competitions"]),"Competiciones incompletas")
    for code, l in leagues.items():
        reference=history["competitions"][code]
        require(all(l[k]==reference[k] for k in ("season","league_id")),code+": temporada o competición incorrecta")
        for mid,row in l["events"].items():
            require(valid_row(row,reference["events"].get(mid,{}),captured),code+": partido o métricas inválidas")
    for code, rows in preserved(previous,history,captured).items():
        for mid, row in rows.items():
            new=leagues[code]["events"].get(mid)
            require(new and all(new["metrics"][s].get(k)==v for s in SIDES for k,v in row["metrics"][s].items()),
                    code+": perdería una medición ya verificada")
    _, fixtures=select_jobs(history,context,captured)
    correct={}
    total=collections.Counter({"fixtures":0,"both_three":0,"both_five":0})
    for code,gid,t,sides in fixtures:
        events=leagues[code]["events"]
        counts={side:sum(mid in events and "open_xg" in events[mid]["metrics"]["home"]
                         and "open_xg" in events[mid]["metrics"]["away"] for mid in ids)
                for side,ids in sides.items()}
        correct.setdefault(code,{})[gid]={"start":t.isoformat(),"open_xg_last5":counts}
        total["fixtures"]+=1
        total["both_three"]+=int(min(counts.values())>=3)
        total["both_five"]+=int(min(counts.values())==5)
    require(total["both_three"]>0 and dict(total)==data.get("coverage") and correct==data.get("fixture_coverage"),
            "Cobertura de los próximos cruces no coincide con la muestra")
    return dict(total)

def read(p):return json.loads(p.read_text())
if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("capture",type=Path)
    p.add_argument("--previous",type=Path)
    p.add_argument("--daily",action="store_true")
    args=p.parse_args()
    value=verify(read(args.capture),read(Path("data/futbol/history.json")),read(Path("data/futbol/context.json")),
                 read(args.previous) if args.previous and args.previous.is_file() else None,args.daily)
    print("Captura táctica verificada:",value)
