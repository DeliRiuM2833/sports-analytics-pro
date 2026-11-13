"""Alineaciones y bajas: evidencia publicada, identidades y capturas prepartido."""
import copy
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
import re
import unicodedata
from urllib.parse import urlsplit

PROVIDERS = ("ESPN", "NHL", "Daily Faceoff")
GROUPS = [(f"f{i}", 3) for i in range(1, 5)] + [(f"d{i}", 2) for i in range(1, 4)]
SPECIAL = [("pp1", 5), ("pp2", 5), ("pk1", 4), ("pk2", 4)]


def instant(value):
    result = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise ValueError("La fecha debe tener zona horaria")
    return result


def normalized(value):
    text = unicodedata.normalize("NFKD", str(value)).casefold()
    return re.sub(r"[^a-z0-9]", "", "".join(c for c in text if not unicodedata.combining(c)))


def labels(value):
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return ([value["default"]] if value.get("default") else []) + [v for k, v in value.items() if k != "default" and v]
    return []


def registry(payload):
    result = {}
    for section in ("forwards", "defensemen", "goalies"):
        entries = payload.get(section)
        if not isinstance(entries, list):
            raise ValueError("La plantilla NHL no contiene " + section)
        for row in entries:
            pid = str(row.get("id", ""))
            first, last = labels(row.get("firstName")), labels(row.get("lastName"))
            if not pid.isdigit() or not first or not last or pid in result:
                raise ValueError("Identidad NHL incompleta o duplicada")
            result[pid] = {
                "id": pid, "name": first[0] + " " + last[0],
                "aliases": sorted({normalized(a + " " + b) for a in first for b in last}),
                "last_names": sorted({normalized(x) for x in last}),
                "position": row.get("positionCode"), "number": row.get("sweaterNumber"),
                "headshot": row.get("headshot"),
            }
    if not result:
        raise ValueError("La plantilla NHL está vacía")
    return result


def identify(name, players, group=None, number=None):
    candidates = list(players.values())
    if group and group.startswith("f"):
        candidates = [p for p in candidates if p["position"] not in {"D", "G"}]
    elif group and group.startswith("d"):
        candidates = [p for p in candidates if p["position"] == "D"]
    elif group == "g":
        candidates = [p for p in candidates if p["position"] == "G"]
    exact = [p for p in candidates if normalized(name) in p["aliases"]]
    method = "official_name_or_localized_name"
    if len(exact) > 1 and number is not None:
        exact = [p for p in exact if str(p["number"]) == str(number)]
        method = "official_name_and_sweater_number"
    if not exact and number is not None:
        # Admite un nombre de pila distinto únicamente con apellido y dorsal del mismo equipo.
        last = normalized(str(name).split()[-1]) if str(name).split() else ""
        exact = [p for p in candidates if last in p["last_names"] and str(p["number"]) == str(number)]
        method = "surname_and_sweater_number"
    player = exact[0] if len(exact) == 1 else None
    return {"name": str(name), "player_id": player["id"] if player else None,
            "identity_status": "matched" if player else "ambiguous" if len(exact) > 1 else "unmatched",
            "identity_method": method if player else None}


def metadata(provider, meta, now, start):
    result = {"provider": provider, "checked_at": meta.get("checked_at"),
              "url": meta.get("url"), "status": "unavailable", "reason": None,
              "groups": {}, "injuries": [], "announced_available": [],
              "source_name": None, "origin_url": None, "reported_at": None,
              "explicitly_confirmed": False, "game_match_verified": False}
    try:
        checked = instant(meta.get("checked_at"))
        if checked >= start or checked > now + timedelta(seconds=5):
            result["reason"] = "not_observed_before_start"
        elif now - checked > timedelta(minutes=45):
            result["reason"] = "query_stale"
        elif not str(meta.get("status", "")).startswith(("json_received", "html_received")):
            result["reason"] = "source_unavailable"
        else:
            result["status"] = "observed"
    except (ValueError, TypeError):
        result["reason"] = "invalid_query_time"
    return result


