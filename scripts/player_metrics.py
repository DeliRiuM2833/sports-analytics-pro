"""Ventanas individuales NHL/MoneyPuck: sin probabilidades ni recomendaciones."""
import math
from datetime import datetime

WINDOWS = {"season": None, "last10": 10, "last5": 5}
SITUATIONS = {"general": "all", "5v5": "5on5", "5v4": "5on4", "4v5": "4on5"}
MP_FIELDS = {
    "seconds": "icetime", "goals": "I_F_goals", "points": "I_F_points",
    "shots": "I_F_shotsOnGoal", "attempts": "I_F_shotAttempts", "ixg": "I_F_xGoals",
    "primary_assists": "I_F_primaryAssists", "secondary_assists": "I_F_secondaryAssists",
    "on_xgf": "OnIce_F_xGoals", "on_xga": "OnIce_A_xGoals",
    "off_xgf": "OffIce_F_xGoals", "off_xga": "OffIce_A_xGoals",
}


def number(value):
    if value is None or value == "" or isinstance(value, bool):
        return None
    result = float(value)
    if not math.isfinite(result) or result < 0:
        raise ValueError("Contador no finito o negativo")
    return result


def integer(value, field):
    result = number(value)
    if result is None or not result.is_integer():
        raise ValueError("Falta un contador entero: " + field)
    return int(result)


def day(value):
    text = str(value)
    return datetime.strptime(text, "%Y%m%d" if len(text) == 8 else "%Y-%m-%d").date().isoformat()


def identifier(value, length=None):
    result = str(value)
    if not result.isdigit() or (length and len(result) != length):
        raise ValueError("Identificador NHL inválido")
    return result


def official_row(row, strict=True):
    if integer(row.get("gamesPlayed"), "gamesPlayed") != 1:
        raise ValueError("El informe NHL no representa apariciones individuales")
    result = {"player_id": identifier(row["playerId"]), "game_id": identifier(row["gameId"], 10),
              "date": day(row["gameDate"]), "team": row["teamAbbrev"],
              "opponent": row.get("opponentTeamAbbrev"), "home_away": row.get("homeRoad"),
              "name": row.get("skaterFullName")}
    issues, invalid = [], set()
    for key, field in (("goals", "goals"), ("assists", "assists"), ("points", "points"), ("shots", "shots"), ("seconds", "timeOnIcePerGame")):
        try:
            value = number(row.get(field)) if key == "seconds" else integer(row.get(field), field)
            if value is None:
                raise ValueError("Campo ausente")
            result[key] = value
        except (ValueError, TypeError, OverflowError):
            result[key] = None
            invalid.add(key)
            issues.append({"reason": "missing_or_invalid_field", "fields": [key]})
    if all(result[key] is not None for key in ("goals", "assists", "points")) and result["points"] != result["goals"] + result["assists"]:
        invalid.update(("goals", "assists", "points"))
        issues.append({"reason": "points_do_not_equal_goals_plus_assists", "fields": ["goals", "assists", "points"]})
    # Puede existir un gol concedido sin SOG. Se conservan ambos contadores oficiales.
    result["scoring_notes"] = []
    if result["goals"] is not None and result["shots"] is not None and result["goals"] > result["shots"]:
        result["scoring_notes"].append({"reason": "official_goals_without_recorded_sog",
                                        "goals": result["goals"], "shots": result["shots"],
                                        "note": "Posible gol concedido o autogol acreditado. No se añade un tiro ni se elimina el gol."})
    if result["seconds"] == 0 and any(result[key] is not None and result[key] > 0 for key in ("goals", "assists", "points", "shots")):
        invalid.add("seconds")
        issues.append({"reason": "positive_production_without_time", "fields": ["seconds"]})
    for key, source in (("pp_goals", "ppGoals"), ("pp_points", "ppPoints"), ("pk_goals", "shGoals"), ("pk_points", "shPoints")):
        try:
            result[key] = number(row.get(source))
        except (ValueError, TypeError, OverflowError):
            result[key] = None
            invalid.add(key)
            issues.append({"reason": "invalid_special_teams_field", "fields": [key]})
    raw = {key: row.get(key) for key in ("playerId", "gameId", "gameDate", "teamAbbrev", "skaterFullName", "gamesPlayed", "goals", "assists", "points", "shots", "timeOnIcePerGame", "ppGoals", "ppPoints", "shGoals", "shPoints")}
    if issues and strict:
        raise ValueError("Contadores NHL incompatibles: " + str({"record": raw, "issues": issues}))
    for key in invalid:
        result[key] = None
    result["quality_issues"] = issues
    if issues:
        result["raw_reported_values"] = raw
    return result


