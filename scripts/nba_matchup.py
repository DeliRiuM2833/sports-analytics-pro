"""Pregame NBA shot-location comparisons. No inferred play types or predictions."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import math

from nba_context import instant
from nba_lineups import ET, NBA_GAMES, SIDES, abbr, fetch as fetch_nba, nba_match, nba_schedule, next_data
from nba_performance import collect_history

ZONES = ("rim", "paint", "mid", "corner", "arc", "unknown")
WINDOWS = {"season": None, "ten": 10, "five": 5}
STATS = ("fieldGoalsMade", "fieldGoalsAttempted", "threePointersMade", "threePointersAttempted")
INPUT_ERRORS = (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError)


def zone(play):
    """Apply court geometry to legacy coordinates (tenths of a foot from basket)."""
    x, y = play.get("xLegacy"), play.get("yLegacy")
    v, distance = play["shotValue"], play.get("shotDistance")
    if (type(x) is not int or type(y) is not int or type(distance) is not int
            or not (-250 <= x <= 250 and -53 <= y <= 888)
            or abs(math.hypot(x, y)/10-distance)>1.5):
        return "unknown"
    if x == y == 0 and not (
        v == 2 and is_at_rim_label(play.get("subType", ""))
    ):
        return "unknown"
    if v == 3:
        return "corner" if abs(x) >= 220 and y <= 90 else "arc"
    if abs(x)<=40 and (y<=0 or x*x+y*y<=1600):
        return "rim"
    return "paint" if abs(x)<=80 and y<=138 else "mid"


def is_at_rim_label(label):
    return isinstance(label,str) and any(s in label.lower() for s in ("layup","dunk","tip"))


def parse_page(page, expected, nba_id):
    game, pbp = page["game"], page["playByPlay"]
    if (str(game["gameId"])!=nba_id or str(pbp["gameId"])!=nba_id or game["gameStatus"]!=3
            or instant(game["gameTimeUTC"])!=instant(expected["startTimeUTC"])):
        raise ValueError("No es el partido final esperado")
    by_id={}
    output={}
    for side in SIDES:
        team=game[side+"Team"]
        original=expected[side+"Team"]
        if abbr(team["teamTricode"])!=abbr(original["abbrev"]) or int(team["score"])!=int(original["score"]):
            raise ValueError("No coinciden equipo o marcador")
        tid=team["teamId"]
        if tid in by_id:
            raise ValueError("Equipo NBA duplicado")
        by_id[tid]=(side,team["statistics"])
        output[side]={"zones":{k:[0,0] for k in ZONES}}
    totals={tid:[0,0,0,0] for tid in by_id}
    seen=set()
    for play in pbp["actions"]:
        if play.get("isFieldGoal")!=1:
            continue
        tid, aid, result, value=(play[k] for k in ("teamId","actionId","shotResult","shotValue"))
        if tid not in by_id or aid in seen or result not in ("Made","Missed") or value not in (2,3):
            raise ValueError("Tiro no verificable")
        seen.add(aid)
        made=int(result=="Made")
        for i,n in enumerate((made,1,made*int(value==3),int(value==3))):
            totals[tid][i]+=n
        shot=output[by_id[tid][0]]["zones"][zone(play)]
        shot[0]+=made
        shot[1]+=1
    for tid, (side,stats) in by_id.items():
        count=totals[tid]
        if not count[1] or count!=[stats[k] for k in STATS]:
            raise ValueError("Los tiros no cuadran con el box score")
        output[side]["attempts"]=count[1]
        chart=game.get("postgameCharts") or {}
        chart_side=chart.get(side+"Team") or {}
        observed=chart_side.get("statistics") or {}
        fast=observed.get("pointsFastBreak")
        output[side]["fast_break"]=fast if (
            chart_side.get("teamId")==tid and observed.get("points")==game[side+"Team"]["score"]
            and type(fast) is int and 0<=fast<=observed["points"]
        ) else None
    return output


def summarize(matches, boxes, team_id):
    result={"expected":len(matches),"verified":0}
    for label in ("for","against"):
        result[label]={"attempts":0,"fast_break":[0,0],"zones":{k:[0,0] for k in ZONES}}
    for e in matches:
        box=boxes.get(e["id"])
        if not box:
            continue
        result["verified"]+=1
        side="away" if e["awayTeam"]["id"]==team_id else "home"
        other="home" if side=="away" else "away"
        for label,source in (("for",side),("against",other)):
            entry=result[label]
            entry["attempts"]+=box[source]["attempts"]
            fast=box[source].get("fast_break")
            if fast is not None:
                entry["fast_break"][0]+=fast
                entry["fast_break"][1]+=1
            for k, (m,a) in box[source]["zones"].items():
                entry["zones"][k][0]+=m
                entry["zones"][k][1]+=a
    return result


def build(context, fetch, nba=fetch_nba, read=lambda _: None, write=lambda g,b: None,
          warn=lambda g,e: None):
    histories,candidates=collect_history(context,fetch)
    boxes={g["id"]:read(g) for g in candidates.values()}
    pending=[g for g in candidates.values() if boxes[g["id"]] is None]
    def day(g): return instant(g["startTimeUTC"]).astimezone(ET).date().isoformat()
    def daily(d):
        try: return d,nba_schedule(nba(NBA_GAMES+d),d)
        except INPUT_ERRORS: return d,[]
    with ThreadPoolExecutor(max_workers=5) as pool:
        schedules=dict(pool.map(daily,sorted({day(g) for g in pending})))
    def one(g):
        try:
            match=nba_match(schedules[day(g)],g)
            gid=str(match["gameId"])
            row=parse_page(next_data(nba(f"https://www.nba.com/game/{gid}/play-by-play")),g,gid)
            write(g,row)
            return g["id"],row
        except INPUT_ERRORS as e:
            warn(g,e)
            return g["id"],None
    with ThreadPoolExecutor(max_workers=6) as pool:
        boxes.update(pool.map(one,pending))
    games={}
    for game in context["games"]:
        gid=game["id"]
        row=games[gid]={"cutoff":game["startTimeUTC"],"teams":{}}
        for side in SIDES:
            tid=game[side+"Team"]["id"]
            team=row["teams"][side]={"team_id":tid,"windows":None}
            history=histories[(tid,game["season_type"])]
            if history is None:
                continue
            t=instant(game["startTimeUTC"])
            prev=sorted((e for e in history if e["id"]!=gid and e["status"]=="final"
                        and e["time_valid"] and e["season_type"]==game["season_type"]
                        and instant(e["startTimeUTC"])<t),
                        key=lambda e:(instant(e["startTimeUTC"]),e["id"]),reverse=True)
            if len(prev)==context["contexts"][gid][side]["windows"]["season"]["n"]:
                team["windows"]={k:summarize(prev[:n],boxes,tid) for k,n in WINDOWS.items()}
    return {"schema_version":1,"date":context["date"],"source":"NBA · Jugada por jugada",
            "updated_at":datetime.now(timezone.utc).isoformat(),"games":games,
            "coverage":{"expected":len(boxes),"verified":sum(v is not None for v in boxes.values())}}
