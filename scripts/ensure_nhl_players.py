"""Asegurar rendimiento individual de hoy antes de que el modelo lo consuma.

El modelo descarta players.json si su fecha no es la del partido
(pregame_evidence: different_date). El workflow diario y el de reintentos
publican jugadores, pero si se atrasan o quedan en cola detrás del workflow
en vivo, la captura del modelo corre sin datos de jugadores. Este paso,
dentro del propio workflow en vivo y antes del registro del modelo,
actualiza jugadores solo cuando falta la captura de hoy para partidos que
aún no empiezan. Si la actualización falla, avisa y deja seguir el resto
del pipeline; el próximo ciclo en vivo lo reintenta.
"""
from datetime import datetime, timezone
import json
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
SCHEDULE = ROOT / "data/nhl/schedule.json"
PLAYERS = ROOT / "data/nhl/players.json"
CARACAS = ZoneInfo("America/Caracas")
NEW_YORK = ZoneInfo("America/New_York")
BLOCKED = {"LIVE", "CRIT", "FINAL", "OFF"}


def instant(value):
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def is_ready(schedule, players, now):
    """True si players.json ya trae captura de hoy para los partidos futuros."""
    if not isinstance(schedule, dict) or schedule.get("date") != now.astimezone(CARACAS).date().isoformat():
        return False
    games = schedule.get("games")
    if not isinstance(games, list):
        return False
    future = [g for g in games if isinstance(g, dict)
              and g.get("gameState") not in BLOCKED
              and now < instant(g["startTimeUTC"])]
    if not future:
        return True  # Nada prepartido que capturar; no descargar de más.
    if (not isinstance(players, dict) or players.get("schema_version") != 1
            or players.get("mode") != "production"
            or players.get("date") != schedule["date"]
            or not isinstance(players.get("games"), dict)):
        return False
    for game in future:
        pair = players["games"].get(str(game["id"]))
        if not isinstance(pair, dict) or pair.get("status") != "pregame_snapshot":
            return False
        if str(pair.get("game_id")) != str(game["id"]) or pair.get("start_time_utc") != game["startTimeUTC"]:
            return False
        cutoff = instant(game["startTimeUTC"]).astimezone(NEW_YORK).date().isoformat()
        if pair.get("cutoff_date") != cutoff or pair.get("cutoff_exclusive") is not True:
            return False
        try:
            if instant(pair["observed_at"]) >= instant(game["startTimeUTC"]):
                return False
        except (KeyError, TypeError, ValueError):
            return False
        for side in ("away", "home"):
            team = pair.get(side)
            if (not isinstance(team, dict) or team.get("team_id") != game[side + "Team"]["id"]
                    or not team.get("players")):
                return False
    return True


def _load(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def ensure_players(schedule_path, players_path, refresh, now=lambda: datetime.now(timezone.utc)):
    schedule = _load(schedule_path)
    if schedule is None or schedule.get("date") != now().astimezone(CARACAS).date().isoformat():
        print("::warning::Calendario NHL no es de hoy; no se actualiza rendimiento individual en este ciclo.")
        return False
    if is_ready(schedule, _load(players_path), now()):
        print("Rendimiento individual de hoy ya está publicado; el modelo puede usarlo.")
        return True
    print("Falta rendimiento individual de hoy; actualizándolo antes del modelo.")
    try:
        refresh()
    except Exception as error:  # No bloquear titulares/modelo por un fallo de fuente.
        print(f"::warning::No se pudo actualizar rendimiento individual ({error}); se reintenta en el próximo ciclo.")
        return False
    ready = is_ready(schedule, _load(players_path), now())
    if ready:
        print("Rendimiento individual de hoy listo antes del modelo.")
    else:
        print("::warning::Rendimiento individual sigue sin captura válida de hoy; se reintenta en el próximo ciclo.")
    return ready


if __name__ == "__main__":
    from update_players import main as update_players

    ensure_players(SCHEDULE, PLAYERS, update_players)