def money_row(row):
    result = {key: number(row.get(field)) for key, field in MP_FIELDS.items()}
    primary, secondary = result["primary_assists"], result["secondary_assists"]
    result["assists"] = primary + secondary if primary is not None and secondary is not None else None
    for key in ("goals", "points", "shots", "attempts", "primary_assists", "secondary_assists"):
        if result[key] is not None and not result[key].is_integer():
            raise ValueError("Contador individual MoneyPuck no entero")
    if result["points"] is not None and result["goals"] is not None and result["assists"] is not None:
        if result["points"] != result["goals"] + result["assists"]:
            raise ValueError("Puntos MoneyPuck incompatibles con goles y asistencias")
    if result["shots"] is not None and result["attempts"] is not None and result["shots"] > result["attempts"]:
        raise ValueError("Tiros a puerta superiores a intentos")
    if result["seconds"] == 0 and any(result[key] is not None and result[key] > 0 for key in ("goals", "assists", "points", "shots", "attempts", "ixg")):
        raise ValueError("Producción individual positiva sin tiempo en la situación")
    result.update(player_id=identifier(row["playerId"]), game_id=identifier(row["gameId"], 10),
                  date=day(row["gameDate"]), team=row["playerTeam"], situation=row["situation"])
    return result


def comparable(official, money):
    if money is None:
        return False, "missing_moneypuck_row"
    if money["date"] != official["date"] or money["team"] != official["team"]:
        return False, "different_team_or_date"
    for key in ("goals", "assists", "points", "shots"):
        if money.get(key) is None or money[key] != official[key]:
            return False, "source_difference_" + key
    if money.get("seconds") is None or official.get("seconds") is None or abs(money["seconds"] - official["seconds"]) > 1:
        return False, "source_difference_seconds"
    return True, None


def selected_history(rows, player_id, cutoff, target):
    selected = [r for r in rows if r["player_id"] == str(player_id) and r["date"] < cutoff and r["game_id"] != str(target)]
    selected.sort(key=lambda r: (r["date"], r["game_id"]))
    if len({r["game_id"] for r in selected}) != len(selected):
        raise ValueError("Aparición NHL duplicada del mismo jugador")
    return selected


def checked_sum(rows, key):
    values = [row.get(key) for row in rows]
    return math.fsum(values) if values and all(value is not None for value in values) else None


def ratio(a, b, scale=1):
    return a / b * scale if a is not None and b is not None and b > 0 else None


