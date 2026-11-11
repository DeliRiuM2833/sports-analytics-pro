"""Ventanas de apariciones y métricas desde contadores reales."""
import math
from datetime import date

PERIODS = {"season": None, "last10": 10, "last5": 5}
SITUATIONS = ("all", "5on5", "4on5")
FIELDS = ("icetime", "xGoals", "goals", "ongoal")


def number(row, field):
    value = row.get(field) if row is not None else None
    if value is None or (
        isinstance(value, str) and not value.strip()
    ):
        return None
    result = float(value)
    if not math.isfinite(result) or result < 0:
        raise ValueError(f"Contador inválido: {field}={value!r}")
    return result


def game_date(value):
    value = str(value)
    if len(value) == 8 and value.isdigit():
        value = f"{value[:4]}-{value[4:6]}-{value[6:]}"
    return date.fromisoformat(value).isoformat()


def ratio(numerator, denominator, scale=1):
    if numerator is None or denominator is None or denominator <= 0:
        return None
    return numerator / denominator * scale


def aggregate(game_ids, indexed, situation):
    rows = [indexed.get((gid, situation)) for gid in game_ids]
    missing_ids = [
        gid for gid, row in zip(game_ids, rows) if row is None
    ]
    missing_fields = {}
    for gid, row in zip(game_ids, rows):
        if row is not None:
            absent = [
                key for key in FIELDS if number(row, key) is None
            ]
            if absent:
                missing_fields[gid] = absent

    totals = {}
    for key in FIELDS:
        values = [number(row, key) for row in rows]
        totals[key] = (
            None if any(value is None for value in values)
            else math.fsum(values)
        )

    seconds = totals["icetime"]
    xga, goals, shots = (
        totals[key] for key in ("xGoals", "goals", "ongoal")
    )
    if goals is not None and shots is not None and goals > shots:
        raise ValueError("Los goles recibidos superan los tiros a puerta")

    gsax = (
        xga - goals
        if xga is not None and goals is not None else None
    )
    saves = (
        shots - goals
        if shots is not None and goals is not None else None
    )
    metrics = {
        "gsax": gsax,
        "gsax_per60": ratio(gsax, seconds, 3600),
        "sv_pct": ratio(saves, shots, 100),
        "gaa": ratio(goals, seconds, 3600),
        "xga_per60": ratio(xga, seconds, 3600),
    }

    if not game_ids:
        status = "no_appearances"
    elif len(missing_ids) == len(game_ids):
        status = "missing"
    elif missing_ids or missing_fields:
        status = "partial"
    elif seconds == 0:
        status = "no_participation"
    else:
        status = "ok"

    if seconds == 0 or not game_ids:
        metrics = dict.fromkeys(metrics)

    return {
        "status": status,
        "game_ids": list(game_ids),
        "rows_available": sum(row is not None for row in rows),
        "situation_appearances": sum(
            number(row, "icetime") is not None
            and number(row, "icetime") > 0
            for row in rows
        ),
        "missing_game_ids": missing_ids,
        "missing_fields": missing_fields,
        "sample_minutes": ratio(seconds, 60),
        "totals": totals,
        "metrics": metrics,
    }


def build_periods(rows, player_id, cutoff_date, target_game_id):
    """Corte exclusivo por fecha; mismas apariciones en cada situación."""
    cutoff = game_date(cutoff_date)
    player_id, target = str(player_id), str(target_game_id)

    if len(target) != 10 or not target.isdigit():
        raise ValueError("Identificador de encuentro inválido")

    indexed = {}
    for original in rows:
        if str(original.get("playerId")) != player_id:
            continue

        situation = original.get("situation")
        if situation not in SITUATIONS:
            continue

        gid = str(original["gameId"])
        if len(gid) != 10 or not gid.isdigit():
            raise ValueError(f"Identificador de partido inválido: {gid}")

        if gid == target or gid[:6] != target[:6]:
            continue

        played = game_date(original["gameDate"])
        if played >= cutoff:
            continue

        key = (gid, situation)
        if key in indexed:
            raise ValueError(
                f"Registro duplicado: {player_id}, {key}"
            )
        indexed[key] = dict(original, gameDate=played)

    appearances = []
    for (gid, situation), row in indexed.items():
        if situation != "all":
            continue

        seconds = number(row, "icetime")
        if seconds is None:
            raise ValueError(
                f"Faltan minutos para identificar la aparición: {gid}"
            )
        if seconds > 0:
            appearances.append(row)

    appearances.sort(
        key=lambda row: (row["gameDate"], str(row["gameId"])),
        reverse=True,
    )

    periods = {}
    for name, requested in PERIODS.items():
        selected = appearances[:requested] if requested else appearances
        ids = [str(row["gameId"]) for row in selected]
        periods[name] = {
            "sample_games": len(ids),
            "requested_games": requested,
            "small_sample": len(ids) < 10,
            "window_satisfied": (
                requested is None or len(ids) >= requested
            ),
            "game_ids": ids,
            "first_game_date": (
                selected[-1]["gameDate"] if selected else None
            ),
            "last_game_date": (
                selected[0]["gameDate"] if selected else None
            ),
            "situations": {
                situation: aggregate(ids, indexed, situation)
                for situation in SITUATIONS
            },
        }

    return periods
