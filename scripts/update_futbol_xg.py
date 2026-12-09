"""Join PitchAPI shot xG to verified ESPN football matches. No repo writes."""
import argparse
import collections
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from probe_futbol_pitchapi import (
    APIError, LEAGUES, http_api, kickoff, league_for, norm, settled, regulation_totals,
)

CODES=("eng.1","esp.1","ita.1","ger.1","fra.1","uefa.champions",
       "uefa.europa","uefa.europa.conf","usa.1")
# Explicit aliases only. No substring or fuzzy score matching.
ALIASES=(
 ("manchester city","man city"),("manchester united","man utd","man united"),
 ("newcastle united","newcastle","newcastle utd"),("leeds united","leeds"),
 ("tottenham hotspur","tottenham","spurs"),("brighton and hove albion","brighton","brighton hove albion"),
 ("nottingham forest","nottm forest"),("crystal palace","c palace"),
 ("afc bournemouth","bournemouth"),("hull city","hull"),("ipswich town","ipswich"),
 ("coventry city","coventry"),("real betis","betis"),("atletico madrid","atletico"),
 ("athletic bilbao","athletic club","athletic"),("celta vigo","celta","rc celta"),
 ("real sociedad","real sociedad futbol"),("rayo vallecano","rayo"),
 ("racing santander","racing de santander"),("deportivo la coruna","deportivo coruna","deportivo"),
 ("udinese","udinese calcio"),("ac milan","milan"),("internazionale","inter milan","inter"),
 ("as roma","roma"),("ssc napoli","napoli"),("hellas verona","verona"),
 ("bayern munich","fc bayern munchen","bayern munchen","bayern"),
 ("borussia dortmund","dortmund","bvb"),("bayer leverkusen","bayer 04 leverkusen","leverkusen"),
 ("werder bremen","sv werder bremen","bremen"),("hamburger sv","hamburg"),
 ("fc koln","1 fc koln","cologne","fc cologne","koln"),
 ("borussia monchengladbach","gladbach","monchengladbach"),
 ("eintracht frankfurt","frankfurt"),("sv elversberg","elversberg"),
 ("paris saint germain","paris sg","psg"),("olympique lyonnais","lyon"),
 ("olympique marseille","olympique de marseille","marseille"),("stade rennais","rennes"),
 ("rc lens","lens"),("le havre","le havre ac"),("as monaco","monaco"),
 ("club brugge","club brugge kv"),("sporting cp","sporting lisbon","sporting"),
 ("shakhtar donetsk","shakhtar"),("slavia praha","slavia prague"),
 ("sparta praha","sparta prague","sparta"),("fk crvena zvezda","red star belgrade","red star"),
 ("universitatea craiova","univ craiova","craiova"),
 ("hb topola","tsc backa topola"),("kobenhavn","fc copenhagen","copenhagen","fc kobenhavn"),
 ("kups","kups kuopio"),("ferencvaros","ferencvarosi tc"),
 ("royale union saint gilloise","union saint gilloise","union sg"),
 ("rb salzburg","red bull salzburg","fc salzburg"),("nec nijmegen","nec"),
 ("st truiden","sint truidense","sint truidense vv"),
 ("lincoln red imps","red imps"),("fk borac banja luka","borac banja luka","borac"),
)
# City/franchise shorthands only when the competition is MLS.
MLS=(
 ("inter miami cf","inter miami","miami"),("charlotte fc","charlotte"),
 ("chicago fire fc","chicago fire","chicago"),("fc cincinnati","cincinnati"),
 ("columbus crew","columbus"),("fc dallas","dallas"),("houston dynamo fc","houston dynamo","houston"),
 ("los angeles fc","lafc"),("nashville sc","nashville"),("new england revolution","new england"),
 ("orlando city sc","orlando city","orlando"),("philadelphia union","philadelphia"),
 ("new york red bulls","red bull ny","ny red bulls"),("real salt lake","salt lake"),
 ("san jose earthquakes","san jose"),("st louis city sc","st louis"),
 ("vancouver whitecaps fc","vancouver whitecaps","vancouver"),("cf montreal","montreal"),
)
ALIAS={v:row[0] for row in ALIASES for v in row}
MLS_ALIAS={v:row[0] for row in MLS for v in row}
def club(name,code):
    s=norm(str(name).casefold().translate(str.maketrans("øłđ","old"))).replace(" and "," ")
    if code=="usa.1":return MLS_ALIAS.get(s,s)
    # "Inter" is only Inter Milan in Serie A or Champions, never Inter d'Escaldes.
    if s=="inter" and code not in ("ita.1","uefa.champions"):return s
    return ALIAS.get(s,s)

def instant(value):
    try:
        d=datetime.fromisoformat(value)
        return d if d.tzinfo is not None else None
    except (TypeError,ValueError):return None

def compatible(old,current):
    return old.get("status")=="ok" and current.get("complete") is True and (
      instant(old.get("start")) is not None and instant(old.get("start"))==instant(current.get("start"))
      and old.get("home")==current["home"]["id"] and old.get("away")==current["away"]["id"]
    ) and all(type(current[s].get("score")) is int and old.get("stats",{}).get(current[s]["id"],{}).get("goals")==current[s]["score"] for s in ("home","away"))