def period(official, indexed, situation):
    rows, issues = [], []
    for original in official:
        money = indexed.get((original["player_id"], original["game_id"], SITUATIONS[situation]))
        same_context = money is not None and money["date"] == original["date"] and money["team"] == original["team"]
        if situation == "general":
            match, reason = comparable(original, money)
            record = dict(original)
            # Los contadores oficiales se conservan; no se completan ixG/intentos con datos incompatibles.
            for field in ("attempts", "ixg", "on_xgf", "on_xga", "off_xgf", "off_xga"):
                record[field] = money.get(field) if match else None
            if not match:
                issues.append({"game_id": original["game_id"], "reason": reason})
            if original.get("quality_issues"):
                issues.append({"game_id": original["game_id"], "reason": "official_fields_quarantined",
                               "details": original["quality_issues"]})
        elif same_context:
            record = dict(money)
        else:
            record = {"game_id": original["game_id"], "date": original["date"], "seconds": None}
            issues.append({"game_id": original["game_id"], "reason": "missing_or_mismatched_situation"})
        rows.append(record)
    keys = ("goals", "assists", "points", "shots", "attempts", "ixg", "seconds", "on_xgf", "on_xga", "off_xgf", "off_xga")
    totals = {key: checked_sum(rows, key) for key in keys}
    n = len(official)
    seconds = totals["seconds"]
    metrics = {key + "_per_appearance": ratio(totals[key], n) for key in ("goals", "assists", "points", "shots", "attempts")}
    metrics.update(toi_seconds_per_appearance=ratio(seconds, n), ixg_per60=ratio(totals["ixg"], seconds, 3600),
                   sog_per60=ratio(totals["shots"], seconds, 3600), attempts_per60=ratio(totals["attempts"], seconds, 3600))
    for prefix in ("on", "off"):
        a, b = totals[prefix + "_xgf"], totals[prefix + "_xga"]
        metrics[prefix + "_xgf_pct"] = ratio(a, a + b if a is not None and b is not None else None, 100)
    coverage = {key: sum(row.get(key) is not None for row in rows) for key in keys}
    return {"basis": "last_player_appearances_in_current_season_and_game_type", "situation": situation,
            "expected_game_ids": [r["game_id"] for r in official], "game_ids": [r["game_id"] for r in rows],
            "sample_appearances": n, "games_with_situation_time": sum((r.get("seconds") or 0) > 0 for r in rows),
            "sample_minutes": seconds / 60 if seconds is not None else None,
            "totals": totals, "metrics": metrics, "available_games_by_field": coverage,
            "coverage_verified": bool(n) and all(value == n for value in coverage.values()),
            "status": "no_sample" if not n else "partial" if any(value < n for value in coverage.values()) else "zero_minutes" if seconds == 0 else "available",
            "issues": issues,
            "note": "La ventana se elige por apariciones del jugador; incluye apariciones con cero minutos en esta situación. Las tasas /60 usan solo sus minutos."}


def frequencies(official):
    result = {}
    for key, lines in {"shots": [.5, 1.5, 2.5, 3.5, 4.5], "points": [.5, 1.5], "goals": [.5, 1.5], "assists": [.5, 1.5]}.items():
        valid = [row[key] for row in official if row.get(key) is not None]
        complete = bool(official) and len(valid) == len(official)
        result[key] = [{"line": line, "over_count": sum(value > line for value in valid) if complete else None,
                        "sample": len(official), "available_sample": len(valid), "coverage_verified": complete,
                        "observed_over_count": sum(value > line for value in valid) if valid else None,
                        "historical_frequency": ratio(sum(value > line for value in valid), len(official)) if complete else None,
                        "modeled_probability": None} for line in lines]
    return result


def player_report(player, official, indexed, times, cutoff, target):
    history = selected_history(official, player["id"], cutoff, target)
    result = {"player_id": player["id"], "name": player["name"], "position": player.get("position"),
              "headshot": player.get("headshot"), "number": player.get("number"), "periods": {}}
    for window, size in WINDOWS.items():
        chosen = history[-size:] if size else history
        situations = {situation: period(chosen, indexed, situation) for situation in SITUATIONS}
        usage_rows = []
        for appearance in chosen:
            row = times.get((appearance["player_id"], appearance["game_id"]))
            if row and row.get("teamAbbrev") == appearance["team"] and day(row["gameDate"]) == appearance["date"]:
                total = number(row.get("timeOnIce"))
                if total is not None and appearance.get("seconds") is not None and abs(total - appearance["seconds"]) <= 1:
                    usage_rows.append({"pp": number(row.get("ppTimeOnIce")), "pk": number(row.get("shTimeOnIce")), "ev": number(row.get("evTimeOnIce"))})
                    continue
            usage_rows.append({"pp": None, "pk": None, "ev": None})
        usage = {key + "_seconds_per_appearance": ratio(checked_sum(usage_rows, key), len(chosen)) for key in ("pp", "pk", "ev")}
        usage_counts = {key: sum(row.get(key) is not None for row in usage_rows) for key in ("pp", "pk", "ev")}
        result["periods"][window] = {"requested_appearances": size, "sample_appearances": len(chosen),
                                      "situations": situations, "official_usage": usage,
                                      "official_special_production": {key: checked_sum(chosen, key) for key in ("pp_goals", "pp_points", "pk_goals", "pk_points")},
                                      "official_usage_available_games": usage_counts,
                                      "usage_coverage_verified": bool(chosen) and all(n == len(chosen) for n in usage_counts.values()),
                                      "usage_definition": "PP/PK NHL incluyen todas las superioridades/inferioridades. EV no equivale exclusivamente a 5v5.",
                                      "frequencies": frequencies(chosen)}
    result["recent_games"] = [{key: row.get(key) for key in ("game_id", "date", "team", "opponent", "home_away", "goals", "assists", "points", "shots", "seconds")} for row in history[-10:]]
    result["official_quality_issues"] = [{"game_id": row["game_id"], "issues": row["quality_issues"],
                                         "raw_reported_values": row.get("raw_reported_values")} for row in history if row.get("quality_issues")]
    result["official_scoring_notes"] = [{"game_id": row["game_id"], "notes": row["scoring_notes"]}
                                         for row in history if row.get("scoring_notes")]
    result["teammate_specific_with_without"] = None
    result["on_off_definition"] = "Equipo con el jugador en hielo frente a cuando está en el banco; no es un cálculo con/sin un compañero concreto."
    return result


