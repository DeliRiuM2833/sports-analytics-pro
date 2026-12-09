"""Update only pre-match football lineups without replacing a confirmed XI."""
import argparse
import json
import os
from pathlib import Path
from datetime import datetime,timedelta,timezone
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy

from update_futbol_lineups import CODES, match_ids, normalize, read, when
from probe_futbol_pitchapi import APIError, http_api, ident
from enrich_futbol_portraits import approved, enrich

SIDES=("home","away")
RANK={"missing":0,"projected":1,"confirmed":2}

def aligned(row,g):
    return (row and row.get("kickoff")==g.get("start") and
            all(row.get(s+"_id")==g.get(s,{}).get("id") for s in SIDES))

def before_start(row,g):
    k=when(g.get("start"));p=when(row.get("observed_at"))
    return bool(row.get("phase")=="pre" and p and k and p<k and aligned(row,g))

def anchor_games(context,old,now):
    """No provider lookups needed on idle runs or for a game with both XIs confirmed."""
    targets={}
    for code in CODES:
        rows=old["competitions"].get(code,{}).get("games",{})
        for g in context["competitions"].get(code,{}).get("games",[]):
            start=when(g.get("start"))
            if not start or not now<start<=now+timedelta(minutes=90) or g.get("dateTBD") or g.get("state")!="pre":
                continue
            prev=rows.get(g["id"])
            if prev and before_start(prev,g) and all(prev[s].get("status")=="confirmed" for s in SIDES):
                continue
            targets.setdefault(code,[]).append(g)
    return targets

def merge_row(old, fresh, g):
    if not before_start(fresh,g):
        return old
    if not old or not before_start(old,g):
        return fresh if any(RANK.get(fresh[s]["status"],0)>0 for s in SIDES) else None
    if fresh["pitch_id"]!=old["pitch_id"]:
        return old
    merged={**fresh}
    for s in SIDES:
        a,b=old[s],fresh[s]
        # A failed request, missing XI or falling back to projected never overwrites a stronger observation.
        if a["status"]=="confirmed" or RANK[a["status"]]>RANK[b["status"]] or a==b:
            merged[s]=a
    return old if all(merged[s]==old[s] for s in SIDES) else merged

def refresh(get, context, history, old, now, observed=lambda: datetime.now(timezone.utc)):
    targets=anchor_games(context,old,now)
    if not targets:return None,0,0
    jobs=[]
    for code, games in targets.items():
        league=history.get("competitions",{}).get(code,{})
        lid=league.get("league_id")
        if not ident(lid,"l"):continue
        try:
            out=get("/leagues/"+lid+"/matches",status="upcoming")
            if out.get("league",{}).get("id")!=lid or not isinstance(out.get("matches"),list):continue
            jobs.extend((code,g,pid,ids) for g,pid,ids in match_ids(league,games,out["matches"],"pre"))
        except (APIError,KeyError,ValueError,TypeError,AttributeError):continue
    result=deepcopy(old)
    changed=0
    def lookup(task):
        code,g,pid,ids=task
        try:by=normalize(get("/matches/"+pid+"/lineups"),pid,ids)
        except (APIError,KeyError,ValueError,TypeError,AttributeError):by=None
        t=observed()
        if by is None or t>=when(g["start"]):return code,g,None
        if any(s["starters"] for s in by.values()) and {p["id"] for p in by["home"]["starters"]}&{p["id"] for p in by["away"]["starters"]}:
            return code,g,None
        return code,g,{"pitch_id":pid,"kickoff":g["start"],"home_id":g["home"]["id"],"away_id":g["away"]["id"],
                       "phase":"pre","observed_at":t.isoformat(),**by}
    # All normal slates are below the bound; never further fan out on extraordinary calendars.
    with ThreadPoolExecutor(max_workers=3) as pool:
        for code,g,row in pool.map(lookup,jobs[:55]):
            if row is None:continue
            stored=result["competitions"].setdefault(code,{"games":{}})["games"]
            prev=stored.get(g["id"]);merged=merge_row(prev,row,g)
            if merged is not None and merged!=prev:
                stored[g["id"]]=merged;changed+=1
    if not changed:return None,len(jobs),0
    result["updated_at"]=observed().isoformat()
    return result,len(jobs),changed

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--previous",type=Path,default=Path("data/futbol/lineups.json"))
    args=p.parse_args()
    context=read("data/futbol/context.json");history=read("data/futbol/history.json")
    if context.get("source")!="ESPN" or context.get("schema_version")!=1 or history.get("source")!="PitchAPI" or history.get("schema_version")!=1:
        raise SystemExit("Datos de origen inválidos.")
    now=datetime.now(timezone.utc)
    old=read(args.previous) if args.previous.is_file() else {"schema_version":1,"source":"PitchAPI","competitions":{c:{"games":{}} for c in CODES},"portraits":{}}
    if old.get("schema_version")!=1 or old.get("source")!="PitchAPI":raise SystemExit("Captura anterior inválida.")
    if not anchor_games(context,old,now):
        print("Sin cruces pendientes dentro de los próximos 90 minutos.")
        return
    key=os.environ.get("PITCHAPI_KEY","").strip()
    if not key:raise SystemExit("Falta el secreto PitchAPI.")
    get=http_api(key,max_calls=110)
    next_,count,updated=refresh(get,context,history,old,now)
    print(f"Cruces contrastados: {count}; onces de partidos mejorados: {updated}.")
    if next_ is None:return
    floor=now-timedelta(days=30)
    for group in next_["competitions"].values():
        group["games"]={gid:row for gid,row in group["games"].items() if when(row["kickoff"])>=floor}
    photos=next_.get("portraits",{})
    next_["portraits"]={pid:url for pid,url in photos.items() if ident(pid,"p") and approved(url)}
    # Keep identities already checked. Add only up to 36 photo requests for the updated XIs.
    enrich(get,next_,36)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(next_,ensure_ascii=False,allow_nan=False,separators=(",",":"))+"\n",encoding="utf-8")

if __name__=="__main__":main()
