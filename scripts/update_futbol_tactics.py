"""Build a private tactical snapshot from verified 90-minute PitchAPI finals."""
import argparse
import collections
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
import math
import os
from pathlib import Path
import re
from threading import Lock
import time
from zoneinfo import ZoneInfo
from probe_futbol_pitchapi import APIError, http_api, ident, norm

SIDES = ("home", "away")
CARACAS = ZoneInfo("America/Caracas")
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
    return code,mid,{k:row[k] for k in ("start","home","away","signature")}|{"regulation":True,"metrics":result},errors

def stamp(raw):
    try:
        t=datetime.fromisoformat(raw)
        return t if t.tzinfo is not None else None
    except (ValueError,TypeError):
        return None

def select_jobs(history, context, now, *, days=7, cap=660):
    """Collect exact historical windows for each upcoming team, most recent five first."""
    if context.get("schema_version")!=1 or context.get("source")!="ESPN":
        raise ValueError("No hay calendario de fútbol verificable.")
    ranked={}
    probes=[]
    horizon=now+timedelta(days=days)
    for code,league in history["competitions"].items():
        team_ids=league["teams"]
        finals=collections.defaultdict(list)
        for mid,row in league["events"].items():
            t=stamp(row.get("start"))
            if not ident(mid,"m") or not t:continue
            for side in SIDES:
                finals[row[side]].append((t,mid,row))
        for rows in finals.values():
            rows.sort(key=lambda x:(x[0],x[1]),reverse=True)
        upcoming=context.get("competitions",{}).get(code,{}).get("games",[])
        for g in upcoming:
            t=stamp(g.get("start"))
            if not t or not now<t<=horizon or g.get("complete") or g.get("dateTBD") or g.get("state")!="pre":
                continue
            ids=[team_ids.get(g.get(s,{}).get("id")) for s in SIDES]
            if any(not ident(q,"t") for q in ids) or ids[0]==ids[1]:
                continue
            parts={}
            for side,club in zip(SIDES,ids):
                last=[(mt,mid,row) for mt,mid,row in finals[club] if mt<now and mt<t][:10]
                parts[side]=[mid for _,mid,row in last[:5] if row.get("status")=="verified"]
                for i,(_,mid,row) in enumerate(last):
                    if row.get("status")!="verified":continue
                    key=(code,mid)
                    priority=(i>=5,t,i,code,mid)
                    if key not in ranked or priority<ranked[key][0]:
                        ranked[key]=(priority,row)
            probes.append((code,str(g["id"]),t,parts))
    selected=sorted(ranked,key=lambda k:ranked[k][0])[:cap]
    return [(code,mid,ranked[(code,mid)][1]) for code,mid in selected],probes


BOUNDS={"open_xg":30,"set_xg":30,"corners":90,"yellow_cards":50,
        "ppda":300,"fast_break_xg":30,"wide_shots":100}
COUNTS={"corners","yellow_cards","wide_shots"}

def valid_row(row, ref, now):
    if not isinstance(row,dict) or ref.get("status")!="verified" or row.get("regulation") is not True:
        return False
    signature=ref.get("signature")
    if not isinstance(signature,list) or not signature or row.get("signature")!=signature:
        return False
    if any(row.get(k)!=ref.get(k) for k in ("start","home","away")):
        return False
    if not (t:=stamp(row.get("start"))) or t>=now or not all(ident(row.get(s),"t") for s in SIDES) or row["home"]==row["away"]:
        return False
    m=row.get("metrics")
    if not isinstance(m,dict) or set(m)!=set(SIDES) or not all(isinstance(m[s],dict) for s in SIDES):
        return False
    return m["home"].keys()==m["away"].keys() and all(
        key in BOUNDS and type(value) in ((int,) if key in COUNTS else (int,float))
        and number(value,BOUNDS[key],key in COUNTS) is not None
        for side in SIDES for key,value in m[side].items())

def preserved(previous, history, now):
    if not previous:return {}
    if previous.get("schema_version")!=1 or previous.get("source")!="PitchAPI":
        raise ValueError("La captura anterior no tiene el formato esperado.")
    result={}
    for code,l in history["competitions"].items():
        old=previous.get("competitions",{}).get(code,{})
        if any(old.get(k)!=l[k] for k in ("season","league_id")):continue
        result[code]={mid:row for mid,row in old.get("events",{}).items()
                      if ident(mid,"m") and mid in l["events"] and valid_row(row,l["events"][mid],now)}
    return result

def keep_complete(old, new):
    if not old:return new
    return {**new,"metrics":{s:{**new["metrics"][s],**old["metrics"][s]} for s in SIDES}}

