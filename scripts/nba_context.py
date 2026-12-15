"""NBA context calculations. No odds, efficiency model or injury inference."""
from collections import defaultdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

CARACAS = ZoneInfo("America/Caracas")
# Venue-city lookup, not a team's home zone: neutral/overseas games use their venue.
CITY_ZONES = {
    **dict.fromkeys(("Atlanta", "Boston", "Brooklyn", "Charlotte", "Cleveland",
                    "Detroit", "Miami", "New York", "Orlando", "Philadelphia",
                    "Washington", "Washington, D.C."), "America/New_York"),
    **dict.fromkeys(("Chicago", "Dallas", "Houston", "Memphis", "Milwaukee",
                    "Minneapolis", "New Orleans", "Oklahoma City", "San Antonio"),
                   "America/Chicago"),
    **dict.fromkeys(("Los Angeles", "Inglewood", "Sacramento", "San Francisco",
                    "Oakland", "Portland", "Las Vegas", "Seattle", "San Diego"),
                   "America/Los_Angeles"),
    "Indianapolis": "America/Indiana/Indianapolis", "Toronto": "America/Toronto",
    "Denver": "America/Denver", "Salt Lake City": "America/Denver",
    "Phoenix": "America/Phoenix", "Tempe": "America/Phoenix",
    "Mexico City": "America/Mexico_City", "Honolulu": "Pacific/Honolulu",
    "Vancouver": "America/Vancouver", "Montreal": "America/Toronto",
    "London": "Europe/London", "Paris": "Europe/Paris", "Berlin": "Europe/Berlin",
    "Madrid": "Europe/Madrid", "Abu Dhabi": "Asia/Dubai",
}


def instant(value):
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise ValueError("Fecha NBA sin zona horaria")
    return result


def number(value):
    if isinstance(value, dict):
        value = value.get("value", value.get("displayValue"))
    if value in (None, "") or isinstance(value, bool):
        return None
    try:
        result = float(value)
        return int(result) if result.is_integer() and result >= 0 else None
    except (ValueError, TypeError, OverflowError):
        return None


def pending_opponent(event):
    """An explicit ESPN TBD placeholder is not a usable matchup or workload game."""
    comps=event.get("competitions",[])
    if len(comps)!=1:
        return False
    comp=comps[0]
    status=(comp.get("status") or event.get("status") or {}).get("type",{})
    if status.get("name")!="STATUS_SCHEDULED" or status.get("state")!="pre" or status.get("completed") is not False:
        return False
    entries=comp.get("competitors",[])
    if len(entries)!=2 or {row.get("homeAway") for row in entries}!={"away","home"}:
        return False
    teams=[row.get("team",{}) for row in entries]
    return bool(all(str(t.get("id","")).isdigit() or
                    str(t.get("id",""))=="-1" and t.get("abbreviation")=="TBD"
                    for t in teams)
                and any(str(t.get("id",""))=="-1" for t in teams))


def normalize_event(event, default_type=2):
    comps = event.get("competitions", [])
    if len(comps) != 1:
        raise ValueError("Competición NBA ausente o ambigua")
    c = comps[0]
    status = (c.get("status") or event.get("status") or {}).get("type", {})
    name = status.get("name", "")
    state = ("postponed" if name in ("STATUS_POSTPONED", "STATUS_DELAYED") else
             "cancelled" if name in ("STATUS_CANCELED", "STATUS_CANCELLED") else
             "final" if status.get("completed") is True else
             "live" if status.get("state") == "in" else "scheduled")
    teams = {}
    for entry in c.get("competitors", []):
        t = entry.get("team", {})
        side = entry.get("homeAway")
        if side not in ("home", "away") or not str(t.get("id", "")).isdigit():
            raise ValueError("Equipo o condición NBA inválidos")
        logos = t.get("logos", [])
        teams[side + "Team"] = {
            "id": str(t["id"]), "name": t.get("shortDisplayName") or t.get("name") or t.get("displayName"),
            "location": t.get("location", ""), "abbrev": t.get("abbreviation", ""),
            "logo": t.get("logo") or (logos[0].get("href") if logos else None),
            "score": number(entry.get("score")),
        }
    if set(teams) != {"homeTeam", "awayTeam"} or teams["homeTeam"]["id"] == teams["awayTeam"]["id"]:
        raise ValueError("Rivales NBA inválidos")
    game_id = str(event.get("id", ""))
    start = event.get("date") or c.get("date")
    if not game_id.isdigit():
        raise ValueError("Identificador NBA inválido")
    instant(start)
    if state == "final" and any(t["score"] is None for t in teams.values()):
        raise ValueError("Partido final sin resultado completo")
    if state == "final" and teams["homeTeam"]["score"] == teams["awayTeam"]["score"]:
        raise ValueError("Partido NBA final empatado")
    venue = c.get("venue", {})
    address = venue.get("address", {})
    phase = event.get("season", {}).get("type") or event.get("seasonType", {}).get("type") or default_type
    return {
        "id": game_id, "startTimeUTC": start,
        "date": instant(start).astimezone(CARACAS).date().isoformat(),
        "status": state, "status_detail": status.get("shortDetail", ""),
        "season_type": int(phase), "time_valid": event.get("timeValid", c.get("timeValid", True)) is not False,
        "neutral": c.get("neutralSite") is True,
        "venue": {"name": venue.get("fullName"), "city": address.get("city"),
                  "state": address.get("state"), "country": address.get("country")},
        **teams,
    }


