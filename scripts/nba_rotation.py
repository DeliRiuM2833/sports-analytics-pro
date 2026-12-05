"""Observed NBA minutes and first recorded reserve entries; never a forecast."""
from collections import Counter
from datetime import datetime, timezone
import re
import unicodedata

from nba_context import instant
from nba_performance import collect_boxes, parse_box

WINDOWS = {"season": None, "ten": 10, "five": 5}


def seconds(value):
    value = str(value)
    if re.fullmatch(r"[0-9]{1,2}", value):
        return 60 * int(value), 30
    if re.fullmatch(r"[0-9]{1,2}:[0-5][0-9]", value):
        minute, second = map(int, value.split(":"))
        return 60 * minute + second, 0
    raise ValueError("Minutos de jugador inválidos")


def clock_seconds(value):
    if ":" in value:
        return seconds(value)[0]
    if re.fullmatch(r"[0-5]?[0-9](?:\.[0-9])?", value):
        return float(value)
    raise ValueError("Reloj inválido")


def first_reserves(plays, tid, roster):
    """First Q1 substitution clock for this team, ties count together."""
    try:
        subs = [(clock_seconds(p["clock"]["displayValue"]), p) for p in plays
                if p.get("type", {}).get("id") == "584"
                and p.get("period", {}).get("number") == 1
                and str(p.get("team", {}).get("id")) == tid]
        if not subs:
            return None
        clock = max(t for t, _ in subs)
        if not 0 <= clock < 720:
            return None
        incoming, outgoing = set(), set()
        for t, p in subs:
            if t != clock:
                continue
            a, b = (str(x["athlete"]["id"]) for x in p["participants"])
            if (a in incoming or b in outgoing or roster[a]["starter"]
                    or not roster[b]["starter"] or roster[a]["seconds"] is None):
                return None
            incoming.add(a)
            outgoing.add(b)
        return sorted(incoming)
    except (KeyError, ValueError, TypeError, AttributeError):
        return None


def parse_rotation(raw, expected):
    checked = parse_box(raw, expected)
    groups = raw["boxscore"]["players"]
    if len(groups) != 2 or {str(t["team"]["id"]) for t in groups} != set(checked["teams"]):
        raise ValueError("Box de jugadores no coincide")
    teams = {}
    duration = checked["minutes"] * 60
    for group in groups:
        tid = str(group["team"]["id"])
        stat, = [s for s in group["statistics"] if "minutes" in s.get("keys", [])]
        index = stat["keys"].index("minutes")
        roster, tolerance = {}, 0
        for row in stat["athletes"]:
            person = row["athlete"]
            pid, name = str(person["id"]), person["displayName"].strip()
            starter, dnp = row["starter"], row["didNotPlay"]
            if (pid in roster or not pid.isdigit() or not name or type(starter) is not bool
                    or type(dnp) is not bool or (starter and dnp)):
                raise ValueError("Plantilla ambigua")
            if not dnp and len(row.get("stats", [])) <= index:
                raise ValueError("Faltan minutos de un jugador")
            mins, error = (None, 0) if dnp else seconds(row["stats"][index])
            if mins is not None and mins > duration:
                raise ValueError("Minutos superiores a duración del partido")
            roster[pid] = {"name": name, "seconds": mins, "starter": starter}
            tolerance += error
        total = sum(p["seconds"] or 0 for p in roster.values())
        if sum(p["starter"] for p in roster.values()) != 5 or abs(total - 5 * duration) > tolerance:
            raise ValueError("Minutos colectivos no concilian con la duración")
        teams[tid] = {"players": roster, "first": first_reserves(raw.get("plays", []), tid, roster)}
    return teams


def name_key(value):
    norm = unicodedata.normalize("NFKD", value.casefold())
    return "".join(c for c in norm if c.isalnum())


def reported_name(value):
    last, sep, first = value.partition(",")
    return f"{first.strip()} {last.strip()}" if sep else value


def average(players):
    return round(sum(p["seconds"] for p in players) / (60 * len(players)), 1) if players else None


