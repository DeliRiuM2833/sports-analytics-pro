"""Build a private tactical snapshot from verified 90-minute PitchAPI finals."""
import collections
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import re
from threading import Lock
import time
from probe_futbol_pitchapi import APIError, http_api, ident, norm

SIDES = ("home", "away")
KEYS = {"expectedgoalsopenplay":"open_xg","xgopenplay":"open_xg",
        "expectedgoalssetplay":"set_xg","xgsetplay":"set_xg",
        "corners":"corners","yellowcards":"yellow_cards"}
def simple(s):
    return norm(s).replace(" ", "")

def number(x, max_, integer=False):
    if isinstance(x, str):
        if not re.fullmatch(r"\d+(?:\.\d+)?", x.strip()):
            return None
        x = float(x)
    if type(x) not in (int, float) or not math.isfinite(x) or not 0 <= x <= max_:
        return None
    return int(x) if integer and x % 1 == 0 else None if integer else x

def team_id(obj):
    return obj.get("id") if isinstance(obj, dict) else obj

def match_data(d, mid):
    return isinstance(d, dict) and d.get("match_id",d.get("id")) == mid

def stats(d, mid, row):
    result={s:{} for s in SIDES}
    if not match_data(d, mid) or any(team_id(d.get(s+"_team")) != row[s] for s in SIDES):
        return result
    periods=[p for p in d.get("periods",[]) if simple(p.get("period")) in {"all","fulltime","fullmatch","match"}]
    if len(periods)!=1:
        return result
    found=collections.defaultdict(list)
    for group in periods[0].get("groups",[]):
        for item in group.get("items",[]):
            key=KEYS.get(simple(item.get("key"))) or KEYS.get(simple(item.get("title")))
            if not key:continue
            is_count=key in {"corners","yellow_cards"}
            a,b=(number(item.get(s),90 if is_count else 30,is_count) for s in SIDES)
            if a is not None and b is not None:
                found[key].append((a,b))
    for key, vals in found.items():
        if len(set(vals))==1:
            for s,value in zip(SIDES,vals[0]):
                result[s][key]=value
    return result

def advanced(d, mid, row):
    if not match_data(d,mid) or len(d.get("teams",[]))!=2:
        return {}
    by={team_id(t.get("team")):t.get("defending",{}) for t in d["teams"]}
    if set(by)!={row["home"],row["away"]}:return {}
    vals={}
    for side in SIDES:
        a=by[row[side]]
        if not isinstance(a,dict):return {}
        v=number(a.get("ppda"),300)
        n=number(a.get("opponent_passes"),1500,True)
        k=number(a.get("defensive_actions"),400,True)
        if v is None or n is None or not k or abs(v-n/k)>0.11:return {}
        vals[side]=v
    return vals

def shots(d, mid, row):
    if not match_data(d,mid):return {}
    data={s:{"fast_break_xg":0.0,"wide_shots":0,"n":0} for s in SIDES}
    reverse={row[s]:s for s in SIDES}
    periods={"firsthalf":1,"1sthalf":1,"secondhalf":2,"2ndhalf":2}
    situations={"fastbreak","freekick","fromcorner","individualplay","penalty","regularplay","setpiece","throwinsetpiece"}
    seen, halved=set(),set()
    for p in d.get("periods",[]):
        group=p.get("shots",[])
        phase=simple(p.get("period"))
        if phase not in periods:
            if group or "extra" in phase or "penalt" in phase:return {}
            continue
        if periods[phase] in halved:return {}
        halved.add(periods[phase])
        for x in group:
            side=reverse.get(x.get("team_id")); sid=x.get("id")
            if not side or not ident(sid,"s") or sid in seen:return {}
            seen.add(sid)
            if x.get("is_own_goal") is True:continue
            a=number(x.get("expected_goals"),1); y=number(x.get("y"),68)
            situation=simple(x.get("situation"))
            if a is None or y is None or situation not in situations:return {}
            j=data[side]
            j["n"]+=1
            if situation=="fastbreak":j["fast_break_xg"]+=a
            if situation in {"regularplay","fastbreak","individualplay"} and (y<22.67 or y>45.33):
                j["wide_shots"]+=1
    if halved!={1,2} or any(data[s]["n"]!=row["metrics"][s]["shots"] for s in SIDES):return {}
    return {s:{"fast_break_xg":round(data[s]["fast_break_xg"],3),"wide_shots":data[s]["wide_shots"]} for s in SIDES}

