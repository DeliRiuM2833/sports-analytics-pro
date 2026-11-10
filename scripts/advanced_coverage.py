"""Contrasta las muestras de MoneyPuck con el calendario oficial NHL."""

import json
import urllib.request
from datetime import datetime

WINDOWS = {"season": None, "last10": 10, "last5": 5}


def instant(value):
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise ValueError("Fecha NHL sin zona horaria.")
    return result


def reference_games(game, team):
    year = int(str(game["id"])[:4])
    season = f"{year}{year + 1}"
    url = (
        "https://api-web.nhle.com/v1/club-schedule-season/"
        f"{team['abbrev']}/{season}"
    )
    with urllib.request.urlopen(url, timeout=45) as response:
        payload = json.load(response)

    games = payload.get("games")
    if not isinstance(games, list) or not games:
        raise ValueError(
            f"Calendario NHL vacío o inválido: {team['abbrev']}"
        )

    result = []
    seen = set()
    for item in games:
        gid = str(item["id"])
        if int(team["id"]) not in {
            int(item["awayTeam"]["id"]),
            int(item["homeTeam"]["id"]),
        }:
            raise ValueError("El calendario NHL contiene otro equipo.")
        if not gid.startswith(str(year)):
            raise ValueError(
                "El calendario NHL pertenece a otra temporada."
            )
        if gid in seen:
            raise ValueError(f"Partido NHL duplicado: {gid}")
        seen.add(gid)

        if (
            item.get("gameState") in ("OFF", "FINAL")
            and int(item["gameType"]) == int(str(game["id"])[4:6])
        ):
            result.append((
                instant(item["startTimeUTC"]), gid
            ))

    return sorted(result)


def verify_coverage(data, schedule, loader=reference_games):
    cache = {}
    complete = True

    for game in schedule["games"]:
        gid = str(game["id"])
        pair = data["games"][gid]
        cutoff = instant(game["startTimeUTC"])

        for side in ("away", "home"):
            team = game[f"{side}Team"]
            key = (gid[:4], int(team["id"]))
            if key not in cache:
                cache[key] = loader(game, team)

            expected = [
                candidate
                for start, candidate in cache[key]
                if start < cutoff and candidate != gid
            ]

            for name, size in WINDOWS.items():
                wanted = expected[-size:] if size else expected
                period = pair[side]["periods"][name]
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
                        x for x in wanted if x in received_set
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
                        "La muestra no coincide con el calendario NHL: "
                        f"{len(missing)} partidos faltantes y "
                        f"{len(extra)} fuera de la ventana."
                    )

    data["coverage_verified"] = complete
    data["coverage_reference"] = (
        "NHL: calendario de temporada por equipo"
    )
    data["coverage_note"] = (
        "Muestras contrastadas con los partidos finalizados de la NHL."
        if complete else
        "Hay ventanas incompletas; sus métricas no están disponibles."
    )
