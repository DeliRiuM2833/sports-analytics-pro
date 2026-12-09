"""Fetch a season ledger from the authorized PitchAPI, without repo writes."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import math
import os
import re
from pathlib import Path
from threading import Lock
import time

from probe_futbol_pitchapi import APIError, LEAGUES, http_api, ident, kickoff, league_for, norm, settled
from update_futbol_xg import CODES, compatible, match, reverse_index


# Competition-scoped aliases confirmed against provider names and settled fixtures.
# A matching name alone never establishes identity: anchors still require fixture proof.
COVERAGE_NAMES = {
    "esp.1": [
        [
            "Racing",
            "Racing Santander"
        ],
        [
            "Deportivo",
            "Deportivo A Coruña"
        ],
        [
            "Alavés",
            "Deportivo Alavés"
        ]
    ],
    "ger.1": [
        [
            "Schalke",
            "Schalke 04"
        ],
        [
            "Stuttgart",
            "VfB Stuttgart"
        ],
        [
            "Mainz",
            "Mainz 05"
        ]
    ],
    "uefa.champions": [
        [
            "Stuttgart",
            "VfB Stuttgart"
        ],
        [
            "PSV",
            "PSV Eindhoven"
        ],
        [
            "S Bratislava",
            "Slovan Bratislava"
        ],
        [
            "LASK Linz",
            "LASK"
        ]
    ],
    "uefa.europa": [
        [
            "Omonia",
            "Omonia Nicosia"
        ],
        [
            "RB Salzburg",
            "Salzburg"
        ],
        [
            "Union SG",
            "Union St.Gilloise"
        ],
        [
            "Jagiellonia",
            "Jagiellonia Białystok"
        ],
        [
            "Hapoel Be'er",
            "Hapoel Beer Sheva"
        ]
    ],
    "uefa.europa.conf": [
        [
            "Hearts",
            "Heart of Midlothian"
        ],
        [
            "Midtjylland",
            "FC Midtjylland"
        ],
        [
            "SK Brann",
            "Brann"
        ],
        [
            "FC Thun",
            "Thun"
        ],
        [
            "KAA Gent",
            "Gent"
        ],
        [
            "FC Lugano",
            "Lugano"
        ],
        [
            "Red Imps",
            "Lincoln Red Imps FC"
        ],
        [
            "Kauno Zalgiris",
            "FK Kauno Žalgiris"
        ],
        [
            "Inter D'Escaldes",
            "Inter Club d'Escaldes"
        ],
        [
            "Pafos",
            "Pafos FC"
        ]
    ],
    "usa.1": [
        [
            "St. Louis",
            "St. Louis City"
        ]
    ]
}
COVERAGE_KEYS = {
    code: {norm(name): names[0] for names in groups for name in names}
    for code, groups in COVERAGE_NAMES.items()
}

def coverage_name(code, name):
    return COVERAGE_KEYS.get(code, {}).get(norm(name), name)

REGULATION={"firsthalf":1,"1sthalf":1,"secondhalf":2,"2ndhalf":2}

def signature(m):
    return [kickoff(m).isoformat(),m["home_team"]["id"],m["away_team"]["id"],m["score_home"],m["score_away"]]

def summary(m,raw):
    if raw.get("match_id")!=m["id"]:return "incomplete",None
    totals={s:{"goals":m["score_"+s],"xg":0.0,"shots":0,"sot":0} for s in ("home","away")}
    sides={m["home_team"]["id"]:"home",m["away_team"]["id"]:"away"}
    phases=set();seen=set()
    for period in raw.get("periods",[]):
        phase=norm(period.get("period")).replace(" ","")
        group=period.get("shots",[])
        if not isinstance(group,list):return "incomplete",None
        if phase not in REGULATION:
            if group or "extra" in phase or "penalt" in phase or "shootout" in phase:return "not90",None
            continue
        half=REGULATION[phase]
        if half in phases:return "incomplete",None
        phases.add(half)
        for s in group:
            tid,sid,x=s.get("team_id"),s.get("id"),s.get("expected_goals")
            if tid not in sides or not ident(sid,"s") or sid in seen:return "incomplete",None
            seen.add(sid)
            if s.get("is_own_goal") is True:continue
            sot=s.get("is_on_target")
            if type(x) not in (int,float) or not math.isfinite(x) or not 0<=x<=1 or type(sot) is not bool:
                return "incomplete",None
            row=totals[sides[tid]]
            row["xg"]+=x;row["shots"]+=1;row["sot"]+=int(sot)
    if phases!={1,2} or any(not v["shots"] for v in totals.values()):return "incomplete",None
    for v in totals.values():v["xg"]=round(v["xg"],3)
    return "verified",totals

def anchors(code,es,fixtures,now,old=None):
    named = [{**ref, **{s+'_team': {**ref[s+'_team'], 'name': coverage_name(code, ref[s+'_team']['name'])}
                          for s in ('home','away')}} for ref in fixtures]
    index=reverse_index(named,code,now)
    proposals=defaultdict(set); inverse=defaultdict(set); venue={}
    for g in es:
        if not g.get("complete"):continue
        if not all(type(g.get(s,{}).get("score")) is int for s in ("home","away")):continue
        checked={**g, **{s:{**g[s], 'name': coverage_name(code, g[s]['name'])} for s in ('home','away')}}
        ref,err=match(checked,index,code)
        if err:continue
        venue[ref["id"]]=g["neutral"] if type(g.get("neutral")) is bool else None
        for side in ("home","away"):
            a,b=g[side]["id"],ref[side+"_team"]["id"]
            proposals[a].add(b);inverse[b].add(a)
    mapped={a:next(iter(bs)) for a,bs in proposals.items()
      if len(bs)==1 and len(inverse[next(iter(bs))])==1}
    # Old IDs may be reused only where there is no current competing evidence.
    for a,b in (old or {}).items():
        if a not in proposals and b not in inverse and b not in mapped.values():
            mapped[a]=b
    return mapped,venue

def review_missing(league,ctx,perf,xg,rows,mapping):
    """Only retry the unresolved ESPN cohort with anchored team IDs."""
    by_side=defaultdict(list)
    for id_,v in rows.items():
        if v["status"]=="verified":by_side[(v["home"],v["away"])].append((id_,v))
    reviewed=Counter()
    for g in ctx.get("games",[]):
        id_=g["id"]
        if not compatible(perf.get("events",{}).get(id_,{}),g):continue
        if id_ in xg.get("events",{}):continue
        reviewed["sin_cruce_previo"]+=1
        a,b=(mapping.get(g[s]["id"]) for s in ("home","away"))
        if not a or not b:reviewed["identidad_pendiente"]+=1;continue
        dt=kickoff({"time_utc":g["start"]})
        near=[(k,r) for k,r in by_side.get((a,b),()) if abs((kickoff({"time_utc":r["start"]})-dt).total_seconds())<=1800]
        if len(near)!=1:reviewed["hora_o_partido_pendiente"]+=1;continue
        _,r=near[0]
        if r["score"]!=[g["home"]["score"],g["away"]["score"]]:reviewed["marcador_pendiente"]+=1;continue
        reviewed["recuperados"]+=1
    return dict(reviewed)

def refresh(get,context,performance,xg,previous=None,limit=2400,now=None,workers=6):
    now=now or datetime.now(timezone.utc)
    prior=(previous or {}).get("competitions",{})
    stats={}; jobs=[]; competitions={}
    def keep(code,problem):
        old=prior.get(code)
        if old:
            stats[code]={"retained_competition":True,"requested":0,"reused":sum(r["status"]=="verified" for r in old["events"].values()),"issue":problem}
            competitions[code]={**old,"issue":problem}
        else:
            stats[code]={"issue":problem,"requested":0,"reused":0}
            competitions[code]={"season":None,"teams":{},"events":{},"issue":problem}
    try:
        catalog=get("/leagues")["leagues"]
        if not isinstance(catalog,list) or not catalog:raise ValueError()
    except (APIError,KeyError,TypeError,ValueError):
        catalog=None
    for code,(_,names,countries) in zip(CODES,LEAGUES):
        if catalog is None:keep(code,"catálogo no disponible");continue
        league=league_for(catalog,names,countries)
        if league is None:keep(code,"competición no identificada");continue
        try:
            batch=get("/leagues/"+league["id"]+"/matches",status="played")
            season=batch["league"]["season"];fixtures=batch["matches"]
            if not isinstance(season,str) or not re.fullmatch(r'[0-9]{4}(?:/[0-9]{4})?',season) or not isinstance(fixtures,list):raise ValueError()
            active={m["id"]:m for m in fixtures if settled(m,now)}
            if not active:raise ValueError()
            ids=[m["id"] for m in fixtures if settled(m,now)]
            if len(ids)!=len(active):raise ValueError()
        except (APIError,KeyError,TypeError,ValueError):
            keep(code,"no se recibió un calendario completo y válido");continue
        old=prior.get(code,{})
        old_rows=old.get("events",{}) if old.get("season")==season and old.get("league_id")==league["id"] else {}
        ctx=context["competitions"].get(code,{})
        mapping,venue=anchors(code,ctx.get("games",[]),list(active.values()),now,old.get("teams",{}) if old_rows else None)
        row={"season":season,"league_id":league["id"],"teams":mapping,"events":{},"issue":None}
        competitions[code]=row;st={"requested":0,"reused":0,"retained_from_catalog":0}
        stats[code]=st
        for id_,m in sorted(active.items(),key=lambda z:kickoff(z[1]),reverse=True):
            sign=signature(m)
            previous_row=old_rows.get(id_,{})
            if previous_row.get("signature")==sign and previous_row.get("status") in {"verified","not90"}:
                row["events"][id_]=dict(previous_row,neutral=venue.get(id_,previous_row.get("neutral")));st["reused"]+=1;continue
            entry={"signature":sign,"start":sign[0],"home":sign[1],"away":sign[2],"score":sign[3:],"neutral":venue.get(id_),"status":"pending"}
            row["events"][id_]=entry;jobs.append((code,id_,m,entry))
        absent=set(old_rows)-set(active)
        for id_ in absent:
            # Do not discard verified games on a partial catalog response.
            if old_rows[id_].get("status")=="verified":
                row["events"][id_]=old_rows[id_];st["retained_from_catalog"]+=1
    jobs.sort(key=lambda j:kickoff(j[2]),reverse=True)
    lock=Lock();last=0.0
    def detail(task):
        nonlocal last
        code,id_,m,row=task
        with lock:
            dt=0.14-(time.monotonic()-last)
            if dt>0:time.sleep(dt)
            last=time.monotonic()
        try:s,v=summary(m,get("/matches/"+id_+"/shots"))
        except (APIError,TypeError,KeyError,ValueError):s,v="incomplete",None
        return code,id_,s,v
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for code,id_,status,metrics in pool.map(detail,jobs[:limit]):
            row=competitions[code]["events"][id_];row["status"]=status
            if metrics is not None:row["metrics"]=metrics
            stats[code]["requested"]+=1
    review={}
    for code,c in competitions.items():
        review[code]=review_missing(code,context["competitions"].get(code,{}),
          performance["competitions"].get(code,{}),xg["competitions"].get(code,{}),c["events"],c["teams"])
    return {"schema_version":1,"source":"PitchAPI","updated_at":now.isoformat(),
            "competitions":competitions,"refresh":stats,"legacy_review":review}

def report(d):
    lines=["| Competición | Temporada | Finales listados | Fichas válidas | Equipos vinculados | Reutilizadas | Nuevas consultas |",
           "| --- | --- | ---: | ---: | ---: | ---: | ---: |"]
    for code,meta in zip(CODES,LEAGUES):
        c=d["competitions"][code]; s=d["refresh"][code]; e=c["events"]
        seasonal=c["season"] or "sin temporada"
        lines.append(f'| {meta[0]} | {seasonal} | {len(e)} | {sum(v["status"]=="verified" for v in e.values())} | {len(c["teams"])} | {s["reused"]} | {s["requested"]} |')
    reviews=Counter()
    for d_ in d["legacy_review"].values():reviews.update(d_)
    lines.append(f'\nRevisión del cruce anterior: {reviews["recuperados"]} de {reviews["sin_cruce_previo"]} recuperados con equipos vinculados, hora y resultado confirmados.')
    lines.append("No se publica: las coincidencias no confirmadas quedan fuera del cruce.")
    return "\n".join(lines)+"\n"

def load(path):
    with Path(path).open(encoding="utf-8") as f:return json.load(f)
def cli():
    p=argparse.ArgumentParser()
    p.add_argument("--context",default="data/futbol/context.json")
    p.add_argument("--performance",default="data/futbol/performance.json")
    p.add_argument("--xg",default="data/futbol/xg.json")
    p.add_argument("--previous",type=Path)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--limit",type=int,default=2400)
    p.add_argument("--summary",type=Path)
    a=p.parse_args()
    if not 0<=a.limit<=2400:p.error("Límite fuera de rango.")
    key=os.environ.get("PITCHAPI_KEY","").strip()
    if not key:raise SystemExit("Falta PITCHAPI_KEY; no se consultó la API.")
    c,pd,xg=(load(n) for n in (a.context,a.performance,a.xg))
    prev=load(a.previous) if a.previous and a.previous.exists() else None
    if prev and (prev.get("schema_version")!=1 or prev.get("source")!="PitchAPI"):
        raise SystemExit("Caché previa no válida.")
    data=refresh(http_api(key,max_calls=2450),c,pd,xg,prev,limit=a.limit)
    md=report(data);print(md,end="")
    if a.summary:
        with a.summary.open("a",encoding="utf-8") as f:f.write(md)
    if not any(v["status"]=="verified" for c in data["competitions"].values() for v in c["events"].values()):
        raise SystemExit("No hay fichas verificadas; no se reemplazó el archivo.")
    a.output.parent.mkdir(parents=True,exist_ok=True);tmp=a.output.with_suffix(".tmp")
    tmp.write_text(json.dumps(data,separators=(",",":"),ensure_ascii=False)+"\n",encoding="utf-8")
    tmp.replace(a.output)
if __name__=="__main__":cli()