def historical_units(rows, team, team_games, cutoff, target):
    games = sorted({(r["date"], r["game_id"]) for r in team_games if r["date"] < cutoff and r["game_id"] != str(target)})
    result = {}
    for window, size in WINDOWS.items():
        chosen = games[-size:] if size else games
        ids = {gid for _, gid in chosen}
        expected_dates = {gid: date for date, gid in chosen}
        units = {}
        for row in rows:
            if row.get("playerTeam") != team or str(row.get("gameId")) not in ids or row.get("situation") != "5on5":
                continue
            uid = identifier(row["lineId"])
            if day(row["gameDate"]) != expected_dates[str(row["gameId"])]:
                raise ValueError("La fecha de la línea MoneyPuck no coincide con el partido oficial")
            unit = units.setdefault(uid, {"line_id": uid, "name": row.get("name"), "unit_type": row.get("position"), "records": []})
            unit["records"].append({"game_id": str(row["gameId"]), "seconds": number(row.get("icetime")),
                                    "xgf": number(row.get("xGoalsFor")), "xga": number(row.get("xGoalsAgainst")),
                                    "gf": number(row.get("goalsFor")), "ga": number(row.get("goalsAgainst")),
                                    "sog_for": number(row.get("shotsOnGoalFor")), "sog_against": number(row.get("shotsOnGoalAgainst"))})
        output = []
        for unit in units.values():
            records = unit.pop("records")
            if len({r["game_id"] for r in records}) != len(records):
                raise ValueError("Línea MoneyPuck duplicada en el mismo partido")
            totals = {key: checked_sum(records, key) for key in ("seconds", "xgf", "xga", "gf", "ga", "sog_for", "sog_against")}
            seconds = totals["seconds"]
            a, b = totals["xgf"], totals["xga"]
            unit.update(observed_game_ids=[r["game_id"] for r in records], sample_games=len(records),
                        sample_minutes=seconds / 60 if seconds is not None else None, totals=totals,
                        xgf_per60=ratio(a, seconds, 3600), xga_per60=ratio(b, seconds, 3600),
                        xgf_pct=ratio(a, a + b if a is not None and b is not None else None, 100))
            output.append(unit)
        result[window] = {"basis": "last_team_games_in_current_season_and_game_type", "team_game_ids": [gid for _, gid in chosen],
                          "team_sample_games": len(chosen), "situation": "5v5",
                          "units": sorted(output, key=lambda u: u["totals"]["seconds"] or 0, reverse=True),
                          "note": "Solo minutos realmente observados juntos. La ausencia de una fila no demuestra un cero. No se atribuye causalidad ni se aplica esta producción a una línea proyectada distinta."}
    return result
