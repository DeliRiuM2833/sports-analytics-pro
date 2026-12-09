"""Build an append-only 90-minute forecast ledger from published football data."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
import json
import math
from pathlib import Path
from statistics import fmean
from zoneinfo import ZoneInfo

MODEL="futbol-xg-localia-v1"
SIDES=("home","away")
OUTCOMES=("home","draw","away")
CARACAS=ZoneInfo("America/Caracas")
MIN_TEAM=5
MIN_LEAGUE=24
MARGIN=timedelta(minutes=15)

def timestamp(s):
    try:
        d=datetime.fromisoformat(s)
        return d.astimezone(timezone.utc) if d.tzinfo else None
    except (ValueError,TypeError):return None

def num(x,lo,hi):
    return type(x) in (int,float) and math.isfinite(x) and lo<=x<=hi

def score_ok(score):
    return isinstance(score,list) and len(score)==2 and all(type(x) is int and 0<=x<=30 for x in score)

def verified(row):
    if row.get("status")!="verified" or not score_ok(row.get("score")) or not timestamp(row.get("start")) or row.get("home")==row.get("away"):
        return False
    meters=row.get("metrics",{})
    return all(num(meters.get(s,{}).get("xg"),0,12) and meters[s].get("goals")==row["score"][i] and
               type(meters[s].get("shots")) is int and meters[s]["shots"]>0
               for i,s in enumerate(SIDES))

def key(code,game):
    start=timestamp(game.get("start"))
    gid=str(game.get("id",""))
    if not start or not gid.isascii() or not gid.isdigit():return None
    return f"{code}:{gid}:{int(start.timestamp())}"

def outcome(goals):
    return 0 if goals[0]>goals[1] else (1 if goals[0]==goals[1] else 2)

def distribution(rate):
    buckets=[math.exp(-rate)]
    for k in range(1,27):buckets.append(buckets[-1]*rate/k)
    mass=sum(buckets)
    return [x/mass for x in buckets]

def markets(x,y):
    p=[0.,0.,0.]; over=btts=team_h=team_a=handicap=0.
    counts={"match":[0.]*53,"home":[0.]*27,"away":[0.]*27}
    for i,a in enumerate(distribution(x)):
        for j,b in enumerate(distribution(y)):
            m=a*b;p[outcome((i,j))]+=m
            counts["match"][i+j]+=m;counts["home"][i]+=m;counts["away"][j]+=m
            if i+j>=3:over+=m
            if i>0 and j>0:btts+=m
            if i>=2:team_h+=m
            if j>=2:team_a+=m
            if i-j>=2:handicap+=m
    totals={name:[min(1.0,sum(values[i+1:])) for i in range(6 if name=="match" else 4)] for name,values in counts.items()}
    return {"p_1x2":p,"over_2_5":over,"btts":btts,"home_over_1_5":team_h,"away_over_1_5":team_a,
            "home_minus_1_5":handicap,"totals":totals}

def predict(g,group,cut):
    teams=[group.get("teams",{}).get(str(g[s]["id"])) for s in SIDES]
    if not all(isinstance(x,str) and x.startswith("t_") for x in teams) or teams[0]==teams[1]:return None,"identity"
    settled_before=cut-timedelta(hours=2)
    as_of=sorted(((mid,r) for mid,r in group.get("events",{}).items()
                  if (ts:=timestamp(r.get("start"))) and ts<=settled_before),key=lambda item:(timestamp(item[1]["start"]),item[0]),reverse=True)
    league=[r for _,r in as_of if verified(r)]
    if len(league)<MIN_LEAGUE:return None,"league"
    pool=fmean(r["metrics"][s]["xg"] for r in league for s in SIDES)
    if not .4<=pool<=3:return None,"league"
    team_data=[]
    for club in teams:
        candidates=[(mid,r) for mid,r in as_of if club in (r.get("home"),r.get("away"))][:10]
        usable=[(mid,r) for mid,r in candidates if verified(r)]
        if len(usable)<MIN_TEAM:return None,"team"
        sums=[5*pool,5*pool]
        for mid,r in usable:
            sides=SIDES if r["home"]==club else SIDES[::-1]
            for k,s in enumerate(sides):sums[k]+=r["metrics"][s]["xg"]
        team_data.append((len(usable),[n/(5+len(usable)) for n in sums],[mid for mid,_ in usable]))
    loc_rows=[r for r in league if r.get("neutral") is not True]
    loc=g.get("neutral") is False and len(loc_rows)>=MIN_LEAGUE
    h_factor=a_factor=1.0
    if loc:
        h,a=(fmean(r["metrics"][s]["xg"] for r in loc_rows) for s in SIDES)
        if h+a>0:
            h_factor=max(.82,min(1.18,2*h/(h+a)))
            a_factor=2-h_factor
    (_,h,_),(_,a,_)=team_data
    x,y=(round(max(.2,min(4.5,v)),4) for v in ((h[0]+a[1])*h_factor/2,(a[0]+h[1])*a_factor/2))
    reference=[r for r in league if r.get("neutral") is not True] if loc else (
        [r for r in league if r.get("neutral") is True] if g.get("neutral") is True else league)
    if len(reference)<MIN_LEAGUE:reference=league
    reference_mode="split" if loc and reference is not league else (
        "neutral" if g.get("neutral") is True and reference is not league else "balanced")
    outcome_counts=Counter(outcome(r["score"]) for r in reference)
    if reference_mode=="balanced" and g.get("neutral") is True:
        almost=(outcome_counts[0]+outcome_counts[2])/2
        outcome_counts[0]=outcome_counts[2]=almost
    baseline=[(outcome_counts[i]+1)/(len(reference)+3) for i in range(3)]
    return {"provider_teams":teams,"expected":[x,y],"neutral":g.get("neutral"),"home_advantage":loc,
            "sample":{"league":len(league),"home":team_data[0][0],"away":team_data[1][0],
                      "home_games":team_data[0][2],"away_games":team_data[1][2]},
            "markets":markets(x,y),"baseline":{"p_1x2":baseline,"total":fmean(sum(r["score"]) for r in reference),
                                              "n":len(reference),"basis":reference_mode}},None

def match_result(row,game,group,now):
    start=timestamp(row["start"])
    if not game or not game.get("complete") or timestamp(game.get("start"))!=start or start+timedelta(hours=2)>now:return None
    if [str(game[s]["id"]) for s in SIDES]!=row["teams"]:return None
    score=[game[s].get("score") for s in SIDES]
    if not score_ok(score) or group.get("season")!=row["season"] or group.get("league_id")!=row["league_id"]:return None
    if [group.get("teams",{}).get(str(game[s]["id"])) for s in SIDES]!=row["provider_teams"]:return None
    near=[]
    for mid,r in group.get("events",{}).items():
        dt=timestamp(r.get("start"))
        if dt and abs(dt-start)<=timedelta(minutes=30) and [r.get(s) for s in SIDES]==row["provider_teams"]:
            near.append((mid,r))
    if len(near)!=1:return None
    mid,r=near[0]
    if not verified(r) or r["score"]!=score:return None
    return {"score":score,"match_id":mid}

def report_metrics(preds,results):
    pools=defaultdict(list)
    for k,r in results.items():
        p=preds[k]
        if p["model"]==MODEL:
            for scope in ("total",p["competition"]):pools[scope].append((p,r))
    def assess(rows):
        n=len(rows)
        days=len({timestamp(p["start"]).astimezone(CARACAS).date() for p,_ in rows})
        out={"n":n,"days":days,"first_review":n>=50 and days>=10}
        if not n:return out
        for mode in ("model","baseline"):
            p1x2=lambda p: p["markets"]["p_1x2"] if mode=="model" else p["baseline"]["p_1x2"]
            total=lambda p: sum(p["expected"]) if mode=="model" else p["baseline"]["total"]
            out[mode]={"brier":round(fmean(sum((x-(i==outcome(r["score"])))**2 for i,x in enumerate(p1x2(p))) for p,r in rows),6),
                       "mae":round(fmean(abs(total(p)-sum(r["score"])) for p,r in rows),6)}
        return out
    return {"overall":assess(pools["total"]),"competitions":{c:assess(v) for c,v in pools.items() if c!="total"}}

def build(context,history,previous,now):
    if context.get("source")!="ESPN" or context.get("schema_version")!=1 or history.get("source")!="PitchAPI" or history.get("schema_version")!=1:
        raise ValueError("Fuentes del modelo no reconocidas.")
    cs,hs=(timestamp(d.get("updated_at")) for d in (context,history))
    if not cs or not hs or not now-timedelta(hours=36)<=cs<=now or not now-timedelta(hours=40)<=hs<=now:
        raise ValueError("Calendario o historial desactualizado.")
    if previous:
        if previous.get("schema_version")!=1 or previous.get("source")!="model" or not timestamp(previous.get("updated_at")) or timestamp(previous["updated_at"])>now:
            raise ValueError("Registro anterior inválido.")
        validate(previous,now)
    forecasts=dict(previous.get("forecasts",{})) if previous else {}
    results=dict(previous.get("results",{})) if previous else {}
    games={};eligible=0;issues=Counter();written=0
    for code,c in context.get("competitions",{}).items():
        group=history.get("competitions",{}).get(code) or {}
        for g in c.get("games",[]):
            k=key(code,g)
            if not k or g.get("dateTBD"):continue
            if k in games:raise ValueError("Calendario duplicado.")
            games[k]=g
            start=timestamp(g["start"])
            if g.get("complete") or g.get("state")!="pre" or not now+MARGIN<=start<=now+timedelta(days=2):continue
            eligible+=1
            if k in forecasts:continue
            if not group or group.get("issue"):
                issues["history"]+=1;continue
            pred,reason=predict(g,group,now)
            if not pred:
                issues[reason]+=1;continue
            forecasts[k]={**pred,"model":MODEL,"competition":code,"season":group["season"],"league_id":group["league_id"],
                          "game_id":str(g["id"]),"teams":[str(g[s]["id"]) for s in SIDES],"start":start.isoformat(),
                          "captured_at":now.isoformat(),"history_as_of":hs.isoformat(),"calendar_as_of":cs.isoformat()}
            written+=1
    for k,row in forecasts.items():
        if k in results:continue
        group=history.get("competitions",{}).get(row["competition"]) or {}
        if (resolved:=match_result(row,games.get(k),group,now)) is not None:
            results[k]={**resolved,"recorded_at":now.isoformat()}
    return {"schema_version":1,"source":"model","model":MODEL,"updated_at":now.isoformat(),
            "forecasts":forecasts,"results":results,"coverage":{"eligible":eligible,"new":written,"skipped":dict(issues)},
            "evaluation":report_metrics(forecasts,results)}

def validate(d,now):
    updated=timestamp(d["updated_at"])
    assert updated and updated<=now
    for k,r in d["forecasts"].items():
        start=timestamp(r["start"]);capture=timestamp(r["captured_at"])
        assert start and capture and capture<=updated and capture+MARGIN<=start
        assert k==key(r["competition"],{"id":r["game_id"],"start":r["start"]})
        assert all(t and t<=capture for t in (timestamp(r["history_as_of"]),timestamp(r["calendar_as_of"])))
        assert len(r["teams"])==len(set(r["teams"]))==2 and len(r["provider_teams"])==len(set(r["provider_teams"]))==2
        assert r["model"]==MODEL and len(r["expected"])==2 and all(num(x,.2,4.5) for x in r["expected"])
        assert all(r["sample"][s]>=MIN_TEAM for s in SIDES) and r["sample"]["league"]>=MIN_LEAGUE
        for p in (r["markets"]["p_1x2"],r["baseline"]["p_1x2"]):
            assert len(p)==3 and all(num(x,0,1) for x in p) and abs(sum(p)-1)<1e-9
        for name,value in markets(*r["expected"]).items():
            if name=="p_1x2":assert all(abs(x-y)<1e-9 for x,y in zip(r["markets"][name],value))
            elif name=="totals":
                saved=r["markets"][name]
                assert set(saved)==set(value)
                for side,expected in value.items():
                    assert len(saved[side])==len(expected) and all(num(a,0,1) and abs(a-b)<1e-9 for a,b in zip(saved[side],expected))
            else:assert num(r["markets"][name],0,1) and abs(r["markets"][name]-value)<1e-9
        assert num(r["baseline"]["total"],0,60)
    for k,r in d["results"].items():
        start=timestamp(d["forecasts"][k]["start"]);t=timestamp(r["recorded_at"])
        assert score_ok(r["score"]) and t and start+timedelta(hours=2)<=t<=updated
    assert d["evaluation"]==report_metrics(d["forecasts"],d["results"])

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--previous",type=Path)
    p.add_argument("--output",type=Path,default=Path("build/futbol/forecasts.json"))
    p.add_argument("--verify",type=Path)
    a=p.parse_args();now=datetime.now(timezone.utc)
    if a.verify:
        validate(json.loads(a.verify.read_text()),now)
        print("Registro verificado.");return
    read=lambda file:json.loads(Path("data/futbol",file).read_text())
    old=json.loads(a.previous.read_text()) if a.previous and a.previous.is_file() else None
    doc=build(read("context.json"),read("history.json"),old,now)
    validate(doc,now)
    a.output.parent.mkdir(parents=True,exist_ok=True)
    tmp=a.output.with_suffix(".tmp");tmp.write_text(json.dumps(doc,ensure_ascii=False,allow_nan=False,separators=(",",":"))+"\n");tmp.replace(a.output)
    c=doc["coverage"];e=doc["evaluation"]["overall"]
    print(f"Partidos próximos: {c['eligible']}. Registros nuevos: {c['new']}. Evaluados: {e['n']}. Omisiones: {c['skipped']}.")
    if not old and not c["new"]:raise SystemExit("La prueba no encontró un primer partido con datos suficientes.")

if __name__=="__main__":
    main()
