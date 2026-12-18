"""Lecturas acotadas de las fuentes públicas verificadas de porteros."""
import csv
import io
import json
import zipfile
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from goalie_metrics import FIELDS, SITUATIONS, game_date, number
from moneypuck_download import open_moneypuck

UA = "SportsAnalyticsPro/1.0"


class NhlSourceUnavailable(Exception):
    """La API de estadísticas de la NHL no respondió o rechazó la consulta.

    Solo cubre fallos de transporte/HTTP de la fuente. Los errores de
    datos o de validación siguen propagándose y fallando en rojo.
    """


def stamp():
    return datetime.now(timezone.utc).isoformat()


def instant(value):
    result = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise ValueError("La fecha debe incluir zona horaria")
    return result


def identifier(value, length=None):
    text = str(value)
    if not text.isdigit() or (length and len(text) != length):
        raise ValueError(f"Identificador inválido: {text}")
    return text


def request_json(url):
    request = Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urlopen(request, timeout=45) as response:
        raw = response.read(10_000_001)
        if len(raw) > 10_000_000:
            raise ValueError("Respuesta NHL demasiado grande")
        value = json.loads(raw)
        metadata = {"url": response.geturl(), "checked_at": stamp()}
    return value, metadata


def official_appearances(season, game_type=2, fetch=request_json):
    """Todas las páginas; las filas de muestra del diagnóstico no bastan."""
    rows, seen, expected_total, pages = [], {}, None, 0
    for offset in range(0, 100_000, 100):
        query = urlencode({
            "isAggregate": "false", "isGame": "true", "start": offset,
            "limit": 100,
            "sort": json.dumps([
                {"property": "gameId", "direction": "ASC"},
                {"property": "playerId", "direction": "ASC"},
            ]),
            "cayenneExp": f"seasonId={season} and gameTypeId={game_type}",
        })
        try:
            payload, metadata = fetch(
                "https://api.nhle.com/stats/rest/en/goalie/summary?" + query
            )
        except (HTTPError, URLError, TimeoutError, ConnectionError) as error:
            raise NhlSourceUnavailable(
                f"NHL no respondió o rechazó la consulta (goalie/summary): {error}"
            ) from error
        total = payload.get("total")
        batch = payload.get("data")
        if type(total) is not int or total < 0 or not isinstance(batch, list):
            raise ValueError("Paginación NHL inválida")
        if expected_total is None:
            expected_total = total
        if total != expected_total:
            raise ValueError("El total NHL cambió durante la paginación; repetir la consulta")
        if len(batch) > 100 or (not batch and len(rows) < total):
            raise ValueError("Página NHL incompleta")
        for original in batch:
            row = normalize_official(original)
            key = (row["player_id"], row["game_id"])
            if key in seen:
                raise ValueError(
                    f"Aparición NHL duplicada: {key} (offsets {seen[key]} y {offset})"
                )
            if row["game_id"][:6] != str(season)[:4] + f"{game_type:02d}":
                raise ValueError("NHL mezcló temporadas o fases")
            seen[key] = offset
            rows.append(row)
        pages += 1
        if len(rows) >= total:
            if len(rows) != total:
                raise ValueError("El número de filas NHL no coincide con su total")
            metadata.update(total=total, pages=pages, season=season, game_type=game_type)
            return rows, metadata
    raise ValueError("La paginación NHL superó el límite")


