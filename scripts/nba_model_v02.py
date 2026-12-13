"""Experimental NBA v0.2: v0.1 base plus small, separate context adjustments.

The v0.1 forecast is kept untouched inside every record (``base_forecast``)
so both versions are evaluated on exactly the same games and inputs.
Adjustments, all expressed in expected points and deliberately small:

* Official absences (Out/Doubtful/Questionable/Probable): the player's
  season on/off offensive and defensive rating gaps, scaled by the share
  of minutes the replacement absorbs (expected minutes / 48), by how
  present the player was in the games behind the base rating (a long-term
  absence is already inside the base rating, so it is not counted twice),
  by the probability of actually missing the game, and shrunk by
  ``INJURY_SHRINK`` because raw on/off is noisy and confounded by lineups.
* Rest: back-to-back and three-in-four penalties, small bonus for 3+ rest
  days. Applied to the margin, split half/half between both scores.
* Travel: time-zone change since the previous game, only with at most one
  rest day. Applied to the margin, split half/half.

Missing or stale context never blocks the capture and never invents an
adjustment: the affected component stays at zero and the record says why
in ``adjustments.coverage``. Confirmed lineups are intentionally not used:
at capture time they are almost always only projected, not confirmed.
No odds, props or betting inputs.
"""
import hashlib
import json
import re
import unicodedata
from datetime import timedelta
from math import isfinite
from random import Random

from nba_context import instant
from nba_model import BINS, N, SIDES, VERSION as BASE_VERSION, capture as capture_base
from nba_model import identity, publication_in_time

VERSION = "nba-team-context-v0.2"

STATUS_PROBABILITY = {"Out": 1.0, "Doubtful": 0.75, "Questionable": 0.5, "Probable": 0.15}
INJURY_SHRINK = 0.25
RATING_DIFF_CAP = 15.0  # per 100 possessions, before scaling
PLAYER_POINTS_CAP = 3.0      # per player, per score (own or opponent)
TEAM_INJURY_MARGIN_CAP = 5.0
MIN_ONOFF_POSSESSIONS = 300  # on and off, for and against
MIN_ROTATION_MINUTES = 8.0
MIN_ROTATION_GAMES = 5
BACK_TO_BACK_MARGIN = -1.0
THREE_IN_FOUR_MARGIN = -0.4
EXTRA_REST_MARGIN = 0.3
TRAVEL_MARGIN_PER_HOUR = -0.15
TRAVEL_MARGIN_CAP = 0.45
CONTEXT_MAX_AGE = timedelta(hours=12)
_SUFFIXES = {"jr", "sr", "ii", "iii", "iv", "v"}


def _clamp(value, cap):
    return max(-cap, min(cap, value))


def _number(value):
    return value if type(value) in (int, float) and isfinite(value) else None


def name_key(value):
    """Match 'Murphy III, Trey' (official) with 'Trey Murphy' (rotation)."""
    if not isinstance(value, str):
        return ""
    if "," in value:
        last, _, first = value.partition(",")
        value = f"{first.strip()} {last.strip()}"
    norm = unicodedata.normalize("NFKD", value.casefold())
    tokens = [t for t in re.split(r"[^a-z0-9]+", norm.encode("ascii", "ignore").decode())
              if t and t not in _SUFFIXES]
    return "".join(tokens)


def _unique_by_name(rows):
    """rows: iterable of (name, payload). Ambiguous names are dropped."""
    found, ambiguous = {}, set()
    for name, payload in rows:
        key = name_key(name)
        if not key:
            continue
        if key in found:
            ambiguous.add(key)
        found[key] = payload
    for key in ambiguous:
        found.pop(key, None)
    return found


def _fresh(doc, date, now):
    try:
        return (isinstance(doc, dict) and doc.get("schema_version") == 1
                and doc.get("date") == date
                and now - CONTEXT_MAX_AGE <= instant(doc["updated_at"]) <= now)
    except (KeyError, TypeError, ValueError):
        return False


def _team_doc(doc, game_id, side, team_id, start):
    try:
        row = doc["games"][game_id]
        team = row["teams"][side]
        if row.get("cutoff") != start or team.get("team_id") != team_id:
            return None
        return team
    except (KeyError, TypeError, AttributeError):
        return None


