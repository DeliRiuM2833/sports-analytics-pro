"""Observaciones independientes del selector y consenso de fuentes prepartido."""
from collections import Counter
from datetime import datetime, timezone
from urllib.parse import urlsplit

from goalie_sources import instant
from goalie_starters import https_url, normalized_name, normalize_side, roster_for
from update_goalies import same_fixture

PROVIDERS = ("ESPN", "Daily Faceoff", "NHL")
SOURCE_NAME = "ESPN / Daily Faceoff / NHL"
REASONS = {
    "provider_unavailable": "Fuente no disponible",
    "no_listing": "Sin anuncio para este encuentro",
    "ambiguous_listing": "Listado de titulares ambiguo",
    "unknown_status": "Estado de titular no reconocido",
    "identity_unmatched": "Identidad sin correspondencia NHL",
    "identity_ambiguous": "Nombre con más de una correspondencia NHL",
    "no_starting_goalie_field": "Sin anuncio verificable de titular",
    "stale": "Consulta de más de 45 minutos",
    "after_start": "Consulta posterior al inicio",
    "future": "Fecha de consulta no válida",
    "not_announced": "Titular pendiente de anunciar",
    "invalid_response": "Respuesta de la fuente pendiente de validar",
}


def observation(provider, team, checked_at=None, available=False, reason="provider_unavailable"):
    return {"provider": provider, "team_id": team["id"], "abbrev": team["abbrev"],
            "checked_at": checked_at, "available": available, "can_vote": False,
            "status": "pending", "goalie_name": None, "player_id": None,
            "source_player_id": None, "identity_status": "not_announced",
            "source_name": provider, "source_url": None, "reported_at": None,
            "origin_url": None, "reason": reason, "reason_text": REASONS.get(reason), "headshot": None}


def nhl_fixture(payload, game):
    if not isinstance(payload, dict) or str(payload.get("id")) != str(game["id"]):
        return False
    try:
        matches_start = instant(payload.get("startTimeUTC")) == instant(game["startTimeUTC"])
    except (TypeError, ValueError):
        return False
    if not matches_start:
        return False
    if any(not isinstance(payload.get(f"{s}Team"), dict) or payload[f"{s}Team"].get("id") != game[f"{s}Team"]["id"] for s in ("away", "home")):
        return False
    return True


def nhl_pool(payload, game, side):
    if not nhl_fixture(payload, game):
        return {}
    players = payload.get("matchup", {}).get("goalieComparison", {}).get(f"{side}Team", {}).get("leaders", [])
    result = {}
    for player in players:
        pid = str(player.get("playerId", ""))
        def label(v):
            return v if isinstance(v, str) else v.get("default", "") if isinstance(v, dict) else ""
        name = " ".join((label(player.get("firstName")), label(player.get("lastName")))).strip()
        if pid.isdigit() and name:
            result[pid] = {"id": pid, "name": name, "headshot": player.get("headshot")}
    return result


def identity(name, registry):
    matches = {str(p["id"]): p for p in registry.values()
               if isinstance(name, str) and normalized_name(p["name"]) == normalized_name(name)}
    return (next(iter(matches.values())), "matched") if len(matches) == 1 else (None, "ambiguous" if matches else "unmatched")


def team_matches(candidate, team):
    aliases = {"TB": "TBL", "SJ": "SJS"}  # Observados en el diagnóstico, sin confundir IDs.
    code = candidate.get("abbreviation")
    if aliases.get(code, code) == team["abbrev"]:
        return True
    def label(v):
        return v if isinstance(v, str) else v.get("default", "") if isinstance(v, dict) else ""
    full_name = " ".join((label(team.get("placeName")), label(team.get("commonName")))).strip()
    return bool(full_name and candidate.get("displayName") and normalized_name(full_name) == normalized_name(candidate["displayName"]))


