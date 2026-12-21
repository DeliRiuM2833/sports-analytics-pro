"""Publish verified NBA/Synergy totals, captured strictly before each tip."""
from datetime import datetime, timezone
import json
from math import isfinite
from pathlib import Path
import re
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen
import argparse

from nba_context import instant
from nba_lineups import abbr
from update_nba_context import ROOT, atomic_json, validate

BASE = "https://stats.nba.com/stats/synergyplaytypes"
SIDES = ("away", "home")
DIRECTIONS = ("offensive", "defensive")
TYPES = {"transition":"Transition", "handler":"PRBallHandler", "roll":"PRRollman",
         "isolation":"Isolation", "post":"Postup"}
PHASES = {2:"Regular Season",3:"Playoffs"}
ERRORS=(OSError,ValueError,KeyError,TypeError,IndexError,AttributeError)
MIN_POSS=10
# The publish job allows 10 minutes. Ten tables with two 30-second attempts
# each can hang for over 10 minutes when stats.nba.com never answers, so the
# job was cancelled before the keep-the-old-file warning could run. Cap each
# request and stop starting new tables after this budget; skipped tables
# count as network failures so main() still warns and keeps styles.json.
REQUEST_TIMEOUT=20
TIME_BUDGET_SECONDS=480


def now():
    return datetime.now(timezone.utc)