def _rating(values, points_index, possessions_index):
    possessions = values[possessions_index]
    if possessions < MIN_ONOFF_POSSESSIONS:
        return None
    return 100.0 * values[points_index] / possessions


def _presence(rotation_team, key):
    """Share of the base-rating games the player actually played.

    Mirrors the v0.1 blend (55% season, 45% last ten). A player who has
    been out for weeks is already missing from the base rating, so his
    absence today must not be subtracted again.
    """
    windows = rotation_team.get("windows") or {}
    shares = {}
    for label in ("season", "ten"):
        window = windows.get(label) or {}
        verified = window.get("verified")
        rows = _unique_by_name((p.get("name"), p) for p in window.get("players", []))
        player = rows.get(key)
        if not verified or player is None:
            shares[label] = None
        else:
            shares[label] = min(1.0, player.get("played", 0) / verified)
    season, ten = shares["season"], shares["ten"]
    if season is None:
        return None, None
    presence = season if ten is None else 0.55 * season + 0.45 * ten
    return presence, season


def injury_adjustments(official, onoff_team, rotation_team, pace):
    """Return (own_points, opponent_points, detail list) for one team."""
    detail = []
    own = opponent = 0.0
    if not official or official.get("state") not in ("reported", "clear"):
        return 0.0, 0.0, detail
    labels = _unique_by_name((name, pid) for pid, name in (onoff_team or {}).get("players", {}).items())
    season = ((onoff_team or {}).get("windows") or {}).get("season") or {}
    onoff_rows = season.get("players") or {}
    rotation_rows = {}
    if rotation_team:
        window = (rotation_team.get("windows") or {}).get("season") or {}
        rotation_rows = _unique_by_name((p.get("name"), p) for p in window.get("players", []))
    for entry in official.get("players", []):
        probability = STATUS_PROBABILITY.get(entry.get("status"))
        if probability is None:
            continue
        name = entry.get("player", "")
        key = name_key(name)
        row = {"player": name, "status": entry["status"], "probability": probability,
               "applied": False, "reason": None, "points_own": 0.0, "points_opponent": 0.0}
        detail.append(row)
        pid, rotation = labels.get(key), rotation_rows.get(key)
        if pid is None or rotation is None or pid not in onoff_rows:
            row["reason"] = "sin coincidencia verificable en on/off o rotación"
            continue
        minutes = _number(rotation.get("minutes"))
        played = rotation.get("played")
        if minutes is None or minutes < MIN_ROTATION_MINUTES or not isinstance(played, int) \
                or played < MIN_ROTATION_GAMES:
            row["reason"] = "minutos o partidos insuficientes (o ausencia ya reflejada en la base)"
            continue
        presence, _ = _presence(rotation_team, key)
        if presence is None:
            row["reason"] = "presencia reciente no verificable"
            continue
        buckets = onoff_rows[pid]
        try:
            on, off = buckets["on"]["values"], buckets["off"]["values"]
            ratings = [_rating(on, 1, 3), _rating(off, 1, 3),
                       _rating(on, 2, 4), _rating(off, 2, 4)]
        except (KeyError, TypeError, IndexError):
            ratings = [None]
        if any(r is None for r in ratings):
            row["reason"] = "posesiones on/off insuficientes"
            continue
        on_ortg, off_ortg, on_drtg, off_drtg = ratings
        # Minutes the replacement absorbs; the "off" rating already is the
        # replacement lineups, so only that share of the gap is lost.
        share = min(0.80, minutes / 48.0)
        weight = INJURY_SHRINK * share * presence * probability * pace / 100.0
        row.update({
            "applied": True, "minutes": minutes, "presence": round(presence, 3),
            "on_off_net": round((on_ortg - on_drtg) - (off_ortg - off_drtg), 1),
            "points_own": round(_clamp(-weight * _clamp(on_ortg - off_ortg, RATING_DIFF_CAP), PLAYER_POINTS_CAP), 3),
            "points_opponent": round(_clamp(-weight * _clamp(on_drtg - off_drtg, RATING_DIFF_CAP), PLAYER_POINTS_CAP), 3),
        })
        own += row["points_own"]
        opponent += row["points_opponent"]
    margin = own - opponent
    if abs(margin) > TEAM_INJURY_MARGIN_CAP:
        scale = TEAM_INJURY_MARGIN_CAP / abs(margin)
        own, opponent = own * scale, opponent * scale
        for row in detail:
            if row["applied"]:
                row["points_own"] = round(row["points_own"] * scale, 3)
                row["points_opponent"] = round(row["points_opponent"] * scale, 3)
    return round(own, 3), round(opponent, 3), detail