def fresh_inputs(history,context,now):
    day=now.astimezone(CARACAS).date()
    return (context.get("date")==day.isoformat() and
            all((t:=stamp(d.get("updated_at"))) and t<=now and t.astimezone(CARACAS).date()==day
                for d in (context,history)))

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--daily",action="store_true")
    p.add_argument("--previous",type=Path)
    p.add_argument("--output",type=Path,default=Path("build/futbol/tactics.json"))
    args=p.parse_args()
    history=json.loads(Path("data/futbol/history.json").read_text())
    assert history["source"]=="PitchAPI" and history["schema_version"]==1
    now=datetime.now(timezone.utc)
    context=json.loads(Path("data/futbol/context.json").read_text())
    groups={code:{"season":l["season"],"league_id":l["league_id"],"events":{}}
            for code,l in history["competitions"].items()}
    if args.daily and not fresh_inputs(history,context,now):
        print("Calendario o rendimiento todavía no se actualizó hoy; se conserva la última captura táctica.")
        return
    previous=json.loads(args.previous.read_text()) if args.previous and args.previous.is_file() else None
    if args.daily and previous and (last:=stamp(previous.get("updated_at"))) and last<=now and last.astimezone(CARACAS).date()==now.astimezone(CARACAS).date():
        print("Ya hay una captura táctica de hoy; no se repite la publicación.")
        return
    old=preserved(previous,history,now)
    for code, rows in old.items():groups[code]["events"].update(rows)
    jobs,probes=select_jobs(history,context,now)
    if not jobs:
        print("No hay cruces próximos con muestra verificable; no se reemplaza la captura.")
        return
    jobs=[(code,mid,row) for code,mid,row in jobs
          if set(old.get(code,{}).get(mid,{}).get("metrics",{}).get("home",{}))!=set(BOUNDS)]
    k=os.environ.get("PITCHAPI_KEY")
    if jobs and not k:raise SystemExit("Falta el secreto de PitchAPI.")
    request=http_api(k,max_calls=len(jobs)*3+96)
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
            prior=groups[code]["events"].get(mid)
            groups[code]["events"][mid]=row=keep_complete(prior,row)
            errors.update(issues)
            count[code]["finales"]+=1
            for metric in row["metrics"]["home"].keys()&row["metrics"]["away"].keys():
                count[code][metric]+=1
    fields=("finales","open_xg","set_xg","corners","yellow_cards","ppda","fast_break_xg","wide_shots")
    lines=["| Liga | "+" | ".join(fields)+" |","| --- | "+" | ".join(["---:"]*len(fields))+" |"]
    for code,c in count.items():lines.append("| "+code+" | "+" | ".join(str(c[k]) for k in fields)+" |")
    fixtures={}
    coverage=collections.Counter()
    for code,gid,t,sides in probes:
        counts={}
        for side,ids in sides.items():
            items=groups[code]["events"]
            counts[side]=sum(mid in items and "open_xg" in items[mid]["metrics"]["home"]
                             and "open_xg" in items[mid]["metrics"]["away"] for mid in ids)
        fixtures.setdefault(code,{})[gid]={"start":t.isoformat(),"open_xg_last5":counts}
        coverage["fixtures"]+=1
        coverage["both_five"]+=int(min(counts.values())==5)
        coverage["both_three"]+=int(min(counts.values())>=3)
    lines += ["",f"Próximos cruces con equipos vinculados: {coverage['fixtures']}.",
              f"Cinco partidos de xG para ambos equipos: {coverage['both_five']}.",
              f"Al menos tres partidos de xG para ambos equipos: {coverage['both_three']}."]
    lines += ["","Incidencias HTTP o de formato: "+(", ".join(f"{k}: {v}" for k,v in sorted(errors.items())) or "ninguna")]
    report="\n".join(lines)+"\n"
    print(report,end="")
    with open(os.environ["GITHUB_STEP_SUMMARY"],"a",encoding="utf-8") as h:h.write(report)
    if not coverage["both_three"]:
        raise SystemExit("No se verificó un cruce con tres partidos por equipo; no se publica.")
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps({"schema_version":1,"source":"PitchAPI",
        "updated_at":datetime.now(timezone.utc).isoformat(),"selection_as_of":now.isoformat(),"competitions":groups,"coverage":dict(coverage),"fixture_coverage":fixtures},
        ensure_ascii=False,allow_nan=False,separators=(",",":"))+"\n",encoding="utf-8")
if __name__=="__main__":main()
