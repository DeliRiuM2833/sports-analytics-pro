"""Make an immutable private pregame capture; evaluate it with later finals."""
from argparse import ArgumentParser
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path

from test_futbol_corners_cards import BASE, MARKETS, Match, measures, pack, project, score

VERSION = "futbol-corners-y-amarillas-v1"
LEAD = timedelta(minutes=15)
HORIZON = timedelta(days=2)


def instant(value):
    try:
        t=datetime.fromisoformat(value)
        return t if t.tzinfo is not None else None
    except (TypeError, ValueError):
        return None


def fingerprint(value):
    return sha256(json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()


def capture(context,tactics,history,now):
    sources=(context,tactics,history)
    for data,days in zip(sources,(1,2,2)):
        time=instant(data.get("updated_at"))
        if time is None or not now-timedelta(days=days)<=time<=now:
            raise ValueError("Fuente sin fecha vigente; no se guardan pronósticos")
    hist={market:pack(tactics,history,market) for market in MARKETS}
    records,omitted={},0
    for league,group in context["competitions"].items():
        mapping=history["competitions"].get(league,{}).get("teams",{})
        for g in group["games"]:
            at=instant(g.get("start"))
            if (at is None or not now+LEAD<=at<=now+HORIZON or g.get("state")!="pre" or
                    g.get("complete") or g.get("dateTBD") or g.get("timeValid") is not True):
                continue
            hid,aid=(mapping.get(str(g[s].get("id"))) for s in ("home","away"))
            if not hid or not aid or hid==aid:
                omitted+=1
                continue
            mid=str(g["id"])
            item=Match(league,mid,at,hid,aid,(0,0))
            forecasts={m:p for m,lines in MARKETS.items() if (p:=project(item,hist[m],lines)) is not None}
            if not forecasts:
                omitted+=1
                continue
            key=f"{league}:{mid}:{int(at.timestamp())}"
            records[key]=dict(league=league,fixture_id=mid,start=at.isoformat(),home=hid,away=aid,markets=forecasts)
    return dict(model=VERSION,captured_at=now.isoformat(),lead_minutes=15,
                source_sha256={k:fingerprint(v) for k,v in zip(("context","tactics","history"),sources)},
                fixtures=records,omitted=omitted)


def settle(archive,tactics,history):
    if archive.get("model")!=VERSION or (captured:=instant(archive.get("captured_at"))) is None:
        raise ValueError("Registro privado no compatible")
    result={}
    for market,lines in MARKETS.items():
        index={}
        for game in pack(tactics,history,market):
            key=(game.league,game.start,game.home,game.away)
            index.setdefault(key,[]).append(game)
        rows=[]
        for entry in archive["fixtures"].values():
            at=instant(entry.get("start"))
            if at is None or captured+LEAD>at or market not in entry["markets"]:
                continue
            candidates=index.get((entry["league"],at,entry["home"],entry["away"]),[])
            if len(candidates)==1:
                rows.append(score(candidates[0],entry["markets"][market],lines))
        result[market]=measures(rows,lines)
    return result


def main():
    p=ArgumentParser()
    p.add_argument("--output",type=Path,default=Path("build/futbol/private-counts-pregame.json"))
    p.add_argument("--settle",type=Path)
    a=p.parse_args()
    def read(name):
        return json.loads((BASE/name).read_text())
    t,h=read("tactics.json"),read("history.json")
    if a.settle:
        print(json.dumps(settle(json.loads(a.settle.read_text()),t,h),ensure_ascii=False,allow_nan=False))
        return
    data=capture(read("context.json"),t,h,datetime.now(timezone.utc))
    a.output.parent.mkdir(parents=True,exist_ok=True)
    # Never overwrite a previously created capture.
    with a.output.open("x",encoding="utf-8") as file:
        file.write(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+"\n")
    info=dict(as_of=data["captured_at"],fixtures=len(data["fixtures"]),omitted=data["omitted"],
              by_market={m:sum(m in v["markets"] for v in data["fixtures"].values()) for m in MARKETS},
              first_start=min((v["start"] for v in data["fixtures"].values()),default=None),
              last_start=max((v["start"] for v in data["fixtures"].values()),default=None),
              sha256=sha256(a.output.read_bytes()).hexdigest())
    print(json.dumps(info,ensure_ascii=False))


if __name__=="__main__":
    main()
