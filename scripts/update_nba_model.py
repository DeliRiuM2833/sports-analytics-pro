"""Capture a fresh pregame record, and evaluate old records against final ESPN scores."""
import argparse
import json
from datetime import datetime,timedelta,timezone
from pathlib import Path
import re
import subprocess

from nba_context import CARACAS,instant,normalize_event,pending_opponent
from nba_model import VERSION,LEAD,capture,compare,aggregate,identity
from update_nba_context import BASE,ROOT,atomic_json,fetch

def now():
    return datetime.now(timezone.utc)

def read(f,default=None):
    return json.loads(f.read_text()) if f.is_file() else default

def git(*args):
    return subprocess.check_output(["git",*args],cwd=ROOT,stderr=subprocess.DEVNULL).decode()

def proof(file):
    """Only a single immutable main-branch journal addition is accepted."""
    try:
        path=file.resolve().relative_to(ROOT).as_posix()
        history=git("log","--no-merges","--format=%H%x09%cI","--",path).splitlines()
        if len(history)!=1:return None
        sha,stamp=history[0].split("\t")
        if (git("show",f"{sha}:{path}")!=file.read_text()
                or git("show",f"HEAD:{path}")!=file.read_text()):return None
        return instant(stamp)
    except (subprocess.SubprocessError,ValueError,OSError):return None

def official(day,request=fetch):
    rows=request(BASE+"/scoreboard?dates="+day.replace("-","")+"&limit=1000").get("events")
    if not isinstance(rows,list):raise ValueError("Calendario de resultados no disponible")
    out={}
    for raw in rows:
        if pending_opponent(raw):continue
        try:g=normalize_event(raw)
        except (ValueError,TypeError,KeyError):continue
        if g["id"] in out:raise ValueError("Resultado duplicado")
        out[g["id"]]=g
    return out

def safe_name(f):
    return re.fullmatch(r"\d{6,15}\.json",f.name) is not None

def verify_push():
    changed=git("diff-tree","--no-commit-id","--name-only","-r","HEAD").splitlines()
    if not changed or any(not re.fullmatch(r"data/nba/(model_status\.json|model_(registry|results)/\d{6,15}\.json)",x) for x in changed):
        raise ValueError("El envío contiene archivos fuera del modelo NBA")
    status=read(ROOT/"data/nba/model_status.json")
    if not status or status.get("preview") is not False:
        raise ValueError("Una vista previa no se publica")
    for path in changed:
        if "/model_registry/" in path:
            g=read(ROOT/path)
            if instant(g["game"]["start"])-now()<timedelta(minutes=3):
                raise ValueError("El partido está demasiado cerca del inicio, no se publica")

def run(data, clock=now, request=fetch, evidence=proof, preview=False):
    c=read(data/"context.json",{})
    p=read(data/"performance.json",{})
    stamp=clock()
    day=stamp.astimezone(CARACAS).date().isoformat()
    if c.get("sport")!="NBA" or c.get("date")!=day:
        print("Calendario actual aún no disponible; no se crean pronósticos.")
        return None
    reg=data/"model_registry";res=data/"model_results"
    status={}
    for g in c["games"]:
        gid=g["id"]
        if not re.fullmatch(r"\d{6,15}",gid):continue
        file=reg/f"{gid}.json"
        row=read(file)
        if row is not None and row["game"]!=identity(g):
            status[gid]={"state":"fixture_changed"}
            continue
        if row is not None:
            pub=evidence(file)
            if (row.get("version")!=VERSION or not pub
                    or not instant(row["captured_at"])<=pub<=instant(row["game"]["start"])-timedelta(minutes=2)):
                status[gid]={"state":"publication_unverified"}
                continue
        if row is None:
            try:row=capture(g,c,p,clock())
            except (KeyError,ValueError,TypeError,AttributeError):row=None
            if row is not None and not preview:atomic_json(file,row)
        status[gid]={"state":"captured","record":row} if row else {"state":"awaiting_inputs"}
    results=[]
    for f in sorted(res.glob("*.json")):
        if safe_name(f):results.append(read(f))
    known={x["game"]["id"] for x in results}
    cache={};errors=0
    for f in sorted(reg.glob("*.json")):
        if not safe_name(f) or f.stem in known:continue
        row=read(f);g=row["game"]
        if stamp<instant(g["start"])+timedelta(hours=2):continue
        pub=evidence(f)
        if not pub:continue
        date=g["date"]
        if date not in cache:
            try:cache[date]=official(date,request)
            except (OSError,ValueError,TypeError):
                cache[date]={};errors+=1
        final=cache[date].get(g["id"])
        result=compare(row,final,pub) if final else None
        if result:
            if not preview:atomic_json(res/f.name,result)
            results.append(result)
    snapshot={"schema_version":1,"model":VERSION,"experimental":True,"preview":preview,"date":day,
              "updated_at":clock().isoformat(),"games":status,"evaluation":aggregate(results),"result_source_errors":errors}
    atomic_json(data/"model_status.json",snapshot)
    print(f"{day}: {sum(x['state']=='captured' for x in status.values())}/{len(status)} pronósticos; {len(results)} evaluados.")
    return snapshot

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--data",type=Path,default=ROOT/"data"/"nba")
    p.add_argument("--verify-push",action="store_true")
    p.add_argument("--preview",action="store_true")
    args=p.parse_args()
    if args.verify_push:verify_push()
    else:run(args.data,preview=args.preview)

if __name__=="__main__":main()