def espn_observation(payload, metadata, game, side, registry):
    result = observation("ESPN", game[f"{side}Team"], metadata.get("checked_at"))
    if metadata.get("status") != "ok" or not isinstance(payload, dict):
        return result
    result.update(available=True, reason="no_listing", reason_text=REASONS["no_listing"])
    matches = []
    for event in payload.get("events", []):
        try:
            if instant(event["date"]) != instant(game["startTimeUTC"]):
                continue
        except (ValueError, TypeError, KeyError):
            continue
        for comp in event.get("competitions", []):
            competitors = {row.get("homeAway"): row for row in comp.get("competitors", [])}
            if len(comp.get("competitors", [])) == 2 and set(competitors) == {"away", "home"} and all(
                    team_matches(competitors[s].get("team", {}), game[f"{s}Team"]) for s in ("away", "home")):
                matches.append((event, competitors[side]))
    if len(matches) != 1:
        if len(matches) > 1:
            result.update(reason="ambiguous_listing", reason_text=REASONS["ambiguous_listing"])
        return result
    event, competitor = matches[0]
    eid = str(event.get("id", ""))
    if not eid.isdigit():
        return result
    result["source_url"] = f"https://www.espn.com/nhl/game/_/gameId/{eid}"
    starters = [row for row in competitor.get("probables", []) if row.get("name") == "probableStartingGoalie"]
    if len(starters) != 1:
        result.update(reason="ambiguous_listing" if starters else "no_listing",
                      reason_text=REASONS["ambiguous_listing" if starters else "no_listing"])
        return result
    raw = starters[0]; athlete = raw.get("athlete", {})
    provider_id = str(athlete.get("id", ""))
    if not provider_id.isdigit() or str(raw.get("playerId")) != provider_id or athlete.get("position") != "G":
        result.update(reason="identity_unmatched", reason_text=REASONS["identity_unmatched"])
        return result
    result.update(goalie_name=athlete.get("fullName") or athlete.get("displayName"), source_player_id=provider_id,
                  raw_status=raw.get("status", {}).get("type"))
    state = {"confirmed": "confirmed", "expected": "projected"}.get(result["raw_status"])
    if state is None:
        result.update(reason="unknown_status", reason_text=REASONS["unknown_status"])
        return result
    player, match = identity(result["goalie_name"], registry)
    result.update(status=state, identity_status=match)
    if player:
        result.update(player_id=player["id"], headshot=player.get("headshot"), can_vote=True, reason=None, reason_text=None)
    else:
        reason = "identity_ambiguous" if match == "ambiguous" else "identity_unmatched"
        result.update(reason=reason, reason_text=REASONS[reason])
    return result


def dfo_observation(record, metadata, game, side, registry):
    result = observation("Daily Faceoff", game[f"{side}Team"], metadata.get("checked_at"))
    if metadata.get("status") != "ok":
        return result
    result.update(available=True, reason="no_listing", reason_text=REASONS["no_listing"])
    if record is None:
        return result
    source = normalize_side(record, side, game[f"{side}Team"], registry,
                            metadata["checked_at"], instant(game["startTimeUTC"]))
    result.update({key: source.get(key) for key in (
        "status", "goalie_name", "player_id", "source_player_id", "identity_status",
        "source_name", "source_url", "reported_at", "headshot", "raw_status")})
    result["origin_url"] = result["source_url"]
    result["can_vote"] = source["status"] in ("confirmed", "projected") and source["identity_status"] == "matched" and not source["status_reason"]
    reason = source["status_reason"] or (None if result["can_vote"] else
             "not_announced" if source["status"] == "pending" else "identity_unmatched")
    result.update(reason=reason, reason_text=REASONS.get(reason, "Anuncio pendiente de validar") if reason else None)
    return result


def origin_key(source):
    url = https_url(source.get("origin_url"))
    if not url:
        return "provider:" + source["provider"]
    parsed = urlsplit(url)
    host = parsed.hostname.lower().removeprefix("www.")
    if host in ("twitter.com", "x.com"):
        host = "x.com"
    return host + parsed.path.rstrip("/")


