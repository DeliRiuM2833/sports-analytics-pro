"""Build a limited pre-match stats preview without estimating missing xG."""
import argparse
import json
import math
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

URL = "https://site.api.espn.com/apis/site/v2/sports/soccer/{}/summary?event={}"
ZONE = ZoneInfo("America/Caracas")
KEYS = {"shots":("totalShots",), "sot":("shotsOnTarget",),
        "xg":("expectedGoals", "expectedGoalsFor", "xG")}

def instant(iso):
    d=datetime.fromisoformat(iso)
    if d.tzinfo is None: raise ValueError("Fecha sin zona")
    return d

def number(v, integer=True):
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?",str(v).strip()): return None
    x=float(v)
    if not math.isfinite(x) or (integer and (not x.is_integer() or x>100)): return None
    if not integer and x>25: return None
    return int(x) if integer else x

def normalize(raw, expected):
    header=raw["header"]; c=header["competitions"][0]; typ=c["status"]["type"]
    ids={side:expected[side]["id"] for side in ("home","away")}
    if str(header["id"])!=expected["id"] or instant(c["date"])!=instant(expected["start"]):
        raise ValueError("Ficha no coincide con el calendario")
    comp={p["homeAway"]:p for p in c["competitors"]}
    if set(comp)!=set(ids) or any(str(comp[s]["id"])!=tid for s,tid in ids.items()):
        raise ValueError("Los equipos de la ficha no coinciden")
    if typ.get("completed") is not True: raise ValueError("El partido no es final")
    # Box scores of matches with extra time are not a 90-minute sample.
    if typ.get("name")!="STATUS_FULL_TIME":
        return {"status":"no_regulation_total"}
    teams={str(p["team"]["id"]):p.get("statistics",[]) for p in raw.get("boxscore",{}).get("teams",[])}
    out={}
    for side,tid in ids.items():
        stats={d["name"]:d.get("value",d.get("displayValue")) for d in teams.get(tid,[]) if "name" in d}
        m={"goals":number(comp[side].get("score"))}
        for key, aliases in KEYS.items():
            m[key]=next((n for k in aliases if (n:=number(stats.get(k),key!="xg")) is not None),None)
        if m["shots"] is not None and m["sot"] is not None and m["sot"]>m["shots"]:m["sot"]=None
        out[tid]=m
    return {"status":"ok","start":expected["start"],"season":header.get("season",{}).get("year"),
            "neutral":expected["neutral"],"home":ids["home"],"away":ids["away"],"stats":out}

def candidates(group,date,limit):
    completed=sorted((m for m in group["games"] if m["complete"]),key=lambda m:instant(m["start"]),reverse=True)
    view=sorted((m for m in group["games"] if not m["dateTBD"]),key=lambda m:instant(m["start"]))
    featured=next((m for m in view if instant(m["start"]).astimezone(ZONE).date().isoformat()>=date),view[-1] if view else None)
    priority={}
    if featured:
        for side in ("home","away"):
            t=featured[side]["id"]
            prior=[g for g in completed if instant(g["start"])<instant(featured["start"]) and t in (g["home"]["id"],g["away"]["id"])]
            for g in prior[:10]:priority[g["id"]]=g
    # Add current competition history without starving the first fixture's teams.
    for g in completed:
        if len(priority)>=limit:break
        priority[g["id"]]=g
    return list(priority.values())[:limit]

def fetch_one(entry):
    code,g=entry
    try:
        if not re.fullmatch(r"[0-9]+",g["id"]):raise ValueError("ID inválido")
        req=Request(URL.format(code,g["id"]),headers={"User-Agent":"Mozilla/5.0","Accept":"application/json"})
        with urlopen(req,timeout=9) as stream:raw=json.load(stream)
        return code,g["id"],normalize(raw,g)
    except (OSError,ValueError,KeyError,IndexError,TypeError,OverflowError):
        return code,g["id"],{"status":"missing"}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--context",type=Path,default=Path("data/futbol/context.json"))
    p.add_argument("--output",type=Path,default=Path("data/futbol/performance.json"))
    p.add_argument("--limit",type=int,default=26)
    args=p.parse_args()
    if not 20<=args.limit<=50: p.error("Límite fuera de rango")
    d=json.loads(args.context.read_text(encoding="utf8"))
    comps={c:{"events":{}} for c in d["competitions"]}
    work=[(c,g) for c,m in d["competitions"].items() for g in candidates(m,d["date"],args.limit)]
    with ThreadPoolExecutor(max_workers=8) as pool:
        for c,e,row in pool.map(fetch_one,work):comps[c]["events"][e]=row
    assert any(row["status"]=="ok" for g in comps.values() for row in g["events"].values()),"Sin fichas válidas; no se reemplaza la captura"
    j={"schema_version":1,"source":"ESPN","updated_at":datetime.now(timezone.utc).isoformat(),
       "context_date":d["date"],"competitions":comps}
    tmp=args.output.with_suffix(".tmp");args.output.parent.mkdir(parents=True,exist_ok=True)
    tmp.write_text(json.dumps(j,ensure_ascii=False,separators=(",",":"))+"\n",encoding="utf8")
    tmp.replace(args.output)
    for name,c in comps.items():
        vals=list(c["events"].values());ok=[r for r in vals if r["status"]=="ok"]
        totals={key:sum(all(t[key] is not None for t in r["stats"].values()) for r in ok) for key in ("goals","shots","sot","xg")}
        print(name,"válidos/asignados",len(ok),len(vals),totals,flush=True)
if __name__=="__main__":main()
