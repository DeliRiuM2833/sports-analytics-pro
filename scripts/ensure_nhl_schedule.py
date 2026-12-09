"""Refresh yesterday's NHL calendar before the live pipeline consumes it."""
from datetime import datetime
import json
from pathlib import Path

from update_schedule import CARACAS, DESTINATION, main as update_schedule


def matches_day(path, day):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return (isinstance(data, dict) and data.get("schema_version") == 1
            and data.get("date") == day and isinstance(data.get("games"), list)
            and all(isinstance(g, dict) and g.get("gameDate") == day for g in data["games"]))


def ensure_today(path, refresh, today=lambda: datetime.now(CARACAS).date().isoformat()):
    for _ in range(2):
        day = today()
        if matches_day(path, day):
            if day == today():
                return
            continue
        refresh()
        current = today()
        if matches_day(path, current) and current == today():
            return
        if day == current:
            break
    raise ValueError("La captura NHL válida para la fecha de Caracas no está disponible.")


if __name__ == "__main__":
    ensure_today(Path(DESTINATION), update_schedule)