def resolve(team, observations, start_time, checked_at):
    start, now = instant(start_time), instant(checked_at)
    result = {"team_id": team["id"], "abbrev": team["abbrev"], "status": "pending",
              "goalie_name": None, "player_id": None, "identity_status": "not_announced",
              "source_name": "Fuentes contrastadas", "source_url": None, "reported_at": None,
              "checked_at": checked_at, "headshot": None, "status_reason": None,
              "verification": "pending", "support_count": 0, "confirmation_count": 0,
              "evidence_group_count": 0, "independence_verified": False, "sources": []}
    # Una fuente solo aporta una observación, aunque aparezca en varios endpoints.
    latest = {}
    def query_time(row):
        try:
            return instant(row.get("checked_at"))
        except (ValueError, TypeError):
            return datetime.min.replace(tzinfo=timezone.utc)
    for original in observations:
        row = dict(original)
        if row["provider"] not in PROVIDERS or row.get("team_id") != team["id"]:
            continue
        previous = latest.get(row["provider"])
        if previous is None or query_time(row) > query_time(previous):
            latest[row["provider"]] = row
    votes = []
    for provider in PROVIDERS:
        row = latest.get(provider) or observation(provider, team)
        row["counted"] = False
        try:
            queried = instant(row["checked_at"])
            reason = ("after_start" if queried >= start else "future" if queried > now else
                      "stale" if (min(now, start) - queried).total_seconds() > 45 * 60 else None)
            if row.get("reported_at") and instant(row["reported_at"]) > min(queried, start):
                reason = "future"
        except (ValueError, TypeError):
            reason = "provider_unavailable"
        if reason:
            row.update(reason=reason, reason_text=REASONS[reason], can_vote=False)
        if provider == "NHL":
            # Este adaptador solo consulta comparaciones estadísticas, nunca anuncios.
            row["can_vote"] = False
        if row.get("available") and row.get("can_vote") and row.get("player_id") and row.get("identity_status") == "matched" and row["status"] in ("confirmed", "projected"):
            row["counted"] = True; votes.append(row)
        result["sources"].append(row)
    confirmed = {row["player_id"] for row in votes if row["status"] == "confirmed"}
    if len(confirmed) > 1:
        result.update(verification="disputed", status_reason="conflicting_confirmations")
        return result
    counts = Counter(row["player_id"] for row in votes)
    if confirmed:
        winner = next(iter(confirmed))
    elif counts:
        greatest = max(counts.values())
        winners = [pid for pid, count in counts.items() if count == greatest]
        if len(winners) != 1:
            result.update(verification="disputed", status_reason="conflicting_projections")
            return result
        winner = winners[0]
    else:
        return result
    supporters = [row for row in votes if row["player_id"] == winner]
    primary = next((row for row in supporters if row["status"] == "confirmed"), supporters[0])
    groups = {origin_key(row) for row in supporters}
    confirmations = [row for row in supporters if row["status"] == "confirmed"]
    result.update(status="confirmed" if confirmations else "projected", goalie_name=primary["goalie_name"],
                  player_id=winner, identity_status="matched", source_name=primary["source_name"],
                  source_url=primary["source_url"], reported_at=primary.get("reported_at"),
                  headshot=primary.get("headshot"), primary_checked_at=primary["checked_at"], support_count=len(supporters),
                  confirmation_count=len({origin_key(row) for row in confirmations}),
                  evidence_group_count=len(groups),
                  projection_disagreement=any(row["player_id"] != winner for row in votes),
                  independence_verified=all(https_url(row.get("origin_url")) for row in supporters) and len(groups) == len(supporters))
    if len(groups) >= 2:
        result["verification"] = "consensus" if confirmations else "consensus_projected"
    else:
        result["verification"] = "single_source" if confirmations else "projected_single"
    return result


