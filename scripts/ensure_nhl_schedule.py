"""Ensure a recent NHL calendar before the live pipeline consumes it."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

from update_schedule import CARACAS, DESTINATION, main as update_schedule

# Give the rest of the live job time before the registry's three-hour limit.
MAX_AGE = timedelta(hours=2, minutes=30)
FUTURE_TOLERANCE = timedelta(seconds=5)


def is_ready(path, now):
    day = now.astimezone(CARACAS).date().isoformat()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if (not isinstance(data, dict) or data.get("schema_version") != 1
                or data.get("date") != day or not isinstance(data.get("games"), list)
                or not all(isinstance(g, dict) and g.get("gameDate") == day for g in data["games"])):
            return False
        updated_at = datetime.fromisoformat(data["updated_at"])
        if updated_at.utcoffset() is None:
            return False
    except (OSError, KeyError, ValueError, TypeError):
        return False
    return -FUTURE_TOLERANCE <= now - updated_at <= MAX_AGE


def ensure_today(path, refresh, now=lambda: datetime.now(timezone.utc)):
    for _ in range(2):
        before = now()
        if is_ready(path, before):
            if is_ready(path, now()):
                return
            continue
        refresh()
        after = now()
        if is_ready(path, after) and is_ready(path, now()):
            return
        if before.astimezone(CARACAS).date() == after.astimezone(CARACAS).date():
            break
    raise ValueError("La captura NHL válida y reciente para la fecha de Caracas no está disponible.")


if __name__ == "__main__":
    ensure_today(Path(DESTINATION), update_schedule)