def rest_margin(workload):
    if not isinstance(workload, dict):
        return 0.0, {"known": False}
    rest = workload.get("rest_days")
    if rest is None or workload.get("back_to_back") is None:
        return 0.0, {"known": False}
    margin = 0.0
    if workload["back_to_back"]:
        margin += BACK_TO_BACK_MARGIN
    if workload.get("three_in_four"):
        margin += THREE_IN_FOUR_MARGIN
    if isinstance(rest, (int, float)) and rest >= 3:
        margin += EXTRA_REST_MARGIN
    return round(margin, 3), {"known": True, "rest_days": rest,
                               "back_to_back": bool(workload["back_to_back"]),
                               "three_in_four": bool(workload.get("three_in_four"))}


def travel_margin(travel, workload):
    hours = _number((travel or {}).get("timezone_change_hours"))
    rest = (workload or {}).get("rest_days")
    if hours is None or rest is None:
        return 0.0, {"known": False}
    if rest > 1:
        return 0.0, {"known": True, "timezone_change_hours": hours, "absorbed_by_rest": True}
    margin = _clamp(TRAVEL_MARGIN_PER_HOUR * hours, TRAVEL_MARGIN_CAP)
    return round(margin, 3), {"known": True, "timezone_change_hours": hours,
                               "absorbed_by_rest": False}


def simulate_adjusted(game, inputs, points_adjustment):
    """Same simulation and seed stream as v0.1; only the means move.

    With zero adjustments the result is identical to the v0.1 forecast.
    """
    away, home = (inputs[s] for s in SIDES)
    pace = (away["pace"] + home["pace"]) / 2
    raw = [pace / 100 * (away["ortg"] + home["drtg"]) / 2,
           pace / 100 * (home["ortg"] + away["drtg"]) / 2]
    if not game["neutral"]:
        raw[0] -= 1.2
        raw[1] += 1.2
    raw[0] += points_adjustment["away"]
    raw[1] += points_adjustment["home"]
    random = Random(int(hashlib.sha256((BASE_VERSION + game["id"]).encode()).hexdigest()[:16], 16))
    sums, counts, wins = [0, 0], [0] * 6, 0
    for _ in range(N):
        common = random.gauss(0, 5)
        x, y = (max(1, round(p + common + random.gauss(0, 11))) for p in raw)
        if x == y:
            x += max(1, round(random.gauss(11, 4)))
            y += max(1, round(random.gauss(11, 4)))
            if x == y:
                if random.randrange(2):
                    x += 1
                else:
                    y += 1
        sums[0] += x
        sums[1] += y
        wins += y > x
        counts[sum(x + y > edge for edge in BINS)] += 1
    return {"simulations": N, "home_win": wins / N,
            "points": {"away": round(sums[0] / N, 1), "home": round(sums[1] / N, 1)},
            "total": round(sum(sums) / N, 1), "bins": counts}


