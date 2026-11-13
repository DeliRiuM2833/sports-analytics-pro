"""Descargas paginadas y acotadas de apariciones individuales y datos MoneyPuck."""
import csv
import io
import json
import zipfile
from datetime import datetime, timezone
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from moneypuck_download import open_moneypuck
from player_metrics import MP_FIELDS, day, identifier, money_row, official_row

UA = "SportsAnalyticsPro/1.0"


class OfficialSourceError(ValueError):
    def __init__(self, message, report, row):
        super().__init__(message)
        self.details = {"report": report, "record": {key: row.get(key) for key in (
            "playerId", "gameId", "gameDate", "teamAbbrev", "skaterFullName", "gamesPlayed", "goals", "assists", "points", "shots", "timeOnIcePerGame")}}


def stamp():
    return datetime.now(timezone.utc).isoformat()


def request_json(url):
    request = Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urlopen(request, timeout=45) as response:
        raw = response.read(12_000_001)
        if len(raw) > 12_000_000:
            raise ValueError("La respuesta supera 12 MB")
        data = json.loads(raw)
        meta = {"url": response.geturl(), "checked_at": stamp(), "http_status": response.status}
    return data, meta


def fetch_nhl_report(report, season, game_type, wanted, fetch=request_json):
    if report not in {"summary", "timeonice"}:
        raise ValueError("Informe de jugadores no admitido")
    expected, start, seen, selected, team_games, pages = None, 0, set(), {}, {}, 0
    quality_issues = []
    started_at = stamp()
    while start < 200_000:
        query = urlencode({"isAggregate": "false", "isGame": "true", "start": start, "limit": 100,
                           "sort": json.dumps([{"property": "gameId", "direction": "ASC"}, {"property": "playerId", "direction": "ASC"}]),
                           "cayenneExp": f"seasonId={season} and gameTypeId={game_type}"})
        data, meta = fetch("https://api.nhle.com/stats/rest/en/skater/" + report + "?" + query)
        rows, total = data.get("data"), data.get("total")
        if not isinstance(rows, list) or type(total) is not int or total < 0:
            raise ValueError("Paginación NHL inválida")
        if expected is None:
            expected = total
        if total != expected:
            raise ValueError("El total NHL cambió durante la paginación; repetir la descarga")
        if len(rows) > 100 or (not rows and start < total):
            raise ValueError("Página NHL incompleta")
        for raw in rows:
            pid, gid = identifier(raw["playerId"]), identifier(raw["gameId"], 10)
            if not gid.startswith(str(season)[:4] + f"{game_type:02d}"):
                raise ValueError("NHL mezcló temporadas o fases")
            if (pid, gid) in seen:
                raise ValueError("Aparición NHL duplicada durante la paginación")
            seen.add((pid, gid))
            if report == "summary":
                team_games.setdefault(raw["teamAbbrev"], {})[gid] = {"game_id": gid, "date": day(raw["gameDate"])}
                if pid in wanted:
                    try:
                        row = official_row(raw, strict=False)
                    except (ValueError, TypeError, KeyError) as error:
                        raise OfficialSourceError(str(error), report, raw) from error
                    selected[(pid, gid)] = row
                    if row.get("quality_issues"):
                        quality_issues.append({"source": "NHL summary", "player_id": pid, "game_id": gid,
                                               "name": row.get("name"), "issues": row["quality_issues"],
                                               "raw_reported_values": row["raw_reported_values"]})
            elif pid in wanted:
                if raw.get("gamesPlayed") != 1:
                    raise ValueError("El informe de minutos no es por aparición")
                selected[(pid, gid)] = {key: raw.get(key) for key in ("playerId", "gameId", "gameDate", "teamAbbrev", "timeOnIce", "evTimeOnIce", "ppTimeOnIce", "shTimeOnIce")}
        start += len(rows)
        pages += 1
        if start >= total:
            if start != total:
                raise ValueError("El número de registros NHL no coincide con su total")
            meta.update(started_at=started_at, pages=pages, total_records=total, selected_records=len(selected),
                        pagination_verified=True, season=season, game_type=game_type,
                        counter_validation_scope="selected_roster_players", quality_issues=quality_issues)
            return selected, {team: list(games.values()) for team, games in team_games.items()}, meta
    raise ValueError("El informe NHL excedió el límite de paginación")


def fetch_money(category, season, game_type, wanted_players, wanted_teams):
    if category not in {"skaters", "lines"}:
        raise ValueError("Categoría MoneyPuck no admitida")
    year = str(season)[:4]
    url = f"https://peter-tanner.com/moneypuck/downloads/seasonPlayersSummary/{category}/{year}.zip"
    request = Request(url, headers={"User-Agent": UA, "Accept": "application/zip"})
    with open_moneypuck(request, timeout=90) as response:
        raw = response.read(60_000_001)
        if len(raw) > 60_000_000:
            raise ValueError("ZIP MoneyPuck superior a 60 MB")
        meta = {"url": response.geturl(), "checked_at": stamp(), "last_modified": response.headers.get("Last-Modified")}
    selected, errors, seen = {}, [], set()
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        members = [x for x in archive.infolist() if x.filename.lower().endswith(".csv")]
        if len(members) != 1 or members[0].file_size > 600_000_000:
            raise ValueError("Contenido MoneyPuck inesperado o demasiado grande")
        with archive.open(members[0]) as stream:
            reader = csv.DictReader(io.TextIOWrapper(stream, encoding="utf-8-sig"))
            required = {"gameId", "gameDate", "playerTeam", "situation", "playerId" if category == "skaters" else "lineId"}
            needed = set(MP_FIELDS.values()) if category == "skaters" else {"name", "position", "icetime", "xGoalsFor", "xGoalsAgainst", "goalsFor", "goalsAgainst", "shotsOnGoalFor", "shotsOnGoalAgainst"}
            missing = (required | needed) - set(reader.fieldnames or [])
            if missing:
                raise ValueError("Faltan columnas MoneyPuck: " + ", ".join(sorted(missing)))
            meta["columns"] = reader.fieldnames
            for row in reader:
                gid = str(row.get("gameId", ""))
                if not gid.startswith(year + f"{game_type:02d}"):
                    continue
                subject = row["playerId" if category == "skaters" else "lineId"]
                if category == "skaters" and (subject not in wanted_players or row["situation"] not in {"all", "5on5", "5on4", "4on5"}):
                    continue
                if category == "lines" and (row["playerTeam"] not in wanted_teams or row["situation"] != "5on5"):
                    continue
                key = (subject, gid, row["situation"])
                if key in seen:
                    raise ValueError("Registro MoneyPuck duplicado: " + str(key))
                seen.add(key)
                try:
                    if category == "skaters":
                        selected[key] = money_row(row)
                    else:
                        identifier(subject)
                        day(row["gameDate"])
                        selected[key] = {k: row.get(k) for k in required | needed}
                except (ValueError, TypeError, KeyError) as error:
                    errors.append({"subject_id": subject, "game_id": gid, "situation": row["situation"], "error": str(error)})
    meta.update(selected_records=len(selected), invalid_records=len(errors), read_to_end=True)
    return selected, errors, meta
