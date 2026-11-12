"""Contrasta ESPN/DFO y consulta NHL; no infiere titulares de rankings."""
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from goalie_consensus import build_consensus
from goalie_sources import UA, instant, stamp
from goalie_starters import extract_page_props
from update_goalies import ROOT, write_atomic

DESTINATION = ROOT / "data/nhl/goalie_starters.json"


def fetch(provider, url, day=None):
    meta = {"provider": provider, "url": url, "checked_at": None, "status": "error"}
    try:
        html = provider == "Daily Faceoff"
        request = Request(url, headers={"User-Agent": UA, "Accept": "text/html" if html else "application/json"})
        with urlopen(request, timeout=45) as response:
            raw = response.read(10_000_001)
            if len(raw) > 10_000_000:
                raise ValueError("La respuesta supera 10 MB")
            payload = extract_page_props(raw.decode("utf-8"), day) if html else json.loads(raw)
            if not isinstance(payload, dict):
                raise ValueError("Formato de respuesta inesperado")
            if provider == "ESPN" and not isinstance(payload.get("events"), list):
                raise ValueError("ESPN no devolvió events")
            meta.update(status="ok", checked_at=stamp(), http_status=response.status)
            print(f"{provider}: HTTP {response.status}; consulta={meta['checked_at']}", flush=True)
            return payload, meta
    except HTTPError as error:
        meta.update(error=f"HTTP {error.code}", http_status=error.code); error.close()
    except (OSError, ValueError, TypeError) as error:
        meta["error"] = f"{type(error).__name__}: {str(error)[:180]}"
    print(f"::warning::{provider}: {meta.get('error', 'fuente no disponible')}", flush=True)
    return None, meta


def main():
    schedule = json.loads((ROOT / "data/nhl/schedule.json").read_text())
    if schedule["date"] != datetime.now(ZoneInfo("America/Caracas")).date().isoformat():
        raise ValueError("El calendario no corresponde a hoy; ejecutar su actualización")
    old = json.loads(DESTINATION.read_text()) if DESTINATION.exists() else None
    stats_path = ROOT / "data/nhl/goalies.json"
    stats = json.loads(stats_path.read_text()) if stats_path.exists() else None
    now = datetime.now(timezone.utc)
    upcoming = [game for game in schedule["games"] if instant(game["startTimeUTC"]) > now]
    espn, dfo, landings = {}, {"date": schedule["date"], "data": []}, {}
    espn_meta, dfo_meta = {"status": "idle"}, {"status": "idle"}
    if upcoming:
        day = schedule["date"]
        with ThreadPoolExecutor(max_workers=4) as pool:
            espn_job = pool.submit(fetch, "ESPN", "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/scoreboard?dates=" + day.replace("-", ""))
            dfo_job = pool.submit(fetch, "Daily Faceoff", f"https://www.dailyfaceoff.com/starting-goalies/{day}", day)
            jobs = {str(game["id"]): pool.submit(fetch, "NHL", f"https://api-web.nhle.com/v1/gamecenter/{game['id']}/landing") for game in upcoming}
            espn, espn_meta = espn_job.result()
            dfo, dfo_meta = dfo_job.result()
            landings = {gid: job.result() for gid, job in jobs.items()}
        if espn_meta["status"] != "ok" and dfo_meta["status"] != "ok":
            raise RuntimeError("No se pudieron consultar ESPN ni Daily Faceoff; se conserva el último archivo válido")
    result = build_consensus(schedule, stats, espn or {}, espn_meta,
                             dfo or {"date": schedule["date"], "data": []}, dfo_meta, landings, previous=old)
    write_atomic(DESTINATION, result)
    labels = {"confirmed": "Confirmado", "projected": "Proyectado", "pending": "Pendiente"}
    for gid, pair in result["games"].items():
        if pair["status"] == "no_pregame_snapshot":
            print(f"{gid}: sin captura de titulares previa al inicio")
            continue
        for side in ("away", "home"):
            row = pair[side]
            print(f"{gid}/{row['abbrev']}: {row['goalie_name'] or 'Sin anuncio'} | "
                  f"{labels[row['status']]} | coincidencias={row.get('support_count', 'captura anterior')}/3 | "
                  f"confirmaciones explícitas={row.get('confirmation_count', 'captura anterior')} | "
                  f"verificación={row.get('verification', 'Daily Faceoff anterior')} | congelado={pair['frozen']}")
            for source in row.get("sources", []):
                print(f"  {source['provider']}: {source['status']} | {source.get('goalie_name')} | "
                      f"NHL id={source.get('player_id')} | cuenta={source.get('counted', False)} | "
                      f"consulta={source.get('checked_at')} | {source.get('reason_text') or 'anuncio válido'}")
            if row.get("status_reason") or row.get("verification") == "disputed":
                print(f"::warning::{gid}/{row['abbrev']}: anuncios por verificar")
    print(f"goalie_starters.json guardado; cobertura={result['coverage_verified']}; "
          f"identidades={result['identity_verified']}")


if __name__ == "__main__":
    main()
