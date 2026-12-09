"""Resolve optional portraits via PitchAPI, keeping the snapshot's XI intact."""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re

from probe_futbol_pitchapi import APIError, http_api, ident, norm

CDN=re.compile(r"https://cdn\.pitchapi\.dev/images/players/[0-9a-f]{64}\.webp",re.ASCII)

def approved(url):
    return isinstance(url,str) and CDN.fullmatch(url) is not None

def enrich(get,snapshot,limit=110):
    games=[g for comp in snapshot["competitions"].values() for g in comp["games"].values()]
    # Prioritize the nearest upcoming kickoffs; only use starting players on screen.
    games.sort(key=lambda g:(g["phase"]!="pre",g["kickoff"]))
    known=defaultdict(set)
    for g in games:
        for side in ("home","away"):
            for p in g[side]["starters"]:
                if ident(p["id"],"p"):known[p["id"]].add(norm(p["name"]))
    previous=snapshot.get("portraits",{})
    portraits={k:v for k,v in previous.items() if k in known and approved(v)}
    to_add=[(k,n) for k,n in known.items() if k not in portraits][:limit]
    def fetch(p):
        pid,names=p
        try: details=get("/players/"+pid)
        except (APIError,KeyError,TypeError,ValueError): return pid,None
        if not isinstance(details,dict) or details.get("id")!=pid or norm(details.get("name","")) not in names:
            return pid,None
        url=details.get("image_url")
        return pid,url if approved(url) else None
    with ThreadPoolExecutor(max_workers=3) as pool:
        for pid,url in pool.map(fetch,to_add):
            if url: portraits[pid]=url
    snapshot["portraits"]=portraits
    return len(to_add),len(portraits)

if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("snapshot",type=Path)
    p.add_argument("--limit",type=int,default=110)
    a=p.parse_args()
    if not 1<=a.limit<=200:p.error("Límite de fotos no válido.")
    d=json.loads(a.snapshot.read_text(encoding="utf-8"))
    if d.get("source")!="PitchAPI" or d.get("schema_version")!=1:p.error("Captura no reconocida.")
    key=os.environ.get("PITCHAPI_KEY","").strip()
    if not key:raise SystemExit("Falta PITCHAPI_KEY.")
    requested,total=enrich(http_api(key,max_calls=a.limit),d,a.limit)
    print(f"Fotos verificadas por ID y nombre: {total}; perfiles consultados: {requested}.")
    temp=a.snapshot.with_suffix(".tmp")
    temp.write_text(json.dumps(d,ensure_ascii=False,separators=(",",":"))+"\n",encoding="utf-8")
    temp.replace(a.snapshot)
