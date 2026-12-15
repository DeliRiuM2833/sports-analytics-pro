"""Capture verified PitchAPI XIs for the soccer dashboard without publishing."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor

from probe_futbol_pitchapi import APIError, http_api, ident, kickoff, norm
from update_futbol_xg import CODES


def when(s):
    return kickoff({"time_utc":s})


def player(p):
    if not isinstance(p,dict): return None
    pid=p.get("player_id")
    full=p.get("name")
    if not ident(pid,"p") or not isinstance(full,str) or not full.strip() or len(full)>125: return None
    full=full.strip()
    shirt=p.get("shirt_number")
    slot=p.get("position_id")
    return {"id":pid,"name":full,"short":full.split()[-1],
            "shirt":shirt if type(shirt) is int and 0<shirt<100 else None,
            "slot":slot if type(slot) is int and 0<=slot<=999 else None}


def side(raw):
    empty={"status":"missing","formation":None,"starters":[],"bench":[],"absences":None}
    if not isinstance(raw,dict):return empty
    confirmed=raw.get("confirmed")
    first=raw.get("starters")
    if type(confirmed) is not bool or not isinstance(first,list) or len(first)!=11:return empty
    ps=[player(p) for p in first]
    if any(p is None for p in ps) or len({p["id"] for p in ps})!=11:return empty
    used={p["id"] for p in ps}
    formation=raw.get("formation")
    if not isinstance(formation,str) or not re.fullmatch(r"[1-6](?:-[1-6]){1,4}",formation) or sum(map(int,formation.split("-")))!=10:
        formation=None
    bench=[]
    if isinstance(raw.get("subs"),list):
        for v in raw["subs"][:35]:
            p=player(v)
            if p and p["id"] not in used:
                used.add(p["id"]);bench.append(p)
    # No documented PitchAPI injury/suspension field. Missing XI members
    # are not injuries or suspensions; never make that inference.
    return {"status":"confirmed" if confirmed else "projected",
            "formation":formation,"starters":ps,"bench":bench,"absences":None}


def normalize(raw,provider_id,ids):
    if not isinstance(raw,dict) or raw.get("match_id")!=provider_id:return None
    if any(not isinstance(raw.get(s+"_team"),dict) or raw[s+"_team"].get("id")!=id_
           for s,id_ in zip(("home","away"),ids)):return None
    return {s:side(raw.get(s)) for s in ("home","away")}


def visible_games(group,now,kind):
    def ok(g):
        t=when(g.get("start"))
        if g.get("dateTBD") or not t:return False
        if kind=="pre":return g.get("state")=="pre" and now<t<=now+timedelta(hours=54)
        return g.get("complete") is True and now-timedelta(days=24)<=t<now and all(
            type(g.get(s,{}).get("score")) is int for s in ("home","away"))
    return sorted((g for g in group.get("games",[]) if ok(g)),key=lambda g:g["start"],reverse=kind=="post")


def match_ids(history,games,provider_rows,kind):
    bypair=defaultdict(dict)
    for m in provider_rows:
        if kind=="pre":
            if not isinstance(m,dict) or not ident(m.get("id"),"m") or norm(m.get("status")) not in {"not started","scheduled","upcoming"}: continue
            a,b=(m.get(s+"_team") for s in ("home","away"))
            if not isinstance(a,dict) or not isinstance(b,dict):continue
            h,a=a.get("id"),b.get("id")
            t=kickoff(m)
        else:
            id_,m=m
            if m.get("status")!="verified": continue
            h,a=m.get("home"),m.get("away")
            t=when(m.get("start"))
        if not t or not ident(h,"t") or not ident(a,"t") or h==a:continue
        id_=m["id"] if kind=="pre" else id_
        bypair[(h,a)].setdefault(id_,[]).append((t,m.get("score")))
    pairs=[];used=Counter()
    for g in games:
        ids=tuple(history.get("teams",{}).get(g[s]["id"]) for s in ("home","away"))
        t=when(g["start"])
        if not all(ids) or not t: continue
        near=[]
        for k,options in bypair.get(ids,{}).items():
            for timestamp,scores in options:
                if abs(timestamp-t)<=timedelta(minutes=30):
                    near.append((k,scores))
        if len(near)!=1:continue
        rid,scores=near[0]
        if kind=="post" and scores!=[g["home"]["score"],g["away"]["score"]]:continue
        pairs.append((g,rid,ids));used[rid]+=1
    return [p for p in pairs if used[p[1]]==1]


def collect(get,context,history,now=None,per_kind=4):
    now=now or datetime.now(timezone.utc)
    groups={}; jobs=[]
    for code in CODES:
        h=history.get("competitions",{}).get(code,{})
        c=context.get("competitions",{}).get(code,{})
        r={"games":{},"probe":{"pre_visible":0,"pre_catalogue":0,"pre_matched":0,"pre_checked":0,"post_checked":0,"error":None}}
        groups[code]=r
        if not ident(h.get("league_id"),"l"):continue
        pre=visible_games(c,now,"pre")
        r["probe"]["pre_visible"]=len(pre)
        live=[]
        if pre:
            try:
                out=get("/leagues/"+h["league_id"]+"/matches",status="upcoming")
                if not isinstance(out["league"],dict) or out["league"].get("id")!=h["league_id"] or not isinstance(out["matches"],list):
                    raise ValueError()
                live=out["matches"]
                r["probe"]["pre_catalogue"]=len(live)
            except (APIError,KeyError,TypeError,ValueError):
                r["probe"]["error"]="catálogo de próximos partidos no disponible"
        matched=match_ids(h,pre,live,"pre")
        r["probe"]["pre_matched"]=len(matched)
        for kind,fixtures in (("pre",matched),("post",match_ids(h,visible_games(c,now,"post"),h.get("events",{}).items(),"post"))):
            for match in fixtures[:per_kind]: jobs.append((code,kind,match))
    def details(task):
        code,kind,(g,pid,ids)=task
        try: by=normalize(get("/matches/"+pid+"/lineups"),pid,ids)
        except (APIError,KeyError,TypeError,ValueError): by=None
        # Referee field confirmed by the bounded PitchAPI probe (PR #49):
        # the match summary carries "referee". It may be absent before
        # kickoff; store null then instead of inventing an assignment.
        referee=None
        try:
            summary=get("/matches/"+pid)
            name=summary.get("referee") if isinstance(summary,dict) else None
            if isinstance(name,str) and name.strip() and len(name)<=125:
                referee=name.strip()
        except (APIError,KeyError,TypeError,ValueError): referee=None
        # Request ends before kickoff to label a snapshot pre-match.
        end=datetime.now(timezone.utc)
        if kind=="pre" and end>=when(g["start"]):return code,kind,g,None
        if by is None:return code,kind,g,None
        if kind=="post":
            by={s:(p if p["status"]=="confirmed" else side(None)) for s,p in by.items()}
        return code,kind,g,{"pitch_id":pid,"referee":referee,"kickoff":g["start"],"home_id":g["home"]["id"],
                            "away_id":g["away"]["id"],"phase":kind,"observed_at":end.isoformat(),**by}
    with ThreadPoolExecutor(max_workers=3) as pool:
        for c,kind,g,row in pool.map(details,jobs):
            groups[c]["probe"][kind+"_checked"]+=1
            if row is not None:groups[c]["games"][g["id"]]=row
    return {"schema_version":1,"source":"PitchAPI","updated_at":datetime.now(timezone.utc).isoformat(),"competitions":groups}


def read(p): return json.loads(Path(p).read_text(encoding="utf-8"))


def report(data):
    print("| Competición | Previos emparejados / próximos | Previos consultados | Onces previos confirmados / proyectados | Finales con ambos onces |")
    print("| --- | --- | --- | --- | --- |")
    for code,c in data["competitions"].items():
        q=c["probe"]; a=Counter()
        for g in c["games"].values():
            if g["phase"]=="pre":
                for s in ("home","away"):a[g[s]["status"]]+=1
            elif all(g[s]["status"]=="confirmed" for s in ("home","away")):a["post"]+=1
        print(f'| {code} | {q["pre_matched"]} / {q["pre_visible"]} | {q["pre_checked"]} | {a["confirmed"]} / {a["projected"]} | {a["post"]} |')


if __name__=="__main__":
    p=ArgumentParser()
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--context",default="data/futbol/context.json")
    p.add_argument("--history",default="data/futbol/history.json")
    p.add_argument("--per-kind",type=int,default=4)
    args=p.parse_args()
    if not 1<=args.per_kind<=12:p.error("Muestra fuera de rango.")
    key=os.environ.get("PITCHAPI_KEY","").strip()
    if not key:raise SystemExit("Falta configurar PITCHAPI_KEY.")
    data=collect(http_api(key,max_calls=240),read(args.context),read(args.history),per_kind=args.per_kind)
    report(data)
    if not any(team[k]["status"]!="missing" for c in data["competitions"].values() for team in c["games"].values() for k in ("home","away")):
        raise SystemExit("No se verificó ningún once; no se guardó la captura.")
    args.output.parent.mkdir(parents=True,exist_ok=True)
    temp=args.output.with_suffix(".tmp")
    temp.write_text(json.dumps(data,ensure_ascii=False,separators=(",",":"))+"\n",encoding="utf-8")
    temp.replace(args.output)