def capture(game, context, performance, onoff, rotation, now):
    """Freeze a v0.2 record, or None when the v0.1 base cannot be frozen."""
    base = capture_base(game, context, performance, now)
    if base is None:
        return None
    g = base["game"]
    pace = (base["features"]["away"]["pace"] + base["features"]["home"]["pace"]) / 2
    onoff_ok = _fresh(onoff, g["date"], now)
    rotation_ok = _fresh(rotation, g["date"], now)
    contexts = (context.get("contexts") or {}).get(g["id"]) or {}
    adjustments, coverage = {}, {"onoff": onoff_ok, "rotation": rotation_ok, "official": {}}
    points = {"away": 0.0, "home": 0.0}
    for side in SIDES:
        other = "home" if side == "away" else "away"
        ctx = contexts.get(side) or {}
        official = ctx.get("official_availability")
        coverage["official"][side] = (official or {}).get("state", "unknown")
        onoff_team = _team_doc(onoff, g["id"], side, g["teams"][side], g["start"]) if onoff_ok else None
        rotation_team = _team_doc(rotation, g["id"], side, g["teams"][side], g["start"]) if rotation_ok else None
        if onoff_team is None or rotation_team is None:
            own = opponent = 0.0
            detail = []
            if coverage["official"][side] in ("reported", "clear"):
                coverage.setdefault("injuries_unavailable", []).append(side)
        else:
            own, opponent, detail = injury_adjustments(official, onoff_team, rotation_team, pace)
        rest, rest_detail = rest_margin(ctx.get("workload"))
        travel, travel_detail = travel_margin(ctx.get("travel"), ctx.get("workload"))
        margin = own - opponent + rest + travel
        adjustments[side] = {
            "injuries": detail, "injury_points_own": own, "injury_points_opponent": opponent,
            "rest_margin": rest, "rest": rest_detail,
            "travel_margin": travel, "travel": travel_detail,
            "margin": round(margin, 3),
        }
        points[side] += own + (rest + travel) / 2
        points[other] += opponent - (rest + travel) / 2
    points = {s: round(points[s], 3) for s in SIDES}
    adjustments["points"] = points
    adjustments["coverage"] = coverage
    doc = {"game": g, "version": VERSION, "base_version": BASE_VERSION,
           "captured_at": now.isoformat(), "performance_at": base["performance_at"],
           "context_at": context.get("updated_at"),
           "onoff_at": onoff.get("updated_at") if onoff_ok else None,
           "rotation_at": rotation.get("updated_at") if rotation_ok else None,
           "features": base["features"], "sample": base["sample"],
           "baseline": base["baseline"], "base_forecast": base["forecast"],
           "adjustments": adjustments,
           "forecast": simulate_adjusted(g, base["features"], points)}
    doc["input_sha256"] = hashlib.sha256(json.dumps(
        {"identity": g, "features": doc["features"], "sample": doc["sample"],
         "reference": base["baseline"]["points"], "performance_at": doc["performance_at"],
         "context_at": doc["context_at"], "onoff_at": doc["onoff_at"],
         "rotation_at": doc["rotation_at"], "adjustments": adjustments},
        sort_keys=True, allow_nan=False).encode()).hexdigest()
    return doc


def compare(record, final, published):
    """Evaluate v0.2, the embedded v0.1 forecast and the references together."""
    g = record["game"]
    if (final["status"] != "final" or identity(final) != g
            or not publication_in_time(record, published)):
        return None
    actual = {s: final[s + "Team"]["score"] for s in SIDES}
    if (any(type(n) is not int or n < 1 or n > 300 for n in actual.values())
            or actual["away"] == actual["home"]):
        return None
    y = actual["home"] > actual["away"]
    stats = {}
    for name, source in (("model", record["forecast"]), ("base_v01", record["base_forecast"]),
                         ("baseline", record["baseline"])):
        stats[name] = {"brier": (source["home_win"] - y) ** 2,
                       "mae_team": sum(abs(source["points"][s] - actual[s]) for s in SIDES) / 2,
                       "mae_total": abs(source.get("total", sum(source["points"].values()))
                                        - sum(actual.values()))}
    return {"game": g, "version": record["version"], "actual": actual,
            "published_at": published.isoformat(), "errors": stats}


def aggregate(evaluated):
    rows = [x for x in evaluated if x["version"] == VERSION]
    days = {}
    for row in rows:
        days.setdefault(row["game"]["date"], []).append(row)

    def groups():
        return {k: {m: round(sum(x["errors"][k][m] for x in rows) / len(rows), 4) if rows else None
                    for m in ("brier", "mae_team", "mae_total")}
                for k in ("model", "base_v01", "baseline")}

    paired = {m: round(sum(x["errors"]["model"][m] - x["errors"]["base_v01"][m]
                            for x in rows) / len(rows), 4) if rows else None
              for m in ("brier", "mae_team", "mae_total")}
    return {"games": len(rows), "dates": len(days), "metrics": groups(),
            "paired_delta_vs_v01": paired,
            "last_day": max(days, default=None),
            "last_day_games": len(days[max(days)]) if days else 0}
