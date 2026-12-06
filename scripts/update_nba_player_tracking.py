"""Join NBA's date-bounded tracking to independently verified pregame appearances."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
import json
import math
from pathlib import Path
import re
import tempfile
import unicodedata
from zoneinfo import ZoneInfo
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from nba_context import instant
from nba_performance import collect_history
from update_nba_context import fetch as fetch_espn

EASTERN = ZoneInfo("America/New_York")
ROOT = Path(__file__).resolve().parents[1]
BASE = "https://stats.nba.com/stats/leaguedashptstats"
KINDS = {"Passing": ("AST", "POTENTIAL_AST"), "Rebounding": ("REB", "REB_CHANCES")}
PHASES = {2: "Regular Season", 3: "Playoffs"}
TEAMS = {
    "ATL":1610612737,"BOS":1610612738,"CLE":1610612739,"NOP":1610612740,"CHI":1610612741,
    "DAL":1610612742,"DEN":1610612743,"GSW":1610612744,"HOU":1610612745,"LAC":1610612746,
    "LAL":1610612747,"MIA":1610612748,"MIL":1610612749,"MIN":1610612750,"BKN":1610612751,
    "NYK":1610612752,"ORL":1610612753,"IND":1610612754,"PHI":1610612755,"PHX":1610612756,
    "POR":1610612757,"SAC":1610612758,"SAS":1610612759,"OKC":1610612760,"TOR":1610612761,
    "UTA":1610612762,"MEM":1610612763,"WAS":1610612764,"DET":1610612765,"CHA":1610612766,
}
ALIASES = {"GS":"GSW","NO":"NOP","NY":"NYK","SA":"SAS","UTAH":"UTA","WSH":"WAS","BRK":"BKN","NJ":"BKN","PHO":"PHX"}

def team_code(s):
    return ALIASES.get(s,s)

def name_key(s):
    return "".join(x for x in unicodedata.normalize("NFKD",s.casefold()) if x.isalnum())

def query(day,season,phase,kind):
    day = date.fromisoformat(day).strftime("%m/%d/%Y")
    params = dict.fromkeys(("College Conference Country Division DraftPick DraftYear GameScope Height Location Outcome PlayerExperience "
        "PlayerPosition SeasonSegment StarterBench VsConference VsDivision Weight").split(),"")
    params.update(DateFrom=day,DateTo=day,LastNGames="0",LeagueID="00",Month="0",OpponentTeamID="0",
                  PORound="0",PerMode="Totals",PlayerOrTeam="Player",PtMeasureType=kind,
                  Season=season,SeasonType=phase,TeamID="0")
    return params

def fetch(params):
    req = Request(BASE+"?"+urlencode(params), headers={
        "User-Agent":"Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36",
        "Accept":"application/json, text/plain, */*", "Origin":"https://www.nba.com", "Referer":"https://www.nba.com/"})
    with urlopen(req,timeout=16) as r:
        return json.load(r)

def parse(doc,params,kind):
    plain,tracking = KINDS[kind]
    echoed = doc["parameters"]
    for k in ("DateFrom","DateTo","Season","SeasonType","LeagueID","PerMode","PlayerOrTeam","PtMeasureType","TeamID"):
        if str(echoed.get(k)) != params[k]:
            raise ValueError(f"NBA no confirmó el filtro {k}")
    result, = doc["resultSets"]
    fields = result["headers"]
    if len(set(fields)) != len(fields) or not set(("PLAYER_ID","PLAYER_NAME","TEAM_ID","TEAM_ABBREVIATION","GP","MIN",plain,tracking)) <= set(fields):
        raise ValueError("Columnas de seguimiento no verificables")
    rows = {}
    for row in result["rowSet"]:
        if len(row)!=len(fields):
            raise ValueError("Fila de seguimiento incompleta")
        r = dict(zip(fields,row))
        team = team_code(r["TEAM_ABBREVIATION"])
        if (type(r["PLAYER_ID"]) is not int or r["PLAYER_ID"] <= 0 or TEAMS.get(team)!=r["TEAM_ID"]
                or type(r["GP"]) is not int or r["GP"]!=1):
            raise ValueError("La respuesta no identifica un partido por jugador")
        minutes, known, chances = r["MIN"],r[plain],r[tracking]
        name = name_key(r["PLAYER_NAME"])
        if (not name or type(minutes) not in {int,float} or not math.isfinite(minutes) or not 0<=minutes<=100
                or any(type(v) is not int or not 0<=v<=200 for v in (known,chances))):
            continue
        key = team+"|"+name
        rows[key] = [r["PLAYER_ID"],minutes,known,chances] if key not in rows else None
    return rows

def validate(context,players):
    if (context.get("sport")!="NBA" or players.get("schema_version")!=1
            or players.get("date")!=context.get("date") or
            set(players["games"])!={g["id"] for g in context["games"]}):
        raise ValueError("El historial de jugadores todavía no coincide con la jornada")
    season = context["season"]["label"]
    if not re.fullmatch(r"20\d{2}-\d{2}",season):
        raise ValueError("Temporada NBA inválida")
    for g in context["games"]:
        target=players["games"][g["id"]]
        if target["cutoff"]!=g["startTimeUTC"] or any(target["teams"][side]["team_id"]!=g[side+"Team"]["id"] for side in ("away","home")):
            raise ValueError("La identidad del encuentro de jugadores no coincide")
    return season

def build(context,players,request=fetch,cache=None,clock=lambda:datetime.now(timezone.utc),warn=print,history=None):
    season = validate(context,players)
    target_date = date.fromisoformat(context["date"])
    if history is None:
        _, history = collect_history(context,fetch_espn)
    offsets = {k:players["fields"].index(k)+3 for k in ("ast","reb")}
    identity = {}
    tasks, days = set(), {}
    for game in context["games"]:
        phase = PHASES.get(game["season_type"])
        if phase is None:
            continue
        for side in ("away","home"):
            t = players["games"][game["id"]]["teams"][side]
            team = team_code(game[side+"Team"]["abbrev"])
            target = instant(game["startTimeUTC"])
            for prior_id,_,opponent,home in t["games"]:
                prior = history.get(prior_id)
                own_side,opp_side = ("homeTeam","awayTeam") if home else ("awayTeam","homeTeam")
                if (not prior or prior["status"]!="final" or not prior["time_valid"] or prior["season_type"]!=game["season_type"]
                        or prior[own_side]["id"]!=t["team_id"] or prior[opp_side]["abbrev"]!=opponent):
                    continue
                start = instant(prior["startTimeUTC"])
                day = start.astimezone(EASTERN).date().isoformat()
                # A date-only feed cannot exclude games played later on the same Eastern date.
                if start>=target or day>=target.astimezone(EASTERN).date().isoformat() or team not in TEAMS:
                    continue
                days[(game["id"],side,prior_id)] = day
                identity.setdefault((phase,team,day),set()).add(prior_id)
                tasks.update((phase,day,kind) for kind in KINDS)
    def collect(job):
        phase,day,kind=job
        p=query(day,season,phase,kind)
        fn=cache/f"{season}-{phase.replace(' ','_')}-{day}-{kind}-v1.json" if cache else None
        try:
            if fn and fn.exists():
                old=json.loads(fn.read_text())
                # Refresh recent records to allow provider corrections and fill delayed coverage.
                age = clock().timestamp()-fn.stat().st_mtime
                if age < (1800 if (target_date-date.fromisoformat(day)).days<=2 else 604800):
                    return job,parse(old,p,kind)
        except (OSError,KeyError,ValueError,TypeError):
            pass
        try:
            data=request(p)
            rows=parse(data,p,kind)
            if fn: write(fn,data)
            return job,rows
        except (KeyError,ValueError,OSError,TypeError) as exc:
            warn(f"{day} · {kind}: {exc}")
            return job,{}
    with ThreadPoolExecutor(max_workers=4) as pool:
        catalog=dict(pool.map(collect,sorted(tasks,reverse=True)))
    report={}
    totals=Counter()
    for g in context["games"]:
        gid=g["id"]
        entry=report[gid]={"cutoff":g["startTimeUTC"],"teams":{}}
        phase=PHASES.get(g["season_type"])
        for side in ("away","home"):
            t=players["games"][gid]["teams"][side]
            team=team_code(g[side+"Team"]["abbrev"])
            lifted=entry["teams"][side]={"team_id":t["team_id"],"players":{}}
            for player in t["players"]:
                key=team+"|"+name_key(player["name"])
                observations={}
                for row in player["rows"]:
                    prior_id=t["games"][row[0]][0]
                    day=days.get((gid,side,prior_id))
                    totals["appearances"]+=1
                    if len(identity.get((phase,team,day),()))!=1:
                        continue
                    pair=[]
                    for kind,stat in (("Passing","ast"),("Rebounding","reb")):
                        found=catalog.get((phase,day,kind),{}).get(key)
                        valid=found and abs(found[1]-row[1]/60)<=1 and found[2]==row[offsets[stat]]
                        pair.append([found[0],found[3]] if valid else None)
                    if all(pair) and pair[0][0]!=pair[1][0]:
                        continue
                    if any(pair):
                        observations[prior_id]=[value[1] if value is not None else None for value in pair]
                        totals["passing"]+=pair[0] is not None
                        totals["rebounding"]+=pair[1] is not None
                if observations:
                    lifted["players"][player["id"]]=observations
    return {"schema_version":1,"date":context["date"],"source":"NBA Stats · Seguimiento",
            "updated_at":clock().isoformat(),"coverage":dict(totals),"games":report}

def write(path,obj):
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=None
    try:
        with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=path.parent,delete=False) as f:
            temp=Path(f.name)
            json.dump(obj,f,ensure_ascii=False,separators=(",",":"),allow_nan=False)
            f.write("\n")
        temp.replace(path)
    finally:
        if temp is not None:temp.unlink(missing_ok=True)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--data",type=Path,default=ROOT/"data"/"nba")
    p.add_argument("--cache",type=Path,default=ROOT/".nba-player-tracking-cache")
    a=p.parse_args()
    context,players=(json.loads((a.data/f).read_text()) for f in ("context.json","players.json"))
    r=build(context,players,cache=a.cache)
    c=r["coverage"]
    if not c.get("passing") or not c.get("rebounding"):
        raise SystemExit("Sin cobertura comprobada de ambas métricas: se conserva el archivo anterior.")
    out=a.data/"player_tracking.json"
    if out.exists():
        prior=json.loads(out.read_text())
        if prior.get("date")==r["date"]:
            # Reject a drop caused by a temporary provider failure instead of erasing verified samples.
            if any(c.get(k,0)<prior.get("coverage",{}).get(k,0) for k in ("passing","rebounding")):
                raise SystemExit("Cobertura menor que la publicada: se conserva el archivo anterior.")
    write(out,r)
    print(r["date"],c)

if __name__=="__main__":main()
