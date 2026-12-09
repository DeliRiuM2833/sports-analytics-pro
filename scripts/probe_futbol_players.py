"""Probe football player coverage; write a report, never production snapshots."""
import collections
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import re
import time
from threading import Lock
from probe_futbol_pitchapi import APIError, http_api, ident, norm

NAMES={
    "minutes":{"minutesplayed","minutes"},
    "goals":{"goals","goal"},
    "assists":{"assists","goalassists"},
    "saves":{"saves","goalsaves"},
    "faced":{"shotsontargetfaced","shotsfaced","shotsonfaced","shotsontargetagainst"},
    "conceded":{"goalsconceded","goalsagainst"},
    "prevented":{"goalsprevented","goalspreventedxgot"},
}
PHOTO=re.compile(r"https://cdn\.pitchapi\.dev/images/players/[0-9a-f]{64}\.webp")
def key(s):return norm(s).replace(" ","")

def numeric(v, lo=0, hi=200):
    if isinstance(v,str) and re.fullmatch(r"-?\d+(?:\.\d+)?",v.strip()):
        v=float(v)
    return type(v) in (int,float) and math.isfinite(v) and lo<=v<=hi

def num(v):
    return float(v) if isinstance(v,str) else v

def entries(x):
    if isinstance(x,list):
        for a in x:yield from entries(a)
    elif isinstance(x,dict):
        entry=x.get("key",x.get("name"))
        if isinstance(entry,str):
            val=x.get("value",x.get("stat"))
            if isinstance(val,dict):val=val.get("value")
            yield key(entry),val
        for k,v in x.items():
            if isinstance(v,dict):
                raw=v.get("value",v.get("stat"))
                if isinstance(raw,dict):raw=raw.get("value")
                if raw is not None:yield key(k),raw
            if isinstance(v,(list,dict)):yield from entries(v)
            elif numeric(v,-200,200):yield key(k),v

def find(values,label,lo=0,hi=200):
    v={num(x) for k,x in values if k in NAMES[label] and numeric(x,lo,hi)}
    return next(iter(v)) if len(v)==1 else None

def index(rows, teams):
    if not isinstance(rows,list):return {}
    output={}
    for r in rows:
        if not isinstance(r,dict):return {}
        p=r.get("player",{})
        name, pid=p.get("name"),p.get("id")
        if not ident(pid,"p") or not isinstance(name,str) or not name.strip() or r.get("team_id") not in teams or pid in output:return {}
        output[pid]=r
    return output

def verified_shots(data, mid, row, roster):
    if not isinstance(data,dict) or data.get("match_id")!=mid:return None
    counts=collections.Counter(); seen=set(); halves=set()
    qualified=[]
    for part in data.get("periods",[]):
        phase={"firsthalf":1,"secondhalf":2,"1sthalf":1,"2ndhalf":2}.get(key(part.get("period")))
        if phase is None:
            if part.get("shots"):return None
            continue
        if phase in halves:return None
        halves.add(phase)
        for s in part.get("shots",[]):
            if not ident(s.get("id"),"s") or s["id"] in seen:return None
            seen.add(s["id"])
            if s.get("is_own_goal") is True:return None # Attribution is ambiguous in this probe.
            team=s.get("team_id")
            pid=(s.get("player") or {}).get("id")
            x=s.get("expected_goals")
            if pid not in roster or roster[pid]["team_id"]!=team or not numeric(x,0,1) or type(s.get("is_on_target")) is not bool:
                return None
            counts[team]+=1
            qualified.append(s)
    if halves!={1,2} or any(counts[row[side]]!=row["metrics"][side]["shots"] for side in ("home","away")):
        return None
    return qualified

def goalkeeper_evidence(shots, keepers, player_stats, row):
    result={}
    for own,opp in (("home","away"),("away","home")):
        group=[p for p in keepers if player_stats[p]["team"]==row[own]]
        # A full-match goalkeeper is needed when attributing events without a keeper ID.
        if len(group)!=1 or player_stats[group[0]]["minutes"]!=90:continue
        pid=group[0]
        actual=[s for s in shots if s["team_id"]==row[opp] and key(s.get("event_type")) in {"goal","attemptsaved"} and not s.get("is_blocked") and not s.get("is_saved_off_line")]
        ally=row["metrics"][opp]["goals"]
        if any((k:=s.get("keeper")) and k.get("id")!=pid for s in actual):continue
        goals=sum(key(s["event_type"])=="goal" for s in actual)
        saves=sum(key(s["event_type"])=="attemptsaved" for s in actual)
        direct=player_stats[pid]["saves"]
        if goals!=ally or (direct is not None and direct!=saves):continue
        if direct is None and len(actual)!=row["metrics"][opp]["sot"]:continue
        quality=[s.get("expected_goals_on_target") for s in actual]
        result[pid]=(len(actual),saves,bool(actual) and all(numeric(v,0,1) for v in quality))
    return result

