"""Build a bounded read-only player preview from verified PitchAPI matches."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timedelta,timezone
import json
import os
from pathlib import Path
import time
from threading import Lock
from probe_futbol_pitchapi import APIError, http_api, ident, norm
from probe_futbol_players import PHOTO, entries, find, goalkeeper_evidence, index, key, num, numeric, verified_shots

SIDES=("home","away")
def stamp(s):
    try:
        d=datetime.fromisoformat(s)
        return d if d.tzinfo is not None else None
    except (ValueError,TypeError):return None

def select(history,context,now):
    tasks={}; fixtures={}
    for code, group in history["competitions"].items():
        by_team={}
        for mid,row in sorted(group["events"].items(),key=lambda x:x[1]["start"],reverse=True):
            if not ident(mid,"m") or not (t:=stamp(row.get("start"))) or t>=now:continue
            for side in SIDES:
                by_team.setdefault(row[side],[]).append((mid,row))
        schedule=context.get("competitions",{}).get(code,{}).get("games",[])
        picks=[]
        for g in sorted(schedule,key=lambda x:x.get("start") or ""):
            if g.get("dateTBD") or g.get("state")!="pre" or not (d:=stamp(g.get("start"))) or not now<d<=now+timedelta(days=7):continue
            teams=[group["teams"].get(g[s]["id"]) for s in SIDES]
            if not all(ident(t,"t") for t in teams) or len(set(teams))!=2:continue
            slots={}
            for side,club in zip(SIDES,teams):
                last=by_team.get(club,[])[:10]
                slots[side]=[mid for mid,_ in last[:5]]
                for mid,row in last:
                    if row.get("status")=="verified":tasks[(code,mid)]=(code,mid,row)
            if min(map(len,slots.values()))>=3:
                picks.append((g["id"],slots))
            if len(picks)>=2:break
        fixtures[code]=dict(picks)
    return list(tasks.values())[:360],fixtures

def measure(raw,lo,hi):
    return num(raw) if numeric(raw,lo,hi) else None

def row_players(get,task):
    code,mid,row=task
    payload={};errors=Counter()
    for name in ("players","advanced/players","shots"):
        try:payload[name]=get("/matches/"+mid+"/"+name)
        except APIError as exc:errors[name+" "+str(exc)]+=1
    base=index(payload.get("players"),{row["home"],row["away"]})
    adv=payload.get("advanced/players")
    advanced=index(adv.get("players"),{row["home"],row["away"]}) if isinstance(adv,dict) and adv.get("match_id")==mid else {}
    if not base or any(sum(x["team_id"]==row[s] for x in base.values())<11 for s in SIDES):
        return code,mid,None,errors
    shots=verified_shots(payload.get("shots"),mid,row,base)
    by_player={}
    if shots is not None:
        for shot in shots:
            pid=shot["player"]["id"]
            record=by_player.setdefault(pid,{"shots":0,"on_target":0,"xg":0.})
            record["shots"]+=1
            record["on_target"]+=int(key(shot.get("event_type")) in {"goal","attemptsaved"} and not shot.get("is_blocked") and not shot.get("is_saved_off_line"))
            record["xg"]+=num(shot["expected_goals"])
    eligible={};keep=set();basis={}
    for pid,info in base.items():
        identity=info["player"]
        a=advanced.get(pid,{})
        if a.get("team_id")!=info["team_id"] or norm(a.get("player",{}).get("name"))!=norm(identity["name"]):a={}
        items=list(entries(info.get("stats",{})))
        minutes=find(items,"minutes",0,102)
        if minutes is None:minutes=measure(a.get("minutes_played"),0,102)
        if minutes is None or minutes<=0:continue
        # A verified keeper object identifies the role; an explicit saves field also identifies a substitute keeper.
        save=find(items,"saves",0,50)
        is_keeper=isinstance(a.get("goalkeeping"),dict) or save is not None
        if is_keeper:keep.add(pid)
        image=identity.get("image_url")
        xag=(a.get("creation") or {}).get("xag")
        passes=(a.get("passing") or {}).get("key_passes")
        metrics={"goals":find(items,"goals",0,20),"assists":find(items,"assists",0,20),
                 "xag":measure(xag,0,20),"passes":measure(passes,0,100)}
        if shots is not None:
            metrics.update(by_player.get(pid,{"shots":0,"on_target":0,"xg":0.}))
        basis[pid]={"team":info["team_id"],"minutes":minutes,"saves":save,
                    "faced":find(items,"faced",0,50),"conceded":find(items,"conceded",0,25),
                    "prevented":find(items,"prevented",-25,25)}
        eligible[pid]={"name":identity["name"],"team":info["team_id"],"minutes":minutes,"keeper":is_keeper,
                      "position":identity.get("position_id") if type(identity.get("position_id")) is int else None,
                      "photo":image if isinstance(image,str) and PHOTO.fullmatch(image) else None,
                      "metrics":{k:round(v,3) for k,v in metrics.items() if v is not None}}
    proof=goalkeeper_evidence(shots,keep,basis,row) if shots is not None else {}
    for pid in keep:
        k=basis[pid]; out=eligible[pid]["metrics"]
        shot=proof.get(pid)
        if k["saves"] is not None:out["saves"]=k["saves"]
        direct=k["faced"] is not None and k["saves"] is not None and k["conceded"] is not None and k["faced"]==k["saves"]+k["conceded"]
        if direct:out["faced"]=k["faced"];out["paired_saves"]=k["saves"]
        elif shot:
            out["faced"],out["paired_saves"]=shot[:2]
            out.setdefault("saves",shot[1])
        # Prefer the provider's explicit measure; do not extrapolate it.
        if k["prevented"] is not None:out["prevented"]=k["prevented"]
    return code,mid,({"start":row["start"],"home":row["home"],"away":row["away"],"players":eligible} if eligible else None),errors

def main():
    k=os.environ.get("PITCHAPI_KEY")
    if not k:raise SystemExit("Falta el secreto de PitchAPI.")
    history=json.loads(Path("data/futbol/history.json").read_text())
    context=json.loads(Path("data/futbol/context.json").read_text())
    assert history["source"]=="PitchAPI" and history["schema_version"]==1 and context["source"]=="ESPN"
    now=datetime.now(timezone.utc)
    tasks,fixtures=select(history,context,now)
    if not tasks:raise SystemExit("No hay muestra de próximos cruces.")
    raw=http_api(k,max_calls=len(tasks)*3);lock=Lock();last=0.
    def get(path):
        nonlocal last
        with lock:
            delay=last-time.monotonic()
            if delay>0:time.sleep(delay)
            last=time.monotonic()+0.20
        return raw(path)
    competitions={c:{"season":g["season"],"league_id":g["league_id"],"events":{}} for c,g in history["competitions"].items()}
    errors=Counter()
    with ThreadPoolExecutor(max_workers=6) as pool:
        for code,mid,row,issue in pool.map(lambda t:row_players(get,t),tasks):
            errors.update(issue)
            if row:competitions[code]["events"][mid]=row
    usable=0;test_fixtures={}
    for code,items in fixtures.items():
        for gid,sides in items.items():
            counts={s:sum(mid in competitions[code]["events"] for mid in ids) for s,ids in sides.items()}
            if min(counts.values())>=3:usable+=1
            test_fixtures.setdefault(code,{})[gid]=counts
    report=f"Partidos históricos: {sum(len(g['events']) for g in competitions.values())} de {len(tasks)}.\n"
    report+=f"Cruces de prueba con tres o más fichas por equipo: {usable}.\n"
    report+="Incidencias: "+(", ".join(f"{k}: {v}" for k,v in sorted(errors.items())) or "ninguna")+"\n"
    print(report,end="")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"],"a",encoding="utf-8") as h:h.write(report)
    if not usable:raise SystemExit("Sin un cruce con muestra contrastable.")
    p=Path("build/futbol/player-form.json");p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps({"schema_version":1,"source":"PitchAPI","updated_at":datetime.now(timezone.utc).isoformat(),
        "competitions":competitions,"test_fixtures":test_fixtures},ensure_ascii=False,allow_nan=False,separators=(",",":"))+"\n")
if __name__=="__main__":main()
