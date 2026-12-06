"""Observed player box scores. Windows use appearances for the selected team."""
from datetime import datetime, timezone
from nba_context import instant
from nba_performance import collect_boxes, parse_box, number
from nba_rotation import name_key, reported_name, seconds

FIELDS = ("pts","reb","ast","tov","stl","blk","oreb","dreb","pf",
          "fgm","fga","tpm","tpa","ftm","fta","usage_num","usage_den")
COUNTS = dict(zip(FIELDS, ("points","rebounds","assists","turnovers","steals",
                           "blocks","offensiveRebounds","defensiveRebounds","fouls")))
PAIRS = {"fg": "fieldGoalsMade-fieldGoalsAttempted",
         "tp": "threePointFieldGoalsMade-threePointFieldGoalsAttempted",
         "ft": "freeThrowsMade-freeThrowsAttempted"}
SCHEMA = 1


def statline(values):
    counts = {k: number(values[f]) for k, f in COUNTS.items()}
    for k, field in PAIRS.items():
        made, attempted = map(number, values[field].split("-"))
        if made is None or attempted is None or made > attempted:
            raise ValueError("Tiro individual inválido")
        counts.update({k+"m": made, k+"a": attempted})
    if (any(v is None for v in counts.values())
            or counts["pts"] != 2*counts["fgm"]+counts["tpm"]+counts["ftm"]
            or counts["tpm"] > counts["fgm"] or counts["tpa"] > counts["fga"]
            or counts["reb"] != counts["oreb"]+counts["dreb"]):
        raise ValueError("Estadística individual incoherente")
    return [counts[f] for f in FIELDS[:-2]]


def parse_players(raw, expected):
    checked = parse_box(raw, expected)
    groups = raw["boxscore"]["players"]
    tids = [str(t["team"]["id"]) for t in groups]
    if len(tids) != 2 or set(tids) != set(checked["teams"]):
        raise ValueError("Equipos de jugadores no coinciden")
    out = {}
    for tid, group in zip(tids, groups):
        stats, = [s for s in group["statistics"] if "minutes" in s.get("keys", [])]
        keys = stats["keys"]
        if len(set(keys)) != len(keys):
            raise ValueError("Campos estadísticos ambiguos")
        players, tolerance = {}, 0
        for row in stats["athletes"]:
            a = row["athlete"]
            pid, name = str(a["id"]), a["displayName"].strip()
            start, dnp = row["starter"], row["didNotPlay"]
            if (pid in players or not pid.isascii() or not pid.isdigit() or not name
                    or type(start) is not bool or type(dnp) is not bool or (start and dnp)):
                raise ValueError("Jugador individual ambiguo")
            position = (a.get("position") or {}).get("abbreviation", "")
            info = {"name": name, "pos": str(position)[:6], "play": None}
            players[pid] = info
            if dnp:
                continue
            vals = row["stats"]
            if len(keys) != len(vals):
                raise ValueError("Estadísticas de jugador incompletas")
            values = dict(zip(keys, vals))
            duration, error = seconds(values["minutes"])
            if duration > checked["minutes"]*60:
                raise ValueError("Minutos individuales imposibles")
            # A rounded zero is still an appearance if providers say the player participated.
            line = statline(values)
            tm = checked["teams"][tid]
            player_load = 100*(line[FIELDS.index("fga")]+line[FIELDS.index("tov")])+44*line[FIELDS.index("fta")]
            team_load = 100*(tm["fga"]+tm["tov"])+44*tm["fta"]
            info["play"] = [duration, int(start), *line, player_load*checked["minutes"]*60, team_load*duration]
            tolerance += error
        plays = [p["play"] for p in players.values() if p["play"] is not None]
        if (sum(p[1] for p in plays) != 5 or
                abs(sum(p[0] for p in plays)-checked["minutes"]*300) > tolerance):
            raise ValueError("Minutos o titulares individuales no concilian")
        for f, team_field in (("pts","points"),("fgm","fgm"),("fga","fga"),
                              ("tpm","threem"),("tpa","threea"),("ftm","ftm"),("fta","fta")):
            if sum(p[2+FIELDS.index(f)] for p in plays) != checked["teams"][tid][team_field]:
                raise ValueError("Producción individual no concilia con el equipo")
        out[tid] = players
    return out


def team_report(team, past, boxes, official):
    known = [(g, boxes[g["id"]][team]) for g in past if boxes.get(g["id"]) is not None]
    if not known:
        return {"expected":len(past), "verified":0, "games":[], "players":[]}
    # Team-specific history deliberately avoids silently mixing players across trades.
    # The latest verified roster is historical, not a confirmation for the next contest.
    roster = known[0][1]
    labels = {}
    official = official or {}
    for e in official.get("players", []):
        n = reported_name(e["player"])
        key = name_key(n)
        labels[key] = e["status"] if key not in labels else None
    history = []
    for g, data in reversed(known):
        opponent = g["homeTeam"] if g["awayTeam"]["id"] == team else g["awayTeam"]
        history.append([g["id"],g["date"],opponent["abbrev"],g["homeTeam"]["id"] == team])
    people = []
    for pid, player in roster.items():
        rows = [[i,*entry["play"]] for i, (_, data) in enumerate(reversed(known))
                if (entry:=data.get(pid)) and entry["play"] is not None]
        people.append({"id":pid, "name":player["name"], "pos":player["pos"],
                       "status":labels.get(name_key(player["name"])), "rows":rows})
    people.sort(key=lambda p:(not p["rows"], -sum(x[1] for x in p["rows"][-10:])/max(1,len(p["rows"][-10:])), p["name"]))
    return {"expected":len(past),"verified":len(known),"games":history,"players":people,
            "report_at": official.get("published_at")}


def build(context, fetch, read_cache=lambda g: None, write_cache=lambda g,b: None):
    histories, boxes = collect_boxes(context, fetch, read_cache, write_cache, parse_players)
    output = {}
    for game in context["games"]:
        gid = game["id"]
        cutoff = instant(game["startTimeUTC"])
        obj = output[gid] = {"cutoff": game["startTimeUTC"], "teams": {}}
        for side in ("away","home"):
            tid = game[side+"Team"]["id"]
            ctx = context["contexts"][gid][side]
            hist = histories[(tid,game["season_type"])]
            past = sorted((g for g in hist or [] if g["id"] != gid
                           and g["status"] == "final" and g["time_valid"]
                           and g["season_type"] == game["season_type"]
                           and instant(g["startTimeUTC"]) < cutoff),
                          key=lambda g:(instant(g["startTimeUTC"]),g["id"]), reverse=True)
            expected = ctx["windows"]["season"]["n"]
            report = (team_report(tid,past,boxes,ctx.get("official_availability"))
                      if hist is not None and len(past) == expected else
                      {"expected":expected,"verified":0,"games":[],"players":[]})
            obj["teams"][side] = {"team_id":tid,**report}
    return {"schema_version":SCHEMA,"date":context["date"],"source":"ESPN · Box scores finales",
            "updated_at":datetime.now(timezone.utc).isoformat(),"fields":FIELDS,"games":output,
            "coverage":{"expected":len(boxes),"verified":sum(b is not None for b in boxes.values())}}