# stats.nba.com hangs instead of answering many cloud-hosting IP ranges
# (GitHub runners included) and throttles rapid requests, so ask like the
# browser does, pace the tables and retry a transient failure once.
HEADERS={
    "Accept":"application/json, text/plain, */*",
    "Accept-Language":"en-US,en;q=0.9",
    "Origin":"https://www.nba.com",
    "Referer":"https://www.nba.com/",
    "User-Agent":"Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                 "(KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36",
    "x-nba-stats-origin":"stats",
    "x-nba-stats-token":"true",
}

def fetch(params):
    r=Request(BASE+"?"+urlencode(params),headers=HEADERS)
    with urlopen(r,timeout=REQUEST_TIMEOUT) as response:
        return json.loads(response.read(512_000))


def params_for(season,phase,play,direction):
    return dict(LeagueID="00",SeasonYear=season,SeasonType=PHASES[phase],PerMode="Totals",
                PlayerOrTeam="T",TypeGrouping=direction,PlayType=TYPES[play])


def parse(payload, params, year, phase):
    if payload.get("parameters")!=params:
        raise ValueError("El proveedor no reflejó los filtros solicitados")
    sets=[v for v in payload["resultSets"] if v["name"]=="SynergyPlayType"]
    if len(sets)!=1:
        raise ValueError("Tabla de jugadas no verificable")
    keys=sets[0]["headers"]
    rows=sets[0]["rowSet"]
    if len(rows)>30 or len(keys)!=len(set(keys)):
        raise ValueError("Tabla de equipos ambigua")
    expected_id=f"{2 if phase==2 else 4}{year-1}"
    teams={}
    ids=set()
    for values in rows:
        if len(values)!=len(keys):
            raise ValueError("Fila de equipo incompleta")
        row=dict(zip(keys,values))
        code, tid=row["TEAM_ABBREVIATION"], row["TEAM_ID"]
        if (not isinstance(code,str) or not re.fullmatch("[A-Z]{2,3}",code) or code in teams
                or type(tid) is not int or not 1610612737<=tid<=1610612766 or tid in ids
                or str(row["SEASON_ID"])!=expected_id
                or row["PLAY_TYPE"].casefold()!=params["PlayType"].casefold()
                or row["TYPE_GROUPING"].casefold()!=params["TypeGrouping"].casefold()):
            raise ValueError("Equipo, fase o tipo de jugada no coinciden")
        games,poss,points,freq,ppp=[row[key] for key in ("GP","POSS","PTS","POSS_PCT","PPP")]
        if (any(type(x) is not int for x in (games,poss,points))
                or not (0<games<=100 and poss>=MIN_POSS and 0<=points<=5*poss)
                or any(type(x) not in (int,float) or not isfinite(x) for x in (freq,ppp))
                or not (0<=freq<=1 and 0<=ppp<=5) or abs(points/poss-ppp)>.00051):
            # A missing or below-qualification row is not a 0.
            continue
        ids.add(tid)
        teams[code]={"nba_id":tid,"games":games,"poss":poss,"points":points,"freq":freq,"ppp":ppp}
    return teams


def same(row,g,day):
    try:
        return (row["cutoff"]==g["startTimeUTC"] and row["phase"]==g["season_type"]
                and instant(row["captured_at"])<instant(g["startTimeUTC"])
                and row["date"]==day and all(row["teams"][s]["team_id"]==g[s+"Team"]["id"] for s in SIDES))
    except ERRORS:
        return False


def score(row):
    return sum(len(team[d]) for team in row["teams"].values() for d in DIRECTIONS)


def build(context, previous=None, request=fetch, clock=now, warn=lambda label,e:None, pause=time.sleep, timer=time.monotonic):
    started=clock()
    budget_started=timer()
    season=context["season"]["label"]
    year=context["season"]["year"]
    day=context["date"]
    previous=previous or {}
    histories=previous.get("games",{}) if previous.get("date")==day and previous.get("season")==season else {}
    requested=[g for g in context["games"] if g["season_type"] in PHASES
               and g["status"]=="scheduled" and g.get("time_valid",True)
               and started<instant(g["startTimeUTC"])]
    tasks=[(phase,k,d) for phase in sorted({g["season_type"] for g in requested})
           for k in TYPES for d in DIRECTIONS]
    failures=[]
    def pull(key):
        phase,k,d=key
        p=params_for(season,phase,k,d)
        for attempt in (1,2):
            try:
                return parse(request(p),p,year,phase)
            except ERRORS as e:
                if attempt==2:
                    warn(key,e)
                    failures.append(e)
                    return {}
                pause(2)
    rows={}
    for index,key in enumerate(tasks):
        if index and timer()-budget_started>TIME_BUDGET_SECONDS:
            warn(key,TimeoutError("presupuesto de tiempo agotado"))
            failures.append(TimeoutError("presupuesto de tiempo agotado"))
            rows[key]={}
            continue
        if index:
            pause(1)
        rows[key]=pull(key)
    finished=clock()
    captured=finished.isoformat()
    pending={}
    for g in requested:
        gid=g["id"]
        if finished>=instant(g["startTimeUTC"]):
            continue
        teams={}
        for s in SIDES:
            team=g[s+"Team"]
            token=abbr(team["abbrev"])
            observed=context["contexts"][gid][s]["windows"]["season"]["n"]
            record=teams[s]={"team_id":team["id"], "offensive":{}, "defensive":{}}
            for direct in DIRECTIONS:
                for typ in TYPES:
                    value=rows[(g["season_type"],typ,direct)].get(token)
                    if value and value["games"]<=observed:
                        record[direct][typ]=value
        item={"date":day,"phase":g["season_type"],"cutoff":g["startTimeUTC"],"captured_at":captured,"teams":teams}
        if score(item)>0:
            pending[gid]=item
    games={}
    for g in context["games"]:
        gid=g["id"]
        old=histories.get(gid)
        new=pending.get(gid)
        if old and same(old,g,day) and (new is None or score(old)>score(new)):
            games[gid]=old
        elif new:
            games[gid]=new
    return {"schema_version":1,"date":day,"season":season,"source":"NBA Stats · Synergy",
            "updated_at":captured,"games":games,
            "coverage":{"eligible":len(requested),"published":len(games),
                        "full":sum(score(g)==2*len(TYPES)*len(DIRECTIONS) for g in games.values()),
                        "tables_ok":sum(bool(v) for v in rows.values()),"tables_expected":len(tasks),
                        "tables_failed":len(failures),
                        "network_failed":sum(isinstance(e,OSError) for e in failures)}}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--data",type=Path,default=ROOT/"data"/"nba")
    args=parser.parse_args()
    context=validate(json.loads((args.data/"context.json").read_text()))
    path=args.data/"styles.json"
    try:
        old=json.loads(path.read_text())
    except (OSError,ValueError):
        old={}
    report=build(context,old,warn=lambda k,e:print(f"{k}: {type(e).__name__}: {e}",flush=True))
    count=report["coverage"]
    print(report["date"],count,flush=True)
    if count["eligible"] and not count["tables_ok"]:
        if count["network_failed"]==count["tables_expected"]:
            # The source never answered (stats.nba.com does not respond to
            # many cloud IP ranges). Keep the published file, say so loudly
            # in the run annotations and retry next cycle instead of
            # failing every scheduled run for an external block.
            print("::warning::stats.nba.com no respondió ninguna tabla de tipos "
                  "de jugada; se conserva styles.json publicado y se reintenta "
                  "en el próximo ciclo.",flush=True)
            return
        raise ValueError("Sin tablas NBA verificadas; se conserva el archivo publicado")
    if not count["published"]:
        return
    if old.get("games")==report["games"] and old.get("date")==report["date"]:
        return
    atomic_json(path,report)


if __name__=="__main__":
    main()
