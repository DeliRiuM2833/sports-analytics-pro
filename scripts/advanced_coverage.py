"""Valida MoneyPuck con el historial NHL preparado en context.json."""

import json
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WINDOWS = {"season": None, "last10": 10, "last5": 5}


def instant(value):
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise ValueError("Fecha de referencia sin zona horaria.")
    return result


def verify_coverage(data, schedule, context=None):
    if context is None:
        context = json.loads(
            (ROOT / "data/nhl/context.json").read_text()
        )
    if context.get("date") != schedule["date"]:
        raise ValueError("El contexto corresponde a otra jornada.")

    complete = True

    for game in schedule["games"]:
        gid = str(game["id"])
        reference = context.get("games", {}).get(gid)
        if not isinstance(reference, dict):
            raise ValueError(f"Falta contexto para {gid}.")

        for side in ("away", "home"):
            team = game[f"{side}Team"]
            source = reference.get(side, {})
            if source.get("team_id") != team["id"]:
                raise ValueError(
                    f"El equipo del contexto no coincide: {gid}/{side}."
                )

            form = source.get("form", {})
            ids = form.get("game_ids")
            if not isinstance(ids, list):
                raise ValueError(
                    "Falta el historial completo; actualizar contexto."
                )

            expected = [str(value) for value in ids]

            if str(form.get("reference_game_id")) != gid:
                raise ValueError(
                    "La referencia del historial corresponde a otro partido."
                )
            if (
                instant(form["reference_start_time_utc"])
                != instant(game["startTimeUTC"])
            ):
                raise ValueError(
                    "El horario de corte del contexto cambió."
                )
            if (
                len(expected) != len(set(expected))
                or gid in expected
            ):
                raise ValueError(
                    "Historial duplicado o con el partido analizado incluido."
                )
            if any(
                len(value) != 10
                or not value.isdigit()
                or value[:6] != gid[:6]
                for value in expected
            ):
                raise ValueError(
                    "El historial mezcla temporadas o fases."
                )
            if (
                len(expected)
                != form.get("overall", {}).get("played")
            ):
                raise ValueError(
                    "El historial no coincide con los partidos disputados."
                )

            recent = form.get("recent_games")
            if (
                not isinstance(recent, list)
                or [
                    str(item["id"])
                    for item in reversed(recent)
                ] != expected[-10:]
            ):
                raise ValueError(
                    "El orden del historial no coincide con los últimos 10."
                )

            for name, size in WINDOWS.items():
                wanted = expected[-size:] if size else expected
                period = data["games"][gid][side]["periods"][name]
                received = list(period["game_ids"])
                wanted_set = set(wanted)
                received_set = set(received)
                missing = sorted(wanted_set - received_set)
                extra = sorted(received_set - wanted_set)
                valid = not missing and not extra

                period.update({
                    "coverage_verified": valid,
                    "expected_games": len(wanted),
                    "expected_game_ids": wanted,
                    "missing_game_ids": missing,
                    "unexpected_game_ids": extra,
                })

                if not valid:
                    complete = False
                    period["source_game_ids"] = received
                    period["game_ids"] = [
                        value for value in wanted
                        if value in received_set
                    ]
                    period["sample_games"] = len(period["game_ids"])

                    for field in (
                        "sample_minutes", "first_game_date",
                        "last_game_date", "totals",
                    ):
                        period[field] = None

                    period["metrics"] = dict.fromkeys(
                        period["metrics"]
                    )
                    period["warnings"].append(
                        "La muestra no coincide con el historial NHL: "
                        f"{len(missing)} partidos faltantes y "
                        f"{len(extra)} fuera de la ventana."
                    )

    data["coverage_verified"] = complete
    data["coverage_reference"] = "Historial NHL de context.json"
    data["coverage_reference_updated_at"] = context.get("updated_at")
    data["coverage_note"] = (
        "Muestras contrastadas con el historial prepartido NHL."
        if complete else
        "Hay ventanas incompletas; sus métricas no están disponibles."
    )
