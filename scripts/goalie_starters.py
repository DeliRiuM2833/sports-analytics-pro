"""Identidad y estados de titulares; sin cálculos de rendimiento ni cuotas."""
import json
import unicodedata
from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.parse import urlsplit

from goalie_sources import instant
from update_goalies import same_fixture

STATUSES = {"Confirmed": "confirmed", "Likely": "projected", None: "pending", "": "pending"}


class NextDataParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.active, self.parts, self.blocks = False, [], []

    def handle_starttag(self, tag, attrs):
        if tag == "script" and dict(attrs).get("id") == "__NEXT_DATA__":
            self.active, self.parts = True, []

    def handle_data(self, value):
        if self.active:
            self.parts.append(value)

    def handle_endtag(self, tag):
        if tag == "script" and self.active:
            self.blocks.append("".join(self.parts))
            self.active = False


def extract_page_props(html, day):
    parser = NextDataParser()
    parser.feed(html)
    if len(parser.blocks) != 1:
        raise ValueError("Daily Faceoff no contiene un NEXT_DATA único")
    payload = json.loads(parser.blocks[0])
    props = payload.get("props", {}).get("pageProps", {})
    if props.get("date") != day or not isinstance(props.get("data"), list):
        raise ValueError("Daily Faceoff devolvió otra fecha o cambió de formato")
    return props


def normalized_name(value):
    text = unicodedata.normalize("NFKD", value.casefold())
    return " ".join("".join(char if char.isalnum() else " " for char in text
                             if not unicodedata.combining(char)).split())


def https_url(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = urlsplit(value)
        return value if parsed.scheme == "https" and parsed.hostname and parsed.username is None and parsed.password is None else None
    except ValueError:
        return None


def roster_for(stats, schedule, game, side):
    if not isinstance(stats, dict) or stats.get("date") != schedule["date"]:
        return {}
    pair = stats.get("games", {}).get(str(game["id"]))
    if not same_fixture(pair, game) or pair.get("status") != "ok":
        return {}
    return pair.get(side, {}).get("goalies", {})


def pending(team, reason, checked_at=None):
    return {"team_id": team["id"], "abbrev": team["abbrev"], "status": "pending",
            "goalie_name": None, "player_id": None, "source_player_id": None,
            "identity_status": "not_announced", "status_reason": reason,
            "raw_status": None, "source_name": "Daily Faceoff", "source_url": None,
            "reported_at": None, "checked_at": checked_at, "headshot": None}


def normalize_side(record, side, team, registry, checked_at, start):
    result = pending(team, None, checked_at)
    raw_status = record.get(f"{side}NewsStrengthName")
    name = record.get(f"{side}GoalieName")
    if name is not None and not isinstance(name, str):
        raise ValueError("Daily Faceoff devolvió un nombre de portero inválido")
    name = (name or "").strip() or None
    result.update(goalie_name=name, raw_status=raw_status,
                  source_name=record.get(f"{side}NewsSourceName") or "Daily Faceoff",
                  source_url=https_url(record.get(f"{side}NewsSourceUrl")),
                  source_player_id=str(record[f"{side}GoalieId"])
                  if record.get(f"{side}GoalieId") is not None else None)
    status = STATUSES.get(raw_status, "pending")
    if raw_status not in STATUSES:
        result["status_reason"] = "unrecognized_status"
    reported = record.get(f"{side}NewsCreatedAt")
    if reported:
        try:
            published = instant(reported)
            if published > instant(checked_at) or published >= start:
                status, result["status_reason"] = "pending", "future_or_poststart_news"
            else:
                result["reported_at"] = published.isoformat()
        except (ValueError, TypeError):
            status, result["status_reason"] = "pending", "invalid_news_date"
    if status != "pending" and not name:
        status, result["status_reason"] = "pending", "missing_name"
    result["status"] = status
    if name:
        candidates = [goalie for goalie in registry.values()
                      if normalized_name(goalie["name"]) == normalized_name(name)]
        if len(candidates) == 1:
            result.update(player_id=candidates[0]["id"], identity_status="matched",
                          headshot=candidates[0].get("headshot"))
        else:
            result["identity_status"] = "ambiguous" if len(candidates) > 1 else "unmatched"
    return result


def match_record(records, schedule, game):
    wanted_start = instant(game["startTimeUTC"])
    candidates = []
    for record in records:
        if (record.get("date") != schedule["date"]
                or record.get("awayTeamAbbreviation") != game["awayTeam"]["abbrev"]
                or record.get("homeTeamAbbreviation") != game["homeTeam"]["abbrev"]):
            continue
        if instant(record["dateGmt"]) == wanted_start:
            candidates.append(record)
    if len(candidates) > 1:
        raise ValueError(f"Daily Faceoff devolvió anuncios duplicados para {game['id']}")
    return candidates[0] if candidates else None


def build_starters(schedule, props, stats, checked_at, previous=None, now=None):
    now = now or datetime.now(timezone.utc)
    if props.get("date") != schedule["date"] or not isinstance(props.get("data"), list):
        raise ValueError("El listado de titulares corresponde a otra fecha")
    result = {"schema_version": 1, "date": schedule["date"], "updated_at": now.isoformat(),
              "source": {"name": "Daily Faceoff", "url": f"https://www.dailyfaceoff.com/starting-goalies/{schedule['date']}",
                         "checked_at": checked_at}, "games": {}}
    for game in schedule["games"]:
        gid, start = str(game["id"]), instant(game["startTimeUTC"])
        old = (previous or {}).get("games", {}).get(gid)
        if start <= now and same_fixture(old, game) and old.get("status") == "ok":
            if instant(old["checked_at"]) < start:
                result["games"][gid] = dict(old, frozen=True)
                continue
        pair = {"game_id": gid, "reference_start_time_utc": game["startTimeUTC"],
                "status": "ok", "checked_at": checked_at, "frozen": False,
                "source_status": "ok"}
        if start <= now or checked_at is None or instant(checked_at) >= start:
            pair.update(status="no_pregame_snapshot", checked_at=None,
                        source_status="no_pregame_snapshot")
            for side in ("away", "home"):
                pair[side] = pending(game[f"{side}Team"], "no_pregame_snapshot")
        else:
            record = match_record(props["data"], schedule, game)
            if record is None:
                # Un listado temporalmente ausente no renueva la antigüedad de
                # un anuncio ya observado. Se conserva con su hora original.
                if same_fixture(old, game) and old.get("status") == "ok":
                    pair = dict(old, last_attempt_at=checked_at, source_status="no_listing")
                else:
                    pair["source_status"] = "no_listing"
                    for side in ("away", "home"):
                        pair[side] = pending(game[f"{side}Team"], "no_listing", checked_at)
            else:
                for side in ("away", "home"):
                    pair[side] = normalize_side(record, side, game[f"{side}Team"],
                                               roster_for(stats, schedule, game, side), checked_at, start)
        result["games"][gid] = pair
    result["coverage_verified"] = all(pair["status"] == "ok" and pair["source_status"] == "ok"
                                       for pair in result["games"].values())
    result["identity_verified"] = all(
        entry["status"] == "pending" or entry["identity_status"] == "matched"
        for pair in result["games"].values() for side in ("away", "home")
        for entry in [pair[side]])
    return result
