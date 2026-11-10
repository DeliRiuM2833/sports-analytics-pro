import json
import os
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "nhl"


def main():
    schedule = json.loads(
        (DATA / "schedule.json").read_text(encoding="utf-8")
    )
    cutoff = (
        date.fromisoformat(schedule["date"]) - timedelta(days=1)
    ).isoformat()

    source = f"https://api-web.nhle.com/v1/standings/{cutoff}"
    request = Request(source, headers={
        "User-Agent": "SportsAnalyticsPro/1.0",
        "Accept": "application/json",
    })

    with urlopen(request, timeout=45) as response:
        payload = json.load(response)

    standings = payload.get("standings")
    if not isinstance(standings, list) or not standings:
        raise ValueError("La NHL no devolvio una clasificacion valida.")

    required = (
        "teamAbbrev", "conferenceName", "divisionName",
        "conferenceSequence", "divisionSequence",
        "points", "gamesPlayed", "seasonId",
    )
    seasons = {game["season"] for game in schedule["games"]}
    seen = set()

    for team in standings:
        if any(key not in team for key in required):
            raise ValueError("Un equipo tiene datos de clasificacion incompletos.")

        abbreviation = team["teamAbbrev"]
        if isinstance(abbreviation, dict):
            abbreviation = abbreviation.get("default")

        if not abbreviation or abbreviation in seen:
            raise ValueError("La clasificacion contiene equipos invalidos o repetidos.")
        seen.add(abbreviation)

        if seasons and team["seasonId"] not in seasons:
            raise ValueError("La clasificacion pertenece a otra temporada.")

        actual_date = str(team.get("date", ""))[:10]
        if actual_date != cutoff:
            raise ValueError(
                f"Fecha inesperada para {abbreviation}: {actual_date}; "
                f"se esperaba {cutoff}."
            )

    document = {
        "schema_version": 1,
        "date": schedule["date"],
        "as_of_date": cutoff,
        "schedule_updated_at": schedule["updated_at"],
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "source": source,
        "standings": standings,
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
        os.replace(temporary_path, DATA / "standings.json")
    finally:
        if temporary_path:
            temporary_path.unlink(missing_ok=True)

    print(f"Clasificacion guardada: corte {cutoff} | {len(standings)} equipos")


if __name__ == "__main__":
    main()