def side_of(game, team_id):
    return "homeTeam" if game["homeTeam"]["id"] == team_id else "awayTeam"


def has_team(game, team_id):
    return team_id in (game["homeTeam"]["id"], game["awayTeam"]["id"])


def won(game, team_id):
    side = side_of(game, team_id)
    other = "awayTeam" if side == "homeTeam" else "homeTeam"
    return game[side]["score"] > game[other]["score"]


def annotate_opponents(games):
    """Record at each tipoff, never today's postgame standings as historical input."""
    records = defaultdict(lambda: {"wins": 0, "losses": 0})
    before = {}
    for game in sorted(games, key=lambda g: (instant(g["startTimeUTC"]), g["id"])):
        phase = game["season_type"]
        a, h = game["awayTeam"]["id"], game["homeTeam"]["id"]
        before[game["id"]] = {a: dict(records[(phase, h)]), h: dict(records[(phase, a)])}
        if game["status"] == "final":
            for t in (a, h):
                records[(phase, t)]["wins" if won(game, t) else "losses"] += 1
    return before


def window_stats(games, team_id, opponent_before, requested=None):
    selected = games[-requested:] if requested else games
    def record(items):
        w = sum(won(g, team_id) for g in items)
        return {"wins": w, "losses": len(items) - w, "n": len(items)}
    out = record(selected)
    out.update({"requested": requested, "win_pct": out["wins"] / out["n"] if out["n"] else None,
                "home": record([g for g in selected if side_of(g, team_id) == "homeTeam"]),
                "away": record([g for g in selected if side_of(g, team_id) == "awayTeam"])})
    known = [opponent_before.get(g["id"], {}).get(team_id) for g in selected]
    out["opponents_known"] = sum(r is not None for r in known)
    out["opponents_positive"] = sum(r is not None and r["wins"] > r["losses"] for r in known)
    return out


def compact_game(game, team_id):
    side = side_of(game, team_id)
    other = "awayTeam" if side == "homeTeam" else "homeTeam"
    return {"id": game["id"], "date": game["date"], "startTimeUTC": game["startTimeUTC"],
            "opponent": game[other]["name"], "condition": "Local" if side == "homeTeam" else "Visitante",
            "neutral": game["neutral"], "status": game["status"], "venue": game["venue"],
            "result": ("V" if won(game, team_id) else "D") if game["status"] == "final" else None,
            "score_for": game[side]["score"], "score_against": game[other]["score"]}


def head_to_head(game, games):
    """Previous final meetings this season, from the downloaded calendars.

    Only the same competition phase as the analysed game counts, and only
    games finished before its tipoff: the target, future fixtures and
    unresolved games never enter the season series.
    """
    pair = {game["awayTeam"]["id"], game["homeTeam"]["id"]}
    cutoff = instant(game["startTimeUTC"])
    meetings = [g for g in games if g["id"] != game["id"]
                and g["season_type"] == game["season_type"]
                and {g["awayTeam"]["id"], g["homeTeam"]["id"]} == pair
                and g["status"] == "final" and instant(g["startTimeUTC"]) < cutoff]
    meetings.sort(key=lambda g: (instant(g["startTimeUTC"]), g["id"]))
    return [{"id": g["id"], "date": g["date"], "startTimeUTC": g["startTimeUTC"],
             "season_type": g["season_type"], "neutral": g["neutral"], "venue": g["venue"],
             "away": {"id": g["awayTeam"]["id"], "name": g["awayTeam"]["name"],
                      "score": g["awayTeam"]["score"]},
             "home": {"id": g["homeTeam"]["id"], "name": g["homeTeam"]["name"],
                      "score": g["homeTeam"]["score"]},
             "winner_id": g["awayTeam"]["id"] if g["awayTeam"]["score"] > g["homeTeam"]["score"]
                          else g["homeTeam"]["id"]}
            for g in meetings]