def dfo_observation(payload, meta, team, players, now, start):
    result = metadata("Daily Faceoff", meta, now, start)
    if result["status"] != "observed":
        return result
    data = payload.get("props", {}).get("pageProps", {}).get("combinations", {})
    if data.get("teamAbbreviation") != team["abbrev"] or not isinstance(data.get("players"), list):
        result.update(status="unavailable", reason="team_or_schema_mismatch")
        return result
    result.update(source_name=data.get("sourceName"), origin_url=data.get("source"),
                  reported_at=data.get("updatedAt"), scope="latest_team_projection")
    try:
        published = instant(result["reported_at"])
        if published > min(now, start) or now - published > timedelta(hours=72):
            raise ValueError("Proyección futura o anterior a 72 horas")
    except (ValueError, TypeError):
        result.update(status="unavailable", reason="invalid_or_stale_publication")
        return result
    for row in data["players"]:
        group = str(row.get("groupIdentifier", ""))
        person = identify(row.get("name", ""), players, group, row.get("jerseyNumber"))
        person["source_player_id"] = str(row.get("playerId", ""))
        person["position_label"] = row.get("positionIdentifier")
        if group in {key for key, _ in GROUPS + SPECIAL}:
            result["groups"].setdefault(group, []).append(person)
        injury = row.get("injuryStatus")
        gtd = row.get("gameTimeDecision") is True
        if injury or gtd:
            raw = str(injury or "game_time_decision")
            status = "unavailable" if raw.lower() in {"ir", "out", "lti", "ltir"} else "doubtful" if gtd or raw.lower() in {"dtd", "day-to-day", "gtd"} else "unknown"
            result["injuries"].append({**person, "availability": status,
                                       "raw_status": raw, "reported_at": result["reported_at"]})
    # latestNews puede ser de meses atrás: no se utiliza para confirmar el partido.
    return result


def espn_observation(payload, meta, team, players, now, start):
    result = metadata("ESPN", meta, now, start)
    result.update(scope="injury_feed", lineup_reason="no_lineup_announcement_in_verified_schema")
    if result["status"] != "observed":
        return result
    rows = payload.get("injuries")
    if not isinstance(rows, list) or payload.get("status") != "success":
        result.update(status="unavailable", reason="unexpected_injury_schema")
        return result
    aliases = {"LAK": "LA", "NJD": "NJ", "SJS": "SJ", "TBL": "TB"}
    wanted = aliases.get(team["abbrev"], team["abbrev"])
    for block in rows:
        for row in block.get("injuries", []):
            athlete = row.get("athlete", {})
            if athlete.get("team", {}).get("abbreviation") != wanted:
                continue
            person = identify(athlete.get("fullName") or athlete.get("displayName") or "", players)
            person["source_player_id"] = str(athlete.get("id", ""))
            raw = str(row.get("status", ""))
            description = row.get("type", {}).get("description", "")
            value = (raw + " " + description).casefold()
            status = ("unavailable" if any(term in value for term in ("injured reserve", "out", "suspension"))
                      else "doubtful" if any(term in value for term in ("day-to-day", "questionable", "doubtful", "game time")) else "unknown")
            result["injuries"].append({**person, "availability": status, "raw_status": raw,
                                       "reported_at": row.get("date"),
                                       "source_name": row.get("source"),
                                       "short_comment": str(row.get("shortComment", ""))[:240]})
    # Ni athlete.status=Active ni la ausencia en este listado significan alta médica.
    return result


def nhl_observation(text, meta, team, opponent, players, now, start):
    result = metadata("NHL", meta, now, start)
    result.update(scope="game_projection_article", origin_url=meta.get("url"), source_name="NHL.com")
    if result["status"] != "observed":
        return result
    result["reported_at"] = meta.get("reported_at")
    try:
        published = instant(result["reported_at"])
        if published > min(now, start) or now - published > timedelta(hours=48):
            raise ValueError("Artículo futuro o antiguo")
    except (ValueError, TypeError):
        result.update(status="unavailable", reason="article_date_unverified_or_stale")
        return result
    common = labels(team.get("commonName"))[0]
    other = labels(opponent.get("commonName"))[0]
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    title = normalized(common + " projected lineup")
    starts = [i for i, line in enumerate(lines) if normalized(line) == title]
    if len(starts) != 1:
        result.update(status="unavailable", reason="team_section_absent_or_ambiguous")
        return result
    first = starts[0]
    headings = [line for line in lines[:first] if " at " in line.lower() or " vs" in line.lower()]
    heading = headings[-1] if headings else ""
    result["game_match_verified"] = normalized(common) in normalized(heading) and normalized(other) in normalized(heading)
    if not result["game_match_verified"]:
        result.update(status="unavailable", reason="opponent_not_matched_in_article")
        return result
    stop = next((i for i in range(first + 1, len(lines)) if "projected lineup" in lines[i].lower()
                 or lines[i].lower() == "status report"), len(lines))
    section = lines[first + 1:stop]
    category, forward, defense = "lineup", 0, 0
    result["extras"] = []
    for line in section:
        if line.lower().startswith("scratched:"):
            category = "scratched"
            line = line.split(":", 1)[1].strip()
        elif line.lower().startswith("injured:"):
            category = "injured"
            line = line.split(":", 1)[1].strip()
        if not line:
            continue
        if category in {"scratched", "injured"}:
            for item in line.split(","):
                name = re.sub(r"\s*\([^)]*\)", "", item).strip()
                person = identify(name, players)
                result["injuries"].append({**person, "availability": "scratched" if category == "scratched" else "unavailable",
                                           "raw_status": category, "reported_at": result["reported_at"]})
            continue
        names = [x.strip() for x in re.split(r"\s*(?:--|—|–)\s*", line) if x.strip()]
        if len(names) == 3 and forward < 4:
            forward += 1
            group = "f" + str(forward)
        elif len(names) == 2:
            defense += 1
            group = "d" + str(defense)
        else:
            result["extras"].append({"published_name": line, "reason": "unassigned_single_player_or_nonstandard_row"})
            continue
        result["groups"][group] = [identify(name, players, group) for name in names]
    return result


