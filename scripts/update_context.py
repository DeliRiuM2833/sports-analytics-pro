import json
import os
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "nhl"
FINAL_STATES = {"FINAL", "OFF"}


def download(url):
    request = Request(url, headers={
        "User-Agent": "SportsAnalyticsPro/1.0",
        "Accept": "application/json",
    })
    with urlopen(request, timeout=45) as response:
        return json.load(response)


def eligible(game):
    return (
        game.get("gameScheduleState") != "PPD"
        and game.get("gameState") not in {"CNCL", "CANC"}
    )



def form_summary(target, team, schedule):
    completed = sorted(
        (
            game for game in schedule
            if eligible(game)
            and game.get("gameState") in FINAL_STATES
            and game.get("gameType") == target.get("gameType")
            and game["gameDate"] < target["gameDate"]
            and game["startTimeUTC"] < target["startTimeUTC"]
        ),
        key=lambda game: game["startTimeUTC"],
    )

    results = []
    for game in completed:
        at_home = game["homeTeam"]["id"] == team["id"]
        own = game["homeTeam"] if at_home else game["awayTeam"]
        rival = game["awayTeam"] if at_home else game["homeTeam"]
        scored = own.get("score")
        conceded = rival.get("score")

        if not isinstance(scored, int) or not isinstance(conceded, int):
            raise ValueError("Un partido finalizado no contiene marcador valido.")
        if scored == conceded:
            raise ValueError("Un partido finalizado tiene marcador empatado.")

        period = game.get("periodDescriptor", {}).get("periodType")
        result = (
            "W" if scored > conceded
            else "OT" if period in {"OT", "SO"}
            else "L"
        )

        results.append({
            "id": game["id"],
            "date": game["gameDate"],
            "opponent": rival["abbrev"],
            "home": at_home,
            "goals_for": scored,
            "goals_against": conceded,
            "result": result,
            "finish": period,
        })

    def summarize(games):
        wins = sum(game["result"] == "W" for game in games)
        losses = sum(game["result"] == "L" for game in games)
        overtime = sum(game["result"] == "OT" for game in games)
        points = wins * 2 + overtime

        return {
            "played": len(games),
            "wins": wins,
            "losses": losses,
            "ot_losses": overtime,
            "points": points,
            "points_pct": round(points / (2 * len(games)) * 100, 1)
                if games else None,
            "goals_for": sum(game["goals_for"] for game in games),
            "goals_against": sum(game["goals_against"] for game in games),
        }

    return {
        "reference_game_id": target["id"],
        "reference_start_time_utc": target["startTimeUTC"],
        "game_ids": [game["id"] for game in results],
        "overall": summarize(results),
        "home": summarize([game for game in results if game["home"]]),
        "away": summarize([game for game in results if not game["home"]]),
        "last5": summarize(results[-5:]),
        "last10": summarize(results[-10:]),
        "recent_games": list(reversed(results[-10:])),
    }



def timezone_change(previous, current):
    result = {
        "hours": None,
        "reference_time_utc": current.get("startTimeUTC"),
    }
    if not previous:
        return result

    origin = previous.get("venueTimezone")
    destination = current.get("venueTimezone")
    if not origin or not destination:
        return result

    try:
        reference = datetime.fromisoformat(
            current["startTimeUTC"].replace("Z", "+00:00")
        )
        before = reference.astimezone(ZoneInfo(origin)).utcoffset()
        after = reference.astimezone(ZoneInfo(destination)).utcoffset()
    except (KeyError, ValueError, TypeError, ZoneInfoNotFoundError):
        return result

    if before is not None and after is not None:
        result["hours"] = (after - before).total_seconds() / 3600

    return result

def calendar_context(target, team, schedule):
    games = sorted(
        (game for game in schedule if eligible(game)),
        key=lambda game: game["startTimeUTC"],
    )
    index = next(
        i for i, game in enumerate(games)
        if game["id"] == target["id"]
    )

    current = games[index]
    previous = games[index - 1] if index > 0 else None
    following = games[index + 1] if index + 1 < len(games) else None

    def at_home(game):
        return game["homeTeam"]["id"] == team["id"]

    def translated(value):
        return value if isinstance(value, str) else (value or {}).get("default")

    def venue(game):
        if not game:
            return None
        name = translated(game.get("venue"))
        host = game["homeTeam"]["abbrev"]
        return f"{host} · {name}" if name else host

    home = at_home(current)
    first = index
    last = index

    while first > 0 and at_home(games[first - 1]) == home:
        first -= 1
    while last + 1 < len(games) and at_home(games[last + 1]) == home:
        last += 1

    next_game = None
    if following:
        next_home = at_home(following)
        opponent = following["awayTeam"] if next_home else following["homeTeam"]
        next_game = {
            "id": following["id"],
            "date": following["gameDate"],
            "start_time_utc": following["startTimeUTC"],
            "opponent": opponent["abbrev"],
            "home": next_home,
            "venue": venue(following),
        }

    return {
        "timezone_change": timezone_change(previous, current),
        "previous_venue": venue(previous),
        "current_venue": venue(current),
        "sequence_home": home,
        "sequence_position": index - first + 1,
        "sequence_length": last - first + 1,
        "next_game": next_game,
    }