def team_context(game, team_id, games, opponent_before, standings, injuries):
    cutoff = instant(game["startTimeUTC"])
    # Use the current venue's civil day for all workload dates in this comparison.
    zone_name = CITY_ZONES.get(game["venue"].get("city"))
    zone = ZoneInfo(zone_name) if zone_name else CARACAS
    today = cutoff.astimezone(zone).date()
    past = sorted([g for g in games if has_team(g, team_id) and g["id"] != game["id"]
                   and g["status"] == "final" and instant(g["startTimeUTC"]) < cutoff],
                  key=lambda g: instant(g["startTimeUTC"]))
    unresolved = [g for g in games if has_team(g, team_id) and g["id"] != game["id"]
                  and g["status"] in ("scheduled", "live") and instant(g["startTimeUTC"]) < cutoff]
    dates = [instant(g["startTimeUTC"]).astimezone(zone).date() for g in past]
    def count(days):
        return sum(today - timedelta(days=days) <= d < today for d in dates)
    rest = max(0, (today - dates[-1]).days - 1) if dates else None
    previous = past[-1] if past else None
    future = sorted([g for g in games if has_team(g, team_id) and g["id"] != game["id"]
                     and g["status"] not in ("cancelled", "postponed")
                     and instant(g["startTimeUTC"]) > cutoff], key=lambda g: instant(g["startTimeUTC"]))
    form = [g for g in past if g["season_type"] == game["season_type"]]
    travel = {"from": previous["venue"].get("city") if previous else None,
              "to": game["venue"].get("city"), "timezone_change_hours": None,
              "previous_zone": None, "current_zone": zone_name, "estimated": True}
    if previous:
        previous_zone = CITY_ZONES.get(previous["venue"].get("city"))
        travel["previous_zone"] = previous_zone
        if previous_zone and zone_name:
            travel["timezone_change_hours"] = (cutoff.astimezone(zone).utcoffset()
                - cutoff.astimezone(ZoneInfo(previous_zone)).utcoffset()).total_seconds() / 3600
    workload = {"rest_days": rest, "back_to_back": rest == 0 if rest is not None else None,
                "previous_7": count(7), "previous_14": count(14),
                "games_in_4_including_today": count(3) + 1,
                "games_in_6_including_today": count(5) + 1,
                "three_in_four": count(3) + 1 >= 3, "four_in_six": count(5) + 1 >= 4,
                "calendar_zone": str(zone), "zone_estimated": zone_name is None,
                "unresolved_prior_games": len(unresolved)}
    if unresolved:
        # Unknown completion can change fatigue/rest; don't turn absence into zero.
        for key in ("rest_days", "back_to_back", "previous_7", "previous_14",
                    "games_in_4_including_today", "games_in_6_including_today", "three_in_four", "four_in_six"):
            workload[key] = None
    return {"team_id": team_id, "cutoff": game["startTimeUTC"], "workload": workload,
            "travel": travel, "previous": compact_game(previous, team_id) if previous else None,
            "next": compact_game(future[0], team_id) if future else None,
            "itinerary": [compact_game(g, team_id) for g in past[-5:] + [game] + future[:1]],
            "windows": {"season": window_stats(form, team_id, opponent_before),
                        "ten": window_stats(form, team_id, opponent_before, 10),
                        "five": window_stats(form, team_id, opponent_before, 5)},
            "last_five": [compact_game(g, team_id) for g in form[-5:]],
            "standing_current": standings.get(team_id), "availability": injuries.get(team_id)}


def parse_standings(payload, season):
    if payload.get("season", {}).get("year") != season:
        raise ValueError("Clasificación de otra temporada")
    result = {}
    for conf in payload.get("children", []):
        for entry in conf.get("standings", {}).get("entries", []):
            stats = {s.get("name"): s for s in entry.get("stats", [])}
            seed = stats.get("playoffSeed", {}).get("value")
            result[str(entry["team"]["id"])] = {
                "conference": "Este" if conf.get("abbreviation") == "East" else "Oeste",
                "position": number(seed), "wins": number(stats.get("wins", {}).get("value")),
                "losses": number(stats.get("losses", {}).get("value")),
                "games_behind": (lambda v: None if v in (None, "-", "--", "") else v)(stats.get("gamesBehind", {}).get("displayValue")),
            }
    if len(result) != 30:
        raise ValueError("Clasificación NBA sin los 30 equipos")
    return result


def parse_injuries(payload, season):
    if not isinstance(payload.get("injuries"), list) or payload.get("season", {}).get("year") != season:
        raise ValueError("Reporte de lesiones inválido o de otra temporada")
    result = {}
    for group in payload["injuries"]:
        result[str(group["id"])] = [{"player": row.get("athlete", {}).get("displayName"),
                                    "status": row.get("status"), "reported_at": row.get("date"),
                                    "detail": row.get("shortComment", "")}
                                   for row in group.get("injuries", [])]
    return result