def origin_key(observation):
    url = observation.get("origin_url") or observation.get("url")
    try:
        parsed = urlsplit(url)
        if parsed.scheme != "https" or not parsed.hostname:
            raise ValueError("Origen inválido")
        host = parsed.hostname.lower().removeprefix("www.")
        if host in {"twitter.com", "x.com"}:
            host = "x.com"
        return host + parsed.path.rstrip("/")
    except (ValueError, TypeError):
        return "provider:" + observation["provider"]


def group_result(key, size, observations):
    versions = []
    for observation in observations:
        people = observation.get("groups", {}).get(key)
        if observation["status"] != "observed" or not people:
            continue
        ids = [person.get("player_id") for person in people]
        valid = len(people) == size and all(ids) and len(set(ids)) == size
        versions.append({"provider": observation["provider"], "players": people,
                         "can_compare": valid, "explicitly_confirmed": observation.get("explicitly_confirmed") is True,
                         "game_match_verified": observation.get("game_match_verified") is True,
                         "origin": origin_key(observation), "checked_at": observation.get("checked_at")})
    comparable = [v for v in versions if v["can_compare"]]
    counts = Counter(tuple(sorted(p["player_id"] for p in v["players"])) for v in comparable)
    if not counts:
        return {"group": key, "status": "pending", "verification": "identity_or_source_pending",
                "players": versions[0]["players"] if versions else [], "versions": versions, "support_count": 0}
    winner, count = counts.most_common(1)[0]
    supporters = [v for v in comparable if tuple(sorted(p["player_id"] for p in v["players"])) == winner]
    distinct_origins = len({v["origin"] for v in supporters})
    confirmation = any(v["explicitly_confirmed"] and v["game_match_verified"] for v in supporters)
    conflict = len(counts) > 1
    confirmed = confirmation and count >= 2 and distinct_origins >= 2 and not conflict
    # Publicar dos proyecciones iguales permite contrastarlas, pero no confirmarlas.
    chosen = next((v for v in supporters if v["provider"] == "Daily Faceoff"), supporters[0])
    return {"group": key, "players": chosen["players"], "versions": versions,
            "status": "disputed" if conflict else "confirmed" if confirmed else "projected",
            "verification": "conflicting_lists" if conflict else "corroborated_announcement" if confirmed else "matching_projections" if count >= 2 else "single_source",
            "support_count": count, "origin_group_count": distinct_origins,
            "independence_verified": False, "confirmation_evidence_count": sum(v["explicitly_confirmed"] for v in supporters)}


def injury_results(observations):
    grouped = defaultdict(list)
    for observation in observations:
        if observation["status"] != "observed":
            continue
        # Un proveedor puede repetir al jugador en EV y PP; sigue siendo una fuente.
        for injury in observation.get("injuries", []):
            key = injury.get("player_id") or "unmatched:" + normalized(injury["name"])
            evidence = {**injury, "provider": observation["provider"], "checked_at": observation.get("checked_at"),
                        "url": observation.get("url"), "origin_url": observation.get("origin_url")}
            if not any(e["provider"] == evidence["provider"] and e["raw_status"] == evidence["raw_status"] for e in grouped[key]):
                grouped[key].append(evidence)
    result = []
    for key, evidence in sorted(grouped.items()):
        identity_matched = not key.startswith("unmatched:")
        availability = {e["availability"] for e in evidence}
        conflicts = len(availability - {"unknown"}) > 1
        # Presencia en una proyección no representa alta, pero junto a IR es una discrepancia útil.
        present_in_projection = []
        if identity_matched:
            for observation in observations:
                if observation["status"] == "observed" and any(
                    p.get("player_id") == key for people in observation.get("groups", {}).values() for p in people):
                    present_in_projection.append(observation["provider"])
        if present_in_projection and "unavailable" in availability:
            conflicts = True
        votes = {e["provider"] for e in evidence if e["availability"] != "unknown"}
        known = availability - {"unknown"}
        result.append({"player_id": None if not identity_matched else key, "name": evidence[0]["name"],
                       "identity_status": "matched" if identity_matched else "unmatched",
                       "status": "disputed" if conflicts else next(iter(known)) if len(known) == 1 else "unknown",
                       "verification": "conflicting_evidence" if conflicts else "corroborated" if identity_matched and len(votes) >= 2 else "single_source_or_unmatched_identity",
                       "source_count": len(votes), "projected_by": sorted(set(present_in_projection)), "evidence": evidence})
    return result


