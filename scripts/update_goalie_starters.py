"""Consulta el documento público de Daily Faceoff y conserva solo titulares."""
import json
from datetime import datetime, timezone
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from goalie_sources import UA, instant, stamp
from goalie_starters import build_starters, extract_page_props
from update_goalies import ROOT, write_atomic

DESTINATION = ROOT / "data/nhl/goalie_starters.json"


def main():
    schedule = json.loads((ROOT / "data/nhl/schedule.json").read_text())
    if schedule["date"] != datetime.now(ZoneInfo("America/Caracas")).date().isoformat():
        raise ValueError("El calendario no corresponde a hoy; ejecutar su actualización")
    old = json.loads(DESTINATION.read_text()) if DESTINATION.exists() else None
    stats_path = ROOT / "data/nhl/goalies.json"
    stats = json.loads(stats_path.read_text()) if stats_path.exists() else None
    upcoming = any(instant(game["startTimeUTC"]) > datetime.now(timezone.utc)
                   for game in schedule["games"])
    checked_at = None
    props = {"date": schedule["date"], "data": []}
    if upcoming:
        url = f"https://www.dailyfaceoff.com/starting-goalies/{schedule['date']}"
        request = Request(url, headers={"User-Agent": UA, "Accept": "text/html"})
        with urlopen(request, timeout=45) as response:
            content = response.read(4_000_001)
            if len(content) > 4_000_000:
                raise ValueError("Documento Daily Faceoff demasiado grande")
            props = extract_page_props(content.decode("utf-8"), schedule["date"])
            checked_at = stamp()
            print(f"Daily Faceoff: HTTP {response.status}; fecha={props['date']}; encuentros={len(props['data'])}")
    result = build_starters(schedule, props, stats, checked_at, previous=old)
    write_atomic(DESTINATION, result)
    labels = {"confirmed": "Confirmado", "projected": "Proyectado", "pending": "Pendiente"}
    for gid, pair in result["games"].items():
        if pair["status"] == "no_pregame_snapshot":
            print(f"{gid}: sin captura de titulares previa al inicio")
            continue
        for side in ("away", "home"):
            row = pair[side]
            print(f"{gid}/{row['abbrev']}: {row['goalie_name'] or 'Sin anuncio'} | "
                  f"{labels[row['status']]} | NHL id={row['player_id']} | "
                  f"identidad={row['identity_status']} | consulta={row['checked_at']} | "
                  f"fuente={row['source_name']} | congelado={pair['frozen']}")
            if row["status_reason"] or (row["status"] != "pending" and row["identity_status"] != "matched"):
                print(f"::warning::{gid}/{row['abbrev']}: revisar estado o identidad del anuncio")
        if pair["source_status"] != "ok":
            print(f"::warning::{gid}: falta un listado de titulares coincidente")
    print(f"goalie_starters.json guardado; cobertura={result['coverage_verified']}; "
          f"identidades={result['identity_verified']}")


if __name__ == "__main__":
    main()