def probe(get,task):
    code,mid,row=task
    issue=collections.Counter(); outs={}
    for route in ("players","advanced/players","shots"):
        try:outs[route]=get("/matches/"+mid+"/"+route)
        except APIError as e:issue[route+" "+str(e)]+=1
    teams={row["home"],row["away"]}
    counts=collections.Counter(matches=1)
    basic=index(outs.get("players"),teams)
    advanced=outs.get("advanced/players")
    details=index(advanced.get("players"),teams) if isinstance(advanced,dict) and advanced.get("match_id")==mid else {}
    counts["basic_match"]=int({r["team_id"] for r in basic.values()}==teams and all(sum(r["team_id"]==t for r in basic.values())>=11 for t in teams))
    if not counts["basic_match"]:return code,counts,issue,{},set(),set()
    shots=verified_shots(outs.get("shots"),mid,row,basic)
    counts["shots_match"]=int(shots is not None)
    basic_keys=set(); goalie_keys=set(); goalkeeper_ids=set(); stats={}
    for pid,r in basic.items():
        p=r["player"]; a=details.get(pid,{})
        if a.get("team_id")!=r["team_id"] or norm(a.get("player",{}).get("name"))!=norm(p.get("name")):a={}
        measures=list(entries(r.get("stats",{})))
        minute=find(measures,"minutes",0,102)
        other=a.get("minutes_played")
        if minute is None and type(other) is int and numeric(other,0,102):minute=other
        save=find(measures,"saves",0,50)
        direct=find(measures,"prevented",-25,25)
        faced=find(measures,"faced",0,50); conceded=find(measures,"conceded",0,25)
        if isinstance(a.get("goalkeeping"),dict):
            goalkeeper_ids.add(pid)
            goalie_keys.update(k for k,_ in measures)
        basic_keys.update(k for k,_ in measures)
        counts["players"]+=1
        counts["minutes"]+=int(minute is not None)
        counts["goals_explicit"]+=int(find(measures,"goals",0,20) is not None)
        counts["assists_explicit"]+=int(find(measures,"assists",0,20) is not None)
        counts["photos"]+=int(isinstance(p.get("image_url"),str) and bool(PHOTO.fullmatch(p["image_url"])))
        if minute and not isinstance(a.get("goalkeeping"),dict):
            counts["outfield_mins"]+=1
            if shots is not None:
                counts["shot_metrics"]+=1
            create=a.get("creation",{})
            passing=a.get("passing",{})
            counts["xag"]+=int(isinstance(create,dict) and numeric(create.get("xag"),0,20))
            counts["passes"]+=int(isinstance(passing,dict) and numeric(passing.get("key_passes"),0,100))
        stats[pid]={"team":r["team_id"],"minutes":minute,"saves":save,"faced":faced,"conceded":conceded,"prevented":direct}
    gks=goalkeeper_evidence(shots,goalkeeper_ids,stats,row) if shots is not None else {}
    for pid in goalkeeper_ids:
        s=stats[pid]; evidence=gks.get(pid)
        counts["keepers"]+=1
        counts["saves"]+=int(s["saves"] is not None or evidence is not None)
        # Direct fields or complete event accounting, not the club's shots-on-target total alone.
        complete=s["faced"] is not None and s["saves"] is not None and s["conceded"] is not None and s["faced"]==s["saves"]+s["conceded"]
        counts["faced"]+=int(complete or evidence is not None)
        counts["save_pct"]+=int((complete and s["faced"]>0) or (evidence is not None and evidence[0]>0))
        counts["prevented"]+=int(s["prevented"] is not None or (evidence is not None and evidence[2]))
    return code,counts,issue,{"player_shapes":len(basic),"advanced_joins":len(details)},basic_keys,goalie_keys

def main():
    secret=os.environ.get("PITCHAPI_KEY")
    if not secret:raise SystemExit("Falta el secreto existente de PitchAPI.")
    history=json.loads(Path("data/futbol/history.json").read_text())
    if history["source"]!="PitchAPI" or history["schema_version"]!=1:raise SystemExit("Histórico inválido.")
    now=datetime.now(timezone.utc)
    tasks=[]
    for code,league in history["competitions"].items():
        rows=[(mid,row) for mid,row in league["events"].items() if ident(mid,"m") and row.get("status")=="verified"
              and datetime.fromisoformat(row["start"])<now]
        tasks.extend((code,mid,row) for mid,row in sorted(rows,key=lambda t:t[1]["start"],reverse=True)[:3])
    if not 0<len(tasks)<=27:raise SystemExit("Sin muestra.")
    raw=http_api(secret,max_calls=81)
    lock=Lock(); next_call=0.
    def get(path):
        nonlocal next_call
        with lock:
            delay=next_call-time.monotonic()
            if delay>0:time.sleep(delay)
            next_call=time.monotonic()+0.16
        return raw(path)
    tally=collections.defaultdict(collections.Counter); issues=collections.Counter()
    basics=set(); keepers=set()
    with ThreadPoolExecutor(max_workers=5) as pool:
        for code,counts,error,shape,b,k in pool.map(lambda task:probe(get,task),tasks):
            tally[code].update(counts)
            tally[code].update(shape)
            issues.update(error);basics.update(b);keepers.update(k)
    fields=("matches","basic_match","shots_match","players","minutes","goals_explicit","assists_explicit","photos","outfield_mins","shot_metrics","passes","xag","keepers","saves","faced","save_pct","prevented","advanced_joins")
    lines=["| Liga | "+" | ".join(fields)+" |","| --- | "+" | ".join(["---:"]*len(fields))+" |"]
    for code,count in tally.items():lines+=["| "+code+" | "+" | ".join(str(count[f]) for f in fields)+" |"]
    total=sum(tally.values(),collections.Counter())
    lines+=["| Total | "+" | ".join(str(total[f]) for f in fields)+" |","",
            "Campos básicos: "+", ".join(sorted(k for k in basics if re.fullmatch(r"[a-z0-9]{1,52}",k))),
            "Campos de portería: "+", ".join(sorted(k for k in keepers if re.fullmatch(r"[a-z0-9]{1,52}",k))),
            "Incidencias: "+(", ".join(f"{k}: {v}" for k,v in sorted(issues.items())) or "ninguna")]
    report="\n".join(lines)+"\n"
    print(report,end="")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"],"a",encoding="utf-8") as h:h.write(report)
    if not total["basic_match"]:raise SystemExit("No se verificó ninguna ficha completa de los dos equipos.")
if __name__=="__main__":main()
