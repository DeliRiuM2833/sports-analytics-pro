"""Diagnóstico de las tres diferencias; no altera datos."""
import os
from goalie_sources import (
    official_appearances, moneypuck_games, index_moneypuck
)

if os.environ.get("GITHUB_ACTIONS") != "true":
    raise SystemExit("Ejecutar desde GitHub Actions.")

wanted = {
    ("Tristan Jarry", "2026020176"),
    ("Karel Vejmelka", "2026020177"),
    ("Ville Husso", "2026020055"),
}
rows, nhl_meta = official_appearances(20262027)
mp_rows, mp_meta = moneypuck_games("2026")
indexed = index_moneypuck(mp_rows)

print("NHL consultada:", nhl_meta["checked_at"])
print("MoneyPuck Last-Modified:", mp_meta["last_modified"])

found = set()
for row in rows:
    key = (row["name"], row["game_id"])
    if key not in wanted:
        continue
    found.add(key)
    print(f"\n{row['name']} | partido {row['game_id']}")
    print(
        f"NHL | tiros={row['shots_against']} | "
        f"segundos={row['seconds']} | "
        f"goles={row['goals_against']}"
    )
    for sit in ("all", "5on5", "4on5"):
        source = indexed.get(
            (row["player_id"], row["game_id"], sit)
        )
        if source is None:
            print(f"MoneyPuck {sit}: fila ausente")
            continue
        print(
            f"MoneyPuck {sit} | tiros={source.get('ongoal')} | "
            f"segundos={source.get('icetime')} | "
            f"goles={source.get('goals')} | "
            f"xG={source.get('xGoals')}"
        )

if wanted - found:
    raise ValueError(f"Casos ausentes en NHL: {sorted(wanted - found)}")
print("\nDiagnóstico terminado; validaciones sin cambios.")
