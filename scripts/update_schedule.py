import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
DESTINATION = ROOT / "data" / "nhl" / "schedule.json"
CARACAS = ZoneInfo("America/Caracas")


def main():
    today = datetime.now(CARACAS).date().isoformat()
    source = f"https://api-web.nhle.com/v1/schedule/{today}"

    request = Request(
        source,
        headers={
            "User-Agent": "SportsAnalyticsPro/1.0",
            "Accept": "application/json",
        },
    )

    with urlopen(request, timeout=45) as response:
        payload = json.load(response)

    week = payload.get("gameWeek")
    if not isinstance(week, list):
        raise ValueError("La respuesta NHL no contiene un calendario valido.")

    selected_day = next(
        (day for day in week if day.get("date") == today),
        None,
    )
    if selected_day is None:
        raise ValueError(f"La respuesta NHL no incluye la fecha {today}.")

    games = selected_day.get("games")
    if not isinstance(games, list):
        raise ValueError("La lista de partidos no es valida.")

    for game in games:
        if not all(
            key in game
            for key in ("id", "homeTeam", "awayTeam", "startTimeUTC")
        ):
            raise ValueError("Se recibio un partido incompleto.")

    games = [{**game, "gameDate": today} for game in games]
    games.sort(key=lambda game: game["startTimeUTC"])

    document = {
        "schema_version": 1,
        "date": today,
        "timezone": "America/Caracas",
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "source": source,
        "games": games,
    }

    DESTINATION.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=DESTINATION.parent,
            suffix=".tmp",
            delete=False,
        ) as temporary:
            temporary_path = Path(temporary.name)
            json.dump(document, temporary, ensure_ascii=False, indent=2)
            temporary.write("\n")

        os.replace(temporary_path, DESTINATION)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)

    print(f"Calendario guardado: {today} | {len(games)} partidos")


if __name__ == "__main__":
    main()