def window(matches, rosters, team, official):
    # Preserve the exact team-game window, even when a box score is missing.
    games = [rosters[g["id"]][team] if rosters.get(g["id"]) else None for g in matches]
    known = [g for g in games if g is not None]
    appearances, names = {}, {}
    starts, bench, first = Counter(), Counter(), Counter()
    first_sample = 0
    for g in known:
        if g["first"] is not None:
            first.update(g["first"])
            first_sample += 1
        for pid, p in g["players"].items():
            names.setdefault(pid, p["name"])
            if p["seconds"] is not None:
                appearances.setdefault(pid, []).append(p)
                (starts if p["starter"] else bench)[pid] += 1
    rows = [{"id": pid, "name": names[pid], "played": len(p), "starts": starts[pid],
             "bench": bench[pid], "minutes": average(p), "first": first[pid]}
            for pid, p in appearances.items()]
    rows.sort(key=lambda p: (-p["minutes"], -p["played"], p["name"]))
    comparisons = []
    outs = [(reported_name(e["player"]), {name_key(e["player"]), name_key(reported_name(e["player"]))})
            for e in (official or {}).get("players", []) if e.get("status") == "Out"]
    out_keys = set().union(*(keys for _, keys in outs))
    for reported, keys in outs:
        ids = [pid for pid, name in names.items() if name_key(name) in keys]
        if len(ids) != 1:
            comparisons.append({"name": reported, "matched": False, "present": 0, "absent": 0, "players": []})
            continue
        pid = ids[0]
        observed = [i for i, g in enumerate(known) if pid in g["players"]]
        present, absent = [], []
        for i, g in enumerate(known):
            p = g["players"].get(pid)
            if p is not None and p["seconds"] is not None:
                present.append(g["players"])
            elif p is not None or (observed and min(observed) < i < max(observed)):
                # Omitted within observed tenure; don't assume availability before joining or after departure.
                absent.append(g["players"])
        gains = []
        for candidate in rows:
            other = candidate["id"]
            if name_key(candidate["name"]) in out_keys or not candidate["bench"]:
                continue
            samples = [[p[other] for p in group if other in p and p[other]["seconds"] is not None]
                       for group in (present, absent)]
            if min(map(len, samples)) < 3:
                continue
            before, after = map(average, samples)
            delta = round(after - before, 1)
            if delta > 0:
                gains.append({"name": candidate["name"], "present": len(samples[0]), "absent": len(samples[1]),
                              "with_minutes": before, "without_minutes": after, "difference": delta})
        gains.sort(key=lambda p: (-p["difference"], -p["absent"], p["name"]))
        comparisons.append({"name": names[pid], "matched": True, "present": len(present), "absent": len(absent),
                            "players": gains[:5]})
    return {"expected": len(matches), "verified": len(known), "first_sample": first_sample,
            "players": rows, "absences": comparisons,
            "official_known": (official or {}).get("state") in {"clear", "reported"}}


def build(context, fetch, read_cache=lambda g: None, write_cache=lambda g,b: None):
    histories, rosters = collect_boxes(context, fetch, read_cache, write_cache, parse_rotation)
    output = {}
    for game in context["games"]:
        gid = game["id"]
        row = output[gid] = {"cutoff": game["startTimeUTC"], "teams": {}}
        for side in ("away", "home"):
            team = game[side + "Team"]["id"]
            ctx = context["contexts"][gid][side]
            history = histories[(team, game["season_type"])]
            windows = None
            if history is not None:
                past = sorted((g for g in history if g["status"] == "final" and g["time_valid"]
                               and g["season_type"] == game["season_type"] and g["id"] != gid
                               and instant(g["startTimeUTC"]) < instant(game["startTimeUTC"])),
                              key=lambda g: (instant(g["startTimeUTC"]), g["id"]), reverse=True)
                if len(past) == ctx["windows"]["season"]["n"]:
                    windows = {label: window(past[:size], rosters, team, ctx.get("official_availability"))
                               for label, size in WINDOWS.items()}
            row["teams"][side] = {"team_id": team, "windows": windows}
    return {"schema_version": 1, "date": context["date"], "source": "ESPN",
            "updated_at": datetime.now(timezone.utc).isoformat(), "games": output,
            "coverage": {"expected": len(rosters), "verified": sum(b is not None for b in rosters.values())}}
