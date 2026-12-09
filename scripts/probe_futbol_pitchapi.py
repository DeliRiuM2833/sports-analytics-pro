"""Read-only coverage check of PitchAPI's documented free endpoints."""
import argparse
import json
import math
import os
import re
import sys
import unicodedata
from collections import defaultdict
from threading import Lock
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

BASE="https://api.pitchapi.dev/v1"
LEAGUES=[
 ("Premier League", {"premier league","english premier league"}, {"eng","gb","england","gbeng","en"}),
 ("LaLiga", {"laliga","la liga","spanish laliga","spanish la liga","primera division"}, {"esp","es","spain"}),
 ("Serie A", {"serie a","italian serie a"}, {"ita","it","italy"}),
 ("Bundesliga", {"bundesliga","german bundesliga"}, {"de","deu","ger","germany"}),
 ("Ligue 1", {"ligue 1","french ligue 1"}, {"fr","fra","france"}),
 ("Champions League", {"champions league","uefa champions league"}, None),
 ("Europa League", {"europa league","uefa europa league"}, None),
 ("Conference League", {"conference league","europa conference league","uefa europa conference league","uefa conference league"}, None),
 ("MLS", {"mls","major league soccer","american major league soccer"}, {"us","usa","united states","united states of america"}),
]
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None
class APIError(Exception):
    pass

def norm(x):
    ascii_=unicodedata.normalize("NFKD",str(x)).encode("ascii","ignore").decode().casefold()
    return " ".join(re.findall(r"[a-z0-9]+",ascii_))
def ident(s,prefix):
    return isinstance(s,str) and bool(re.fullmatch(prefix+r"_[A-Za-z0-9]+",s))
def http_api(key, max_calls=42):
    opener=build_opener(NoRedirect())
    count=0
    lock=Lock()
    def get(path, **query):
        nonlocal count
        with lock:
            count+=1
            if count>max_calls: raise APIError("límite de prueba")
        suffix="?"+urlencode(query) if query else ""
        req=Request(BASE+path+suffix,headers={"X-API-KEY":key,"Accept":"application/json"})
        try:
            with opener.open(req,timeout=14) as stream:
                return json.load(stream)["data"]
        except HTTPError as error:
            raise APIError("HTTP "+str(error.code)) from None
        except (URLError,TimeoutError,ValueError,KeyError,TypeError):
            raise APIError("respuesta no disponible o inválida") from None
    return get

def league_for(catalog, names, countries):
    matches=[]
    for item in catalog:
        country=norm(item.get("country_code",""))
        cname=norm(item.get("name",""))
        country_ok=countries is None or country.replace(" ","") in countries or country in countries
        # For unique domestic names, tolerate a federation code missing in the catalog.
        if cname in names and country_ok and ident(item.get("id"),"l"):
            matches.append(item)
    return matches[0] if len(matches)==1 else None

def kickoff(g):
    try:
        t=datetime.fromisoformat(g.get("time_utc") or "")
        return t if t.tzinfo is not None else None
    except (TypeError,ValueError):
        return None
def settled(g,now):
    if norm(g.get("status")) not in {"finished","ft","full time","fulltime","ended"}:return False
    if not ident(g.get("id"),"m") or not (k:=kickoff(g)) or k>=now:return False
    if not all(type(g.get(x)) is int and g[x]>=0 for x in ("score_home","score_away")):return False
    h,a=(g.get(s+"_team",{}).get("id") for s in ("home","away"))
    return ident(h,"t") and ident(a,"t") and h!=a

def regulation_totals(fixture,data):
    if data.get("match_id")!=fixture["id"]:return None
    teams={fixture["home_team"]["id"],fixture["away_team"]["id"]}
    ids=set(); totals=defaultdict(float); counts=defaultdict(int); phases=set()
    for part in data.get("periods",[]):
        p=norm(part.get("period")).replace(" ","")
        if p not in {"firsthalf","secondhalf","1sthalf","2ndhalf"}:continue
        half=1 if p in {"firsthalf","1sthalf"} else 2
        if half in phases:return None
        phases.add(half)
        for s in part.get("shots",[]):
            tid=s.get("team_id");sid=s.get("id");x=s.get("expected_goals")
            if tid not in teams or not ident(sid,"s") or sid in ids:return None
            ids.add(sid)
            if s.get("is_own_goal") is True:continue
            if type(x) not in (int,float) or not math.isfinite(x) or not 0<=x<=1:return None
            totals[tid]+=x
            counts[tid]+=1
    if phases!={1,2} or set(totals)!=teams:return None
    return tuple((round(totals[fixture[side+"_team"]["id"]],3),counts[fixture[side+"_team"]["id"]])
                 for side in ("home","away"))

def regulation_xg(fixture,data):
    pairs=regulation_totals(fixture,data)
    return tuple(p[0] for p in pairs) if pairs is not None else None

def run(get,now=None,n=3):
    now=now or datetime.now(timezone.utc)
    catalog=get("/leagues")["leagues"]
    rows=[]
    for name,names,countries in LEAGUES:
        code=league_for(catalog,names,countries)
        if code is None:
            rows.append((name,0,0,"Competición no identificada de forma única"));continue
        try:
            # Use the provider's current season instead of guessing season format.
            g=get("/leagues/"+code["id"]+"/matches", status="played")
        except APIError as e:
            rows.append((name,0,0,str(e)));continue
        fixtures={m["id"]:m for m in g.get("matches",[]) if settled(m,now)}
        selected=sorted(fixtures.values(),key=kickoff,reverse=True)[:n]
        ok=0; issues=[]
        for m in selected:
            try:
                x=regulation_xg(m,get("/matches/"+m["id"]+"/shots"))
                if x is None: issues.append("sin xG íntegro en tiempo regular")
                else: ok+=1
            except APIError as e: issues.append(str(e))
        if len(selected)<n:issues.append("muestra de finales insuficiente")
        rows.append((name,len(selected),ok,", ".join(dict.fromkeys(issues)) or "Verificado en muestra"))
    return rows

def safe(text):
    return re.sub(r"[^a-zA-Z0-9áéíóúñÁÉÍÓÚÑ .,/()_-]","",str(text)).strip()
def main():
    p=argparse.ArgumentParser();p.add_argument("--output")
    args=p.parse_args()
    key=os.environ.get("PITCHAPI_KEY","").strip()
    if not key:
        print("Falta configurar el secreto PITCHAPI_KEY. No se consultó la API.")
        return 2
    try:
        rows=run(http_api(key))
    except (APIError,KeyError,TypeError,ValueError) as e:
        print("No se pudo leer el catálogo de PitchAPI:",safe(e) if isinstance(e,APIError) else "formato no reconocido")
        return 2
    lines=["| Competición | Probados | xG de ambos al 90' | Resultado |","| --- | ---: | ---: | --- |"]
    for name,attempted,xg,status in rows:lines.append(f"| {name} | {attempted} | {xg} | {safe(status)} |")
    lines.append("\nEs una prueba de cobertura, no una integración ni una publicación de datos.")
    md="\n".join(lines)+"\n"
    print(md,end="")
    if args.output:
        with open(args.output,"a",encoding="utf-8") as f:f.write(md)
    return 0 if all(n==ok==3 for _,n,ok,_ in rows) else 1
if __name__=="__main__":sys.exit(main())