def normalize_official(row):
    values = {}
    for field in ("gamesPlayed", "gamesStarted", "timeOnIce", "shotsAgainst", "goalsAgainst"):
        value = number(row, field)
        if value is None or not value.is_integer():
            raise ValueError(f"Falta contador entero NHL: {field}")
        values[field] = int(value)
    if values["gamesPlayed"] != 1 or values["gamesStarted"] not in (0, 1):
        raise ValueError("El registro NHL no representa una aparición individual")
    if values["goalsAgainst"] > values["shotsAgainst"]:
        raise ValueError("Contadores NHL incompatibles")
    return {
        "player_id": identifier(row["playerId"]),
        "game_id": identifier(row["gameId"], 10),
        "date": game_date(row["gameDate"]),
        "name": str(row["goalieFullName"]),
        "team": str(row["teamAbbrev"]),
        "opponent": str(row["opponentTeamAbbrev"]),
        "home_or_away": str(row["homeRoad"]),
        "started": bool(values["gamesStarted"]),
        "seconds": values["timeOnIce"],
        "shots_against": values["shotsAgainst"],
        "goals_against": values["goalsAgainst"],
    }


def moneypuck_games(year):
    url = ("https://peter-tanner.com/moneypuck/downloads/"
           f"seasonPlayersSummary/goalies/{year}.zip")
    request = Request(url, headers={"User-Agent": UA, "Accept": "application/zip"})
    with open_moneypuck(request, timeout=90) as response:
        raw = response.read(25_000_001)
        if len(raw) > 25_000_000:
            raise ValueError("ZIP MoneyPuck supera 25 MB")
        metadata = {
            "url": response.geturl(), "checked_at": stamp(),
            "last_modified": response.headers.get("Last-Modified"),
        }
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        member = archive.getinfo(f"{year}.csv")
        if member.file_size > 100_000_000:
            raise ValueError("CSV MoneyPuck supera 100 MB")
        with archive.open(member) as stream:
            reader = csv.DictReader(io.TextIOWrapper(stream, encoding="utf-8-sig"))
            required = {"playerId", "gameId", "gameDate", "situation", *FIELDS}
            if not required.issubset(reader.fieldnames or []):
                raise ValueError("Faltan columnas MoneyPuck")
            rows = [row for row in reader if row["situation"] in SITUATIONS]
    metadata["records"] = len(rows)
    return rows, metadata


def index_moneypuck(rows):
    indexed = {}
    for original in rows:
        row = dict(original)
        pid, gid = identifier(row["playerId"]), identifier(row["gameId"], 10)
        situation = row["situation"]
        if situation not in SITUATIONS:
            continue
        key = (pid, gid, situation)
        if key in indexed:
            raise ValueError(f"Duplicado MoneyPuck: {key}")
        row["gameDate"] = game_date(row["gameDate"])
        for field in FIELDS:
            number(row, field)  # Ausentes se conservan como tales.
        goals, shots, seconds = (number(row, k) for k in ("goals", "ongoal", "icetime"))
        if goals is not None and shots is not None and goals > shots:
            raise ValueError(f"Goles superiores a tiros MoneyPuck: {key}")
        if seconds == 0 and any((number(row, f) or 0) > 0 for f in ("xGoals", "goals", "ongoal")):
            raise ValueError(f"Contadores positivos sin tiempo: {key}")
        indexed[key] = row
    return indexed


def roster(team, season):
    if not team.isalpha() or not 2 <= len(team) <= 3:
        raise ValueError("Código NHL inválido")
    url = f"https://api-web.nhle.com/v1/roster/{team}/{season}"
    payload, metadata = request_json(url)
    source = payload.get("goalies")
    if not isinstance(source, list) or not source:
        raise ValueError(f"La plantilla NHL de {team} no incluye porteros")
    result, seen = [], set()
    for entry in source:
        pid = identifier(entry["id"])
        if pid in seen or entry.get("positionCode") != "G":
            raise ValueError("Plantilla de porteros inválida o duplicada")
        seen.add(pid)
        def label(value):
            return value if isinstance(value, str) else value.get("default", "")
        name = " ".join((label(entry["firstName"]), label(entry["lastName"]))).strip()
        if not name:
            raise ValueError("Portero NHL sin nombre")
        result.append({"id": pid, "name": name, "headshot": entry.get("headshot"),
                       "sweater_number": entry.get("sweaterNumber")})
    return result, metadata
