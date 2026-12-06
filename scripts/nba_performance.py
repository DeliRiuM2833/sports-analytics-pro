"""Observed team performance from completed ESPN box scores. No forecast."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from urllib.parse import urlencode

from nba_context import instant, normalize_event, number, pending_opponent
from update_nba_context import BASE

SOURCE = "https://www.espn.com/nba/scoreboard"
PAIRS = {
    "fg": "fieldGoalsMade-fieldGoalsAttempted",
    "three": "threePointFieldGoalsMade-threePointFieldGoalsAttempted",
    "ft": "freeThrowsMade-freeThrowsAttempted",
}
COUNTS = {"oreb": "offensiveRebounds", "dreb": "defensiveRebounds", "tov": "totalTurnovers"}


def parse_box(raw, expected):
    header = raw["header"]["competitions"]
    if len(header) != 1:
        raise ValueError("Competición ambigua")
    c = header[0]
    if (str(c["id"]) != expected["id"] or instant(c["date"]) != instant(expected["startTimeUTC"])
            or not c["status"]["type"].get("completed")):
        raise ValueError("El box score no corresponde a un resultado final")
    teams = {str(q["team"]["id"]): q for q in c["competitors"]}
    box = {str(q["team"]["id"]): q for q in raw["boxscore"]["teams"]}
    expected_ids = {expected[k]["id"] for k in ("awayTeam", "homeTeam")}
    if len(c["competitors"]) != 2 or len(raw["boxscore"]["teams"]) != 2 or set(teams) != expected_ids or set(box) != expected_ids:
        raise ValueError("Equipos del box score no coinciden")
    out = {}
    periods = set()
    for k in ("awayTeam", "homeTeam"):
        identity = expected[k]
        tid = identity["id"]
        h = teams[tid]
        points = number(h["score"])
        if h["homeAway"] != k[:-4] or points != identity["score"]:
            raise ValueError("Marcador o sede no coincide con el calendario")
        periods.add(len(h.get("linescores", ())))
        stats = {s["name"]: s["displayValue"] for s in box[tid]["statistics"]}
        values = {"points": points}
        for key, field in PAIRS.items():
            made, attempted = map(number, stats[field].split("-"))
            if made is None or attempted is None or made > attempted:
                raise ValueError("Volumen de tiro inválido")
            values[key + "m"], values[key + "a"] = made, attempted
        values.update({k: number(stats[f]) for k, f in COUNTS.items()})
        if (any(v is None for v in values.values()) or values["threem"] > values["fgm"]
                or values["threea"] > values["fga"] or 2*values["fgm"]+values["threem"]+values["ftm"] != points
                or values["fga"] - values["oreb"] + values["tov"] <= 0):
            raise ValueError("Totales del box score inconsistentes")
        out[tid] = values
    if len(periods) != 1 or min(periods) < 4:
        raise ValueError("Duración del partido sin verificar")
    return {"minutes": 48+5*(periods.pop()-4), "teams": out}


def metrics(pairs):
    if not pairs:
        return None
    n = len(pairs)
    f, a = ({key: sum(row[i][key] for row in pairs) for key in pairs[0][i]} for i in (0, 1))
    def poss(v):
        return v["fga"] + .44*v["fta"] - v["oreb"] + v["tov"]
    possessions = (poss(f)+poss(a))/2
    minutes = sum(row[2] for row in pairs)
    def rate(x,y):
        return round(x/y, 4) if y else None
    out = {"ortg": rate(100*f["points"], possessions), "drtg": rate(100*a["points"], possessions),
           "net": rate(100*(f["points"]-a["points"]), possessions), "pace": rate(48*possessions, minutes),
           "possessions": round(possessions, 2)}
    for prefix, side, opponent in (("",f,a),("opp_",a,f)):
        out.update({prefix+k: rate(side[k], n) for k in ("points", "fgm","fga","threem","threea","ftm","fta")})
        out.update({prefix+"efg": rate(side["fgm"]+.5*side["threem"], side["fga"]),
                    prefix+"ts": rate(side["points"], 2*(side["fga"]+.44*side["fta"])),
                    prefix+"ftr": rate(side["fta"], side["fga"]),
                    prefix+"tov": rate(side["tov"], possessions),
                    prefix+"orb": rate(side["oreb"], side["oreb"]+opponent["dreb"]),
                    prefix+"drb": rate(side["dreb"], side["dreb"]+opponent["oreb"])})
    return out


def make_windows(target, team, history, boxes):
    team_id = target[team+"Team"]["id"]
    venue_key = team+"Team"
    time = instant(target["startTimeUTC"])
    previous = sorted((g for g in history if g["status"]=="final" and g.get("time_valid", True)
                       and g["season_type"]==target["season_type"] and instant(g["startTimeUTC"])<time
                       and g["id"]!=target["id"]), key=lambda g:(instant(g["startTimeUTC"]),g["id"]), reverse=True)
    out = {}
    for location, matches in (("all",previous),("split",[g for g in previous if not g["neutral"] and g[venue_key]["id"]==team_id])):
        out[location] = {}
        for label,count in (("season",None),("ten",10),("five",5)):
            window=matches[:count]
            picks=[]
            for g in window:
                b=boxes.get(g["id"])
                if b is None:
                    continue
                opp=next(x for x in b["teams"] if x!=team_id)
                picks.append((b["teams"][team_id],b["teams"][opp],b["minutes"]))
            out[location][label] = {"expected":len(window), "verified":len(picks),
                                     "stats":metrics(picks) if len(picks)==len(window) else None}
    return out


def collect_history(context, fetch):
    """Identify the pregame final-game universe once per slate."""
    target_games=context["games"]
    season=context["season"]["year"]
    team_types=sorted({(g[s+"Team"]["id"],g["season_type"]) for g in target_games for s in ("away","home")})
    def history(key):
        team,phase=key
        try:
            payload=fetch(f"{BASE}/teams/{team}/schedule?"+urlencode({"season":season,"seasontype":phase}))
            if (payload["season"]["year"] != season or int(payload["season"]["type"]) != phase
                    or str(payload["team"]["id"])!=team or not payload["events"]):
                raise ValueError("Calendario incompleto")
            results={}
            for row in payload["events"]:
                if pending_opponent(row):
                    continue
                event=normalize_event(row,phase)
                if team not in (event["awayTeam"]["id"],event["homeTeam"]["id"]) or event["id"] in results:
                    raise ValueError("Calendario ambiguo")
                results[event["id"]]=event
            return key,list(results.values())
        except (KeyError,ValueError,TypeError,OSError):
            return key,None
    with ThreadPoolExecutor(max_workers=4) as pool:
        histories=dict(pool.map(history,team_types))
    candidates={}
    for g in target_games:
        for side in ("away","home"):
            for e in histories[(g[side+"Team"]["id"],g["season_type"])] or []:
                if (e["id"]!=g["id"] and e["status"]=="final" and e["time_valid"]
                        and e["season_type"]==g["season_type"] and instant(e["startTimeUTC"]) < instant(g["startTimeUTC"])):
                    candidates[e["id"]]=e
    return histories, candidates


def collect_boxes(context, fetch, read_cache, write_cache, parser):
    histories, candidates = collect_history(context, fetch)
    def box(g):
        try:
            cached=read_cache(g)
            if cached is None:
                cached=parser(fetch(f"{BASE}/summary?event={g['id']}"),g)
                write_cache(g,cached)
            return g["id"],cached
        except (KeyError, ValueError, TypeError, OSError):
            return g["id"],None
    with ThreadPoolExecutor(max_workers=6) as pool:
        boxes=dict(pool.map(box,candidates.values()))
    return histories, boxes


def build(context, fetch, read_cache=lambda g:None, write_cache=lambda g,b:None):
    histories, boxes = collect_boxes(context, fetch, read_cache, write_cache, parse_box)
    result={}
    for g in context["games"]:
        row={"cutoff":g["startTimeUTC"],"teams":{}}
        for side in ("away","home"):
            tid=g[side+"Team"]["id"]
            h=histories[(tid,g["season_type"])]
            # Independent coverage check against the already-verified context fixture.
            expected=context["contexts"][g["id"]][side]["windows"]["season"]["n"]
            windows=make_windows(g,side,h,boxes) if h is not None else None
            checked=windows is not None and windows["all"]["season"]["expected"]==expected
            row["teams"][side]={"team_id":tid,"windows":windows if checked else None}
        result[g["id"]]=row
    verified=sum(b is not None for b in boxes.values())
    return {"schema_version":1,"source":"ESPN","source_url":SOURCE,"date":context["date"],
            "updated_at":datetime.now(timezone.utc).isoformat(),"games":result,
            "coverage":{"expected":len(boxes),"verified":verified},
            "method":"Posesiones estimadas: promedio de ambos equipos de FGA + 0,44×FTA − OREB + TOV. Pace por 48 min. No son los ratings oficiales NBA."}