def reverse_index(fixtures,code,now):
    output=collections.defaultdict(dict)
    for m in fixtures:
        if not settled(m,now):continue
        h,a=(club(m[s+"_team"]["name"],code) for s in ("home","away"))
        if h and a and h!=a:
            output[(h,a)].setdefault(m["id"],[]).append(m)
    return output

def match(g,index,code):
    h,a=(club(g[s]["name"],code) for s in ("home","away"))
    if not h or not a or h==a:return None,"equipos sin identidad"
    t=instant(g.get("start"))
    if t is None:return None,"hora sin verificar"
    es=index.get((h,a),{})
    near=[]
    for rows in es.values():
        for p in rows:
            if abs((kickoff(p)-t).total_seconds())<=1800:near.append(p)
    if len(near)!=1:return None,"sin coincidencia única de equipos y hora"
    p=near[0]
    if (p["score_home"],p["score_away"])!=(g["home"]["score"],g["away"]["score"]):
        return None,"marcador distinto"
    return p,None

def collect(get,context,performance,now=None):
    now=now or datetime.now(timezone.utc)
    catalog=get("/leagues")["leagues"]
    comps={}; attempts=[]
    for code,(name,names,countries) in zip(CODES,LEAGUES):
        ct=context["competitions"].get(code,{}); ps=performance["competitions"].get(code,{}).get("events",{})
        eligible=[m for m in ct.get("games",[]) if compatible(ps.get(m["id"],{}),m)]
        row={"name":name,"eligible":len(eligible),"matched":0,"events":{},"exclusions":{}}
        comps[code]=row
        league=league_for(catalog,names,countries)
        if league is None:
            row["exclusions"]["competición sin identificación"]=len(eligible);continue
        try:index=reverse_index(get("/leagues/"+league["id"]+"/matches",status="played")["matches"],code,now)
        except APIError as e:
            row["exclusions"][str(e)]=len(eligible);continue
        candidates=collections.defaultdict(list)
        for g in eligible:
            ref,err=match(g,index,code)
            if err:row["exclusions"][err]=row["exclusions"].get(err,0)+1;continue
            candidates[ref["id"]].append((code,g,ref))
        for group in candidates.values():
            if len(group)!=1:
                row["exclusions"]["identificador repetido"]=row["exclusions"].get("identificador repetido",0)+len(group)
                continue
            row["matched"]+=1
            attempts.append(group[0])
    if len(attempts)>245:raise ValueError("Muestra excede el límite de la prueba")
    def query(arg):
        code,g,ref=arg
        try:
            x=regulation_totals(ref,get("/matches/"+ref["id"]+"/shots"))
            return (code,g,ref,x,None if x else "sin xG a 90 minutos")
        except APIError as e:return (code,g,ref,None,str(e))
    with ThreadPoolExecutor(max_workers=5) as pool:
        for code,g,ref,x,err in pool.map(query,attempts):
            row=comps[code]
            if err:
                row["exclusions"][err]=row["exclusions"].get(err,0)+1;continue
            row["events"][g["id"]]={"start":g["start"],"home_id":g["home"]["id"],
              "away_id":g["away"]["id"],"home_score":g["home"]["score"],"away_score":g["away"]["score"],
              "pitch_id":ref["id"],"home":{"xg":x[0][0],"shots":x[0][1]},
              "away":{"xg":x[1][0],"shots":x[1][1]}}
    return {"schema_version":1,"source":"PitchAPI","updated_at":now.isoformat(),"competitions":comps}

def main():
    p=argparse.ArgumentParser();p.add_argument("--context",default="data/futbol/context.json",type=Path)
    p.add_argument("--performance",default="data/futbol/performance.json",type=Path)
    p.add_argument("--output",required=True,type=Path);p.add_argument("--summary",type=Path)
    a=p.parse_args();key=os.environ.get("PITCHAPI_KEY","").strip()
    if not key:raise SystemExit("Falta PITCHAPI_KEY; no se ejecutó el cruce.")
    with a.context.open(encoding="utf-8") as f:c=json.load(f)
    with a.performance.open(encoding="utf-8") as f:v=json.load(f)
    if c.get("schema_version")!=1 or v.get("schema_version")!=1:raise SystemExit("Esquema no reconocido.")
    try:out=collect(http_api(key,max_calls=255),c,v)
    except (APIError,ValueError,KeyError,TypeError):raise SystemExit("No fue posible completar la validación del cruce.") from None
    lines=["| Competición | Fichas a 90 min | Coincidencias | Con xG de ambos |",
           "| --- | ---: | ---: | ---: |"]
    for g in out["competitions"].values():
        lines.append(f'| {g["name"]} | {g["eligible"]} | {g["matched"]} | {len(g["events"])} |')
    for g in out["competitions"].values():
        if g["exclusions"]: lines.append("\n- "+g["name"]+": "+", ".join(f"{k} ({v})" for k,v in sorted(g["exclusions"].items())))
    md="\n".join(lines)+"\n"
    print(md,end="")
    if a.summary:
        with a.summary.open("a",encoding="utf-8") as f:f.write(md)
    if not any(g["events"] for g in out["competitions"].values()):raise SystemExit("No hay cruces verificables.")
    a.output.parent.mkdir(parents=True,exist_ok=True)
    temp=a.output.with_suffix(".tmp");temp.write_text(json.dumps(out,separators=(",",":"))+"\n",encoding="utf-8")
    temp.replace(a.output)
if __name__=="__main__":main()