def combine_team(team, players, observations):
    # Tres páginas del mismo proveedor no aportan tres votos.
    if len({o["provider"] for o in observations}) != len(observations):
        raise ValueError("Se repitió un proveedor en el contraste")
    base = [group_result(key, size, observations) for key, size in GROUPS]
    special = [group_result(key, size, observations) for key, size in SPECIAL]
    status = ("disputed" if any(g["status"] == "disputed" for g in base)
              else "confirmed" if all(g["status"] == "confirmed" for g in base)
              else "projected" if all(g["status"] in {"projected", "confirmed"} for g in base) else "partial")
    selected_ids = [p["player_id"] for group in base for p in group["players"] if p.get("player_id")]
    repeated = [pid for pid, count in Counter(selected_ids).items() if count > 1]
    if repeated:
        status = "disputed"
    return {"team_id": team["id"], "abbrev": team["abbrev"], "players": players,
            "lineup_status": status, "groups": base, "special_units": special,
            "repeated_players_in_base_lineup": repeated,
            "injuries": injury_results(observations), "sources": observations,
            "note": "Plantilla no equivale a alineación. Las unidades especiales tienen su propia verificación."}


def valid_previous(pair, game):
    try:
        return (pair["status"] == "pregame_snapshot"
                and pair["game_id"] == str(game["id"]) and pair["start_time_utc"] == game["startTimeUTC"]
                and instant(pair["observed_at"]) < instant(game["startTimeUTC"])
                and all(pair[side]["team_id"] == game[side + "Team"]["id"]
                        and bool(pair[side].get("players"))
                        and {s.get("provider") for s in pair[side].get("sources", [])} == set(PROVIDERS)
                        for side in ("away", "home")))
    except (KeyError, ValueError, TypeError):
        return False


def build_document(schedule, teams_by_game, previous=None, now=None):
    now = now or datetime.now(timezone.utc)
    result = {"schema_version": 1, "date": schedule["date"], "updated_at": now.isoformat(),
              "timezone": "America/Caracas", "providers": list(PROVIDERS), "games": {},
              "mode": "candidate_only", "confirmation_policy": "Dos proveedores coincidentes y anuncio explícito del partido; proyecciones permanecen proyectadas.",
              "definitions": {"absent_in_injury_feed": "Sin información; no equivale a disponible.",
                              "independence": "Se agrupan republicaciones por origen conocido; la independencia no se presupone.",
                              "injury_impact": "Minutos e impacto se conectarán con las estadísticas individuales; todavía no calculados."}}
    for game in schedule["games"]:
        gid, start = str(game["id"]), instant(game["startTimeUTC"])
        old = (previous or {}).get("games", {}).get(gid)
        if now >= start:
            if valid_previous(old, game):
                result["games"][gid] = copy.deepcopy(old)
                result["games"][gid]["frozen"] = True
            else:
                result["games"][gid] = {"game_id": gid, "start_time_utc": game["startTimeUTC"],
                                        "observed_at": None, "frozen": True, "status": "no_pregame_snapshot"}
            continue
        teams = teams_by_game.get(gid, {})
        pair = {"game_id": gid, "start_time_utc": game["startTimeUTC"], "observed_at": now.isoformat(),
                "frozen": False, "status": "pregame_snapshot"}
        for side in ("away", "home"):
            if side not in teams:
                pair["status"] = "incomplete_sources"
                pair[side] = {"team_id": game[side + "Team"]["id"], "abbrev": game[side + "Team"]["abbrev"],
                              "lineup_status": "pending", "reason": "roster_or_sources_unavailable"}
            else:
                pair[side] = teams[side]
        result["games"][gid] = pair
    result["structural_coverage_complete"] = all(valid_previous(p, g)
                                               for g in schedule["games"] for p in [result["games"][str(g["id"])]] )
    result["all_lineups_confirmed"] = bool(schedule["games"]) and all(
        p.get(side, {}).get("lineup_status") == "confirmed" for p in result["games"].values() for side in ("away", "home"))
    return result
