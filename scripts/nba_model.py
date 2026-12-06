"""Experimental NBA team baseline. No injury, lineup, prop or odds inputs."""
import hashlib
import json
from datetime import timedelta
from math import isfinite
from random import Random

from nba_context import instant

VERSION = "nba-team-pace-efficiency-v0.1"
LEAD = timedelta(minutes=10)
BINS = (209,219,229,239,249)
SIDES = ("away","home")
N = 6000

def identity(g):
    return {"id":str(g["id"]), "date":g["date"], "start":g["startTimeUTC"],
            "teams":{s:g[s+"Team"]["id"] for s in SIDES},"neutral":g["neutral"],
            "season_type":g["season_type"]}

def sample(side, last, weights):
    blended={}
    for name in ("ortg","drtg","pace"):
        xs=[side[k]["stats"][name] for k in ("season",last)]
        lo,hi=(70,130) if name=="pace" else (65,160)
        if any(type(x) not in (int,float) or not isfinite(x) or not lo<=x<=hi for x in xs):
            raise ValueError("Ritmo o eficiencia fuera de rango")
        blended[name]=sum(x*w for x,w in zip(xs,weights))
    return blended

def simulate(game,inputs):
    a,h=(inputs[s] for s in SIDES)
    pace=(a["pace"]+h["pace"])/2
    raw=[pace/100*(a["ortg"]+h["drtg"])/2,pace/100*(h["ortg"]+a["drtg"])/2]
    if not game["neutral"]:
        raw[0]-=1.2
        raw[1]+=1.2
    random=Random(int(hashlib.sha256((VERSION+game["id"]).encode()).hexdigest()[:16],16))
    sums=[0,0]
    counts=[0]*6
    wins=0
    for _ in range(N):
        common=random.gauss(0,5)
        x,y=(max(1,round(p+common+random.gauss(0,11))) for p in raw)
        if x==y:
            # Approximate overtime for regulation draws; never freeze a tied final.
            x+=max(1,round(random.gauss(11,4)))
            y+=max(1,round(random.gauss(11,4)))
            if x==y:
                if random.randrange(2):x+=1
                else:y+=1
        sums[0]+=x
        sums[1]+=y
        wins+=y>x
        counts[sum(x+y>edge for edge in BINS)]+=1
    return {"simulations":N,"home_win":wins/N,
            "points":{"away":round(sums[0]/N,1),"home":round(sums[1]/N,1)},
            "total":round(sum(sums)/N,1),"bins":counts}

def capture(game, context, performance, now):
    g=identity(game)
    cutoff=instant(g["start"])
    if (game["status"]!="scheduled" or not game["time_valid"] or game["season_type"] not in (2,3)
            or cutoff-now<LEAD or context.get("date")!=g["date"] or performance.get("date")!=g["date"]
            or performance.get("schema_version")!=1 or context.get("schema_version")!=1):
        return None
    if any(not now-timedelta(hours=8)<=instant(doc["updated_at"])<=now for doc in (context,performance)):
        return None
    feature=performance.get("games",{}).get(g["id"])
    if not feature or feature["cutoff"]!=g["start"]:
        return None
    metrics={}
    points={}
    windows={}
    for side in SIDES:
        report=feature["teams"][side]
        if report["team_id"]!=g["teams"][side]:return None
        row=report["windows"]["all"]
        season=row["season"]
        def full(key,n):
            r=row.get(key,{})
            return r.get("expected",-1)==r.get("verified") and r["verified"]>=n and isinstance(r.get("stats"),dict)
        if not full("season",5):return None
        # Ten verified games are preferred; with 5–9 use season only rather than replacing a missing recent window.
        last="ten" if full("ten",10) else "season"
        metrics[side]=sample(row,last,(0.55,0.45))
        points[side]=season["stats"]["points"]
        if type(points[side]) not in (int,float) or not 65<=points[side]<=160:return None
        windows[side]={"season":season["verified"],"recent":row["ten"]["verified"] if last=="ten" else 0}
    doc={"game":g,"version":VERSION,"captured_at":now.isoformat(),"performance_at":performance["updated_at"],
         "features":metrics,"sample":windows,"baseline":{"home_win":.5,"points":points},
         "forecast":simulate(g,metrics)}
    doc["input_sha256"]=hashlib.sha256(json.dumps({"identity":g,"features":metrics,"sample":windows,
        "reference":points,"performance_at":doc["performance_at"]},sort_keys=True,allow_nan=False).encode()).hexdigest()
    return doc

def publication_in_time(record,published):
    # Git stores seconds, whereas the capture timer records fractional seconds.
    return published is not None and (
        instant(record["captured_at"]).replace(microsecond=0)<=published
        <=instant(record["game"]["start"])-timedelta(minutes=2))

def compare(record, final, published):
    g=record["game"]
    if (final["status"]!="final" or identity(final)!=g or not publication_in_time(record,published)):
        return None
    actual={s:final[s+"Team"]["score"] for s in SIDES}
    if (any(type(n) is not int or n<1 or n>300 for n in actual.values()) or actual["away"]==actual["home"]):
        return None
    y=actual["home"]>actual["away"]
    stats={}
    for name,source in (("model",record["forecast"]),("baseline",record["baseline"])):
        stats[name]={"brier":(source["home_win"]-y)**2,
          "mae_team":sum(abs(source["points"][s]-actual[s]) for s in SIDES)/2,
          "mae_total":abs(source.get("total",sum(source["points"].values()))-sum(actual.values()))}
    return {"game":g,"version":record["version"],"actual":actual,"published_at":published.isoformat(),"errors":stats}

def aggregate(evaluated):
    def groups(rows):
        return {k:{m:round(sum(x["errors"][k][m] for x in rows)/len(rows),4) if rows else None
                   for m in ("brier","mae_team","mae_total")} for k in ("model","baseline")}
    rows=[x for x in evaluated if x["version"]==VERSION]
    days={}
    for row in rows:days.setdefault(row["game"]["date"],[]).append(row)
    return {"games":len(rows),"dates":len(days),"metrics":groups(rows),
            "last_day":max(days,default=None),
            "last_day_games":len(days[max(days)]) if days else 0}
