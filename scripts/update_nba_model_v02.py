"""Capture and evaluate the experimental NBA v0.2 context model.

Mirrors the v0.1 pattern (scripts/update_nba_model.py) with its own
immutable registry, results and status files, so the v0.1 history is
never touched: data/nba/model_v02_registry/, data/nba/model_v02_results/
and data/nba/model_v02_status.json. A record only counts when its single
publication commit on main is proven to precede the game.
"""
import argparse
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import re

from nba_context import CARACAS, instant
from nba_model import VERSION as BASE_VERSION, identity, publication_in_time
from nba_model_v02 import VERSION, aggregate, capture, compare
from update_nba_context import ROOT, atomic_json, fetch
from update_nba_model import official, proof, read, safe_name
import subprocess


def now():
    return datetime.now(timezone.utc)


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, stderr=subprocess.DEVNULL).decode()


def verify_push():
    changed = git("diff-tree", "--no-commit-id", "--name-only", "-r", "HEAD").splitlines()
    if not changed or any(not re.fullmatch(
            r"data/nba/(model_v02_status\.json|model_v02_(registry|results)/\d{6,15}\.json)", x)
            for x in changed):
        raise ValueError("El envío contiene archivos fuera del modelo NBA v0.2")
    status = read(ROOT / "data/nba/model_v02_status.json")
    if not status or status.get("preview") is not False:
        raise ValueError("Una vista previa no se publica")
    for path in changed:
        if "/model_v02_registry/" in path:
            g = read(ROOT / path)
            if instant(g["game"]["start"]) - now() < timedelta(minutes=3):
                raise ValueError("El partido está demasiado cerca del inicio, no se publica")


def run(data, clock=now, request=fetch, evidence=proof, preview=False):
    c = read(data / "context.json", {})
    p = read(data / "performance.json", {})
    onoff = read(data / "onoff.json", {})
    rotation = read(data / "rotation.json", {})
    stamp = clock()
    day = stamp.astimezone(CARACAS).date().isoformat()
    if c.get("sport") != "NBA" or c.get("date") != day:
        print("Calendario actual aún no disponible; no se crean pronósticos v0.2.")
        return None
    reg = data / "model_v02_registry"
    res = data / "model_v02_results"
    status = {}
    for g in c["games"]:
        gid = g["id"]
        if not re.fullmatch(r"\d{6,15}", gid):
            continue
        file = reg / f"{gid}.json"
        row = read(file)
        if row is not None and row["game"] != identity(g):
            status[gid] = {"state": "fixture_changed"}
            continue
        if row is not None:
            pub = evidence(file)
            if row.get("version") != VERSION or not publication_in_time(row, pub):
                status[gid] = {"state": "publication_unverified"}
                continue
        if row is None:
            try:
                row = capture(g, c, p, onoff, rotation, clock())
            except (KeyError, ValueError, TypeError, AttributeError):
                row = None
            if row is not None and not preview:
                atomic_json(file, row)
        status[gid] = {"state": "captured", "record": row} if row else {"state": "awaiting_inputs"}
    results = []
    for f in sorted(res.glob("*.json")):
        if safe_name(f):
            results.append(read(f))
    known = {x["game"]["id"] for x in results}
    cache = {}
    errors = 0
    for f in sorted(reg.glob("*.json")):
        if not safe_name(f) or f.stem in known:
            continue
        row = read(f)
        g = row["game"]
        if stamp < instant(g["start"]) + timedelta(hours=2):
            continue
        pub = evidence(f)
        if not pub:
            continue
        date = g["date"]
        if date not in cache:
            try:
                cache[date] = official(date, request)
            except (OSError, ValueError, TypeError):
                cache[date] = {}
                errors += 1
        final = cache[date].get(g["id"])
        result = compare(row, final, pub) if final else None
        if result:
            if not preview:
                atomic_json(res / f.name, result)
            results.append(result)
    snapshot = {"schema_version": 1, "model": VERSION, "base_model": BASE_VERSION,
                "experimental": True, "preview": preview, "date": day,
                "updated_at": clock().isoformat(), "games": status,
                "evaluation": aggregate(results), "result_source_errors": errors}
    atomic_json(data / "model_v02_status.json", snapshot)
    print(f"{day}: {sum(x['state'] == 'captured' for x in status.values())}/{len(status)} "
          f"pronósticos v0.2; {len(results)} evaluados.")
    return snapshot


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=ROOT / "data" / "nba")
    parser.add_argument("--verify-push", action="store_true")
    parser.add_argument("--preview", action="store_true")
    args = parser.parse_args()
    if args.verify_push:
        verify_push()
    else:
        run(args.data, preview=args.preview)


if __name__ == "__main__":
    main()