def team_context(target, team, schedule):
    target_date = date.fromisoformat(target["gameDate"])
    prior = sorted(
        (
            game for game in schedule
            if eligible(game)
            and game["gameDate"] < target["gameDate"]
            and game["startTimeUTC"] < target["startTimeUTC"]
        ),
        key=lambda game: game["startTimeUTC"],
    )

    previous = prior[-1] if prior else None
    rest_days = None
    previous_info = None

    if previous is not None:
        gap = (
            target_date - date.fromisoformat(previous["gameDate"])
        ).days
        rest_days = max(0, gap - 1)

        was_home = previous["homeTeam"]["id"] == team["id"]
        own = previous["homeTeam"] if was_home else previous["awayTeam"]
        rival = previous["awayTeam"] if was_home else previous["homeTeam"]

        result = None
        if previous.get("gameState") in FINAL_STATES:
            own_score = own.get("score")
            rival_score = rival.get("score")
            if isinstance(own_score, int) and isinstance(rival_score, int):
                outcome = "V" if own_score > rival_score else "D"
                period = previous.get("periodDescriptor", {}).get("periodType")
                suffix = f" ({period})" if period in {"OT", "SO"} else ""
                result = f"{outcome} {own_score}–{rival_score}{suffix}"

        previous_info = {
            "id": previous["id"],
            "date": previous["gameDate"],
            "opponent": rival["abbrev"],
            "venue": "local" if was_home else "visitante",
            "result": result,
            "state": previous.get("gameState"),
        }

    counts = {}
    for window in (4, 6, 7, 14):
        counts[str(window)] = sum(
            1 for game in schedule
            if eligible(game)
            and 0 <= (
                target_date - date.fromisoformat(game["gameDate"])
            ).days < window
        )

    return {
        "calendar": calendar_context(target, team, schedule),
        "form": form_summary(target, team, schedule),
        "team_id": team["id"],
        "abbrev": team["abbrev"],
        "rest_days": rest_days,
        "back_to_back": rest_days == 0 if rest_days is not None else None,
        "previous_game": previous_info,
        "games_in_days": counts,
        "three_in_four": counts["4"] >= 3,
        "four_in_six": counts["6"] >= 4,
    }


def main():
    schedule = json.loads(
        (DATA / "schedule.json").read_text(encoding="utf-8")
    )
    cache = {}
    contexts = {}

    for game in schedule["games"]:
        pair = {}
        for side in ("awayTeam", "homeTeam"):
            team = game[side]
            key = (team["abbrev"], game["season"])

            if key not in cache:
                url = (
                    "https://api-web.nhle.com/v1/club-schedule-season/"
                    f"{key[0]}/{key[1]}"
                )
                payload = download(url)
                matches = payload.get("games")
                if not isinstance(matches, list) or not matches:
                    raise ValueError(f"Calendario de equipo no valido: {key[0]}")
                if not any(item.get("id") == game["id"] for item in matches):
                    raise ValueError(f"El calendario de {key[0]} no incluye el partido.")
                cache[key] = matches

            pair["away" if side == "awayTeam" else "home"] = team_context(
                game, team, cache[key]
            )

        contexts[str(game["id"])] = pair

    document = {
        "schema_version": 1,
        "date": schedule["date"],
        "schedule_updated_at": schedule["updated_at"],
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "source": "NHL",
        "basis": "Calendario previo al encuentro; carga incluye el partido seleccionado",
        "games": contexts,
    }

    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=DATA,
            suffix=".tmp", delete=False
        ) as temporary:
            temporary_path = Path(temporary.name)
            json.dump(document, temporary, ensure_ascii=False, indent=2)
            temporary.write("\n")
        os.replace(temporary_path, DATA / "context.json")
    finally:
        if temporary_path:
            temporary_path.unlink(missing_ok=True)

    print(f"Contexto guardado: {len(contexts)} partidos")


if __name__ == "__main__":
    main()