def capture(get, task):
    code,mid,row=task
    result={s:{} for s in SIDES}
    errors=collections.Counter()
    for endpoint, parse in (("stats",stats),("advanced",advanced),("shots",shots)):
        try:
            d=get("/matches/"+mid+"/"+endpoint)
            vals=parse(d,mid,row)
        except APIError as e:
            errors[endpoint+" "+str(e)]+=1
            continue
        except (TypeError,ValueError,KeyError,AttributeError):
            errors[endpoint+" formato no reconocido"]+=1
            continue
        for side in SIDES:
            if side in vals:
                result[side].update({"ppda":vals[side]} if endpoint=="advanced" else vals[side])
    return code,mid,{k:row[k] for k in ("start","home","away")}|{"regulation":True,"metrics":result},errors

def main():
    k=os.environ.get("PITCHAPI_KEY")
    if not k:raise SystemExit("Falta el secreto de PitchAPI.")
    history=json.loads(Path("data/futbol/history.json").read_text())
    assert history["source"]=="PitchAPI" and history["schema_version"]==1
    groups,jobs={},[]
    for code,league in history["competitions"].items():
        groups[code]={"season":league["season"],"league_id":league["league_id"],"events":{}}
        selection=sorted(((mid,row) for mid,row in league["events"].items()
                          if ident(mid,"m") and row.get("status")=="verified"),
                         key=lambda t:t[1]["start"],reverse=True)[:24]
        jobs.extend((code,mid,row) for mid,row in selection)
    assert 0<len(jobs)<=216
    request=http_api(k,max_calls=720)
    lock=Lock()
    next_call=0.0
    def get(path):
        nonlocal next_call
        # Smooth bursts and respect the free-key per-minute limit.
        for attempt in range(2):
            with lock:
                delay=max(0,next_call-time.monotonic())
                if delay:time.sleep(delay)
                next_call=time.monotonic()+0.16
            try:
                return request(path)
            except APIError as exc:
                if str(exc)!="HTTP 429" or attempt:raise
                with lock:
                    next_call=max(next_call,time.monotonic()+12)
    count=collections.defaultdict(collections.Counter)
    errors=collections.Counter()
    with ThreadPoolExecutor(max_workers=6) as pool:
        for code,mid,row,issues in pool.map(lambda task:capture(get,task),jobs):
            groups[code]["events"][mid]=row
            errors.update(issues)
            count[code]["finales"]+=1
            for metric in row["metrics"]["home"].keys()&row["metrics"]["away"].keys():
                count[code][metric]+=1
    fields=("finales","open_xg","set_xg","corners","yellow_cards","ppda","fast_break_xg","wide_shots")
    lines=["| Liga | "+" | ".join(fields)+" |","| --- | "+" | ".join(["---:"]*len(fields))+" |"]
    for code,c in count.items():lines.append("| "+code+" | "+" | ".join(str(c[k]) for k in fields)+" |")
    lines += ["","Incidencias HTTP o de formato: "+(", ".join(f"{k}: {v}" for k,v in sorted(errors.items())) or "ninguna")]
    report="\n".join(lines)+"\n"
    print(report,end="")
    with open(os.environ["GITHUB_STEP_SUMMARY"],"a",encoding="utf-8") as h:h.write(report)
    if not any(c["open_xg"] for c in count.values()):raise SystemExit("No se verificó el xG de juego abierto.")
    dir=Path("build/futbol")
    dir.mkdir(parents=True,exist_ok=True)
    (dir/"tactics.json").write_text(json.dumps({"schema_version":1,"source":"PitchAPI",
        "updated_at":datetime.now(timezone.utc).isoformat(),"competitions":groups},
        ensure_ascii=False,separators=(",",":"))+"\n",encoding="utf-8")
if __name__=="__main__":main()