def build_consensus(schedule, stats, espn, espn_meta, dfo_props, dfo_meta, landings, previous=None, now=None):
    now = now or datetime.now(timezone.utc)
    checked_at = now.isoformat()
    result = {"schema_version": 1, "verification_version": 2, "date": schedule["date"], "updated_at": checked_at,
              "source": {"name": SOURCE_NAME, "checked_at": checked_at}, "providers": list(PROVIDERS), "games": {}}
    for game in schedule["games"]:
        gid, start = str(game["id"]), instant(game["startTimeUTC"])
        old = (previous or {}).get("games", {}).get(gid)
        if start <= now and same_fixture(old, game) and old.get("status") == "ok" and instant(old["checked_at"]) < start:
            result["games"][gid] = dict(old, frozen=True)
            continue
        pair = {"game_id": gid, "reference_start_time_utc": game["startTimeUTC"], "checked_at": checked_at,
                "status": "ok", "source_status": "ok", "frozen": False, "verification_version": 2}
        if start <= now:
            pair.update(status="no_pregame_snapshot", checked_at=None, source_status="no_pregame_snapshot")
            for side in ("away", "home"):
                pair[side] = resolve(game[f"{side}Team"], [], game["startTimeUTC"], checked_at)
                pair[side]["checked_at"] = None
        else:
            from goalie_starters import match_record
            listing_meta = dict(dfo_meta)
            try:
                record = match_record(dfo_props.get("data", []), schedule, game) if dfo_meta.get("status") == "ok" else None
            except (ValueError, KeyError, TypeError):
                record = None
                listing_meta["status"] = "error"
            payload, nhl_meta = landings.get(gid, (None, {}))
            valid_nhl = nhl_meta.get("status") == "ok" and nhl_fixture(payload, game)
            for side in ("away", "home"):
                registry = dict(roster_for(stats, schedule, game, side))
                registry.update(nhl_pool(payload, game, side) if valid_nhl else {})
                nhl = observation("NHL", game[f"{side}Team"], nhl_meta.get("checked_at"),
                                  valid_nhl, "no_starting_goalie_field" if valid_nhl else "provider_unavailable")
                nhl["source_url"] = f"https://www.nhl.com/gamecenter/{gid}"
                # goalieComparison/goalieSeasonStats no identifica titular: abstención.
                sources = [nhl]
                for provider, adapter in (("ESPN", lambda: espn_observation(espn, espn_meta, game, side, registry)),
                                          ("Daily Faceoff", lambda: dfo_observation(record, listing_meta, game, side, registry))):
                    try:
                        sources.append(adapter())
                    except (ValueError, TypeError, KeyError, AttributeError):
                        meta = espn_meta if provider == "ESPN" else listing_meta
                        sources.append(observation(provider, game[f"{side}Team"], meta.get("checked_at"), reason="invalid_response"))
                pair[side] = resolve(game[f"{side}Team"], sources, game["startTimeUTC"], checked_at)
        result["games"][gid] = pair
    result["coverage_verified"] = all(
        pair["status"] == "ok" and pair["source_status"] == "ok" and
        all(not pair[side].get("status_reason") and all(
            source.get("available") and source.get("reason") in (None, "not_announced", "no_starting_goalie_field")
            for source in pair[side].get("sources", [])) for side in ("away", "home"))
        for pair in result["games"].values())
    result["identity_verified"] = all(pair[side]["status"] == "pending" or pair[side]["identity_status"] == "matched"
                                       for pair in result["games"].values() for side in ("away", "home"))
    queries = [source["checked_at"] for pair in result["games"].values() for side in ("away", "home")
               for source in pair[side].get("sources", []) if source.get("available") and source.get("checked_at")]
    queries += [pair["checked_at"] for pair in result["games"].values() if pair.get("checked_at") and pair.get("frozen")]
    result["source"]["checked_at"] = max(queries, key=instant) if queries else None
    return result
