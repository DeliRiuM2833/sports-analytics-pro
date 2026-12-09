"""Read-only sample of documented PitchAPI tactical routes on verified finals."""
import collections
import concurrent.futures
import json
import os
from pathlib import Path
import re
from probe_futbol_pitchapi import APIError, http_api, ident, norm

STATS = {
    "openplayxg", "xgopenplay", "expectedgoalsopenplay", "xgfromopenplay",
    "setplayxg", "xgsetplay", "expectedgoalssetplay", "xgfromsetplay",
    "cornerkicks", "corners", "yellowcards",
}

def keys(x):
    if isinstance(x, dict):
        for k, v in x.items():
            yield norm(k).replace(" ", "")
            if k in {"title", "name", "key", "label", "stat", "stat_name"} and isinstance(v, str):
                yield norm(v).replace(" ", "")
            if k not in {"team", "player", "home_team", "away_team"}:
                yield from keys(v)
    elif isinstance(x, list):
        for it in x:
            yield from keys(it)

def routes(get, item):
    code, mid = item
    coverage, gaps = {}, set()
    for route in ("stats", "advanced", "shots", ""):
        label = route or "summary"
        try:
            data = get("/matches/" + mid + ("/" + route if route else ""))
            if not isinstance(data, dict) or data.get("match_id", data.get("id")) != mid:
                gaps.add(label + ": identidad sin verificar")
                continue
        except APIError as exc:
            gaps.add(label + ": " + str(exc))
            continue
        if route == "stats":
            coverage[label] = set(keys(data))
        elif route == "advanced":
            coverage[label] = set(keys(data))
        elif route == "shots":
            coverage[label] = {s.get("situation") for p in data.get("periods", [])
                               for s in p.get("shots", []) if isinstance(s.get("situation"), str)}
        else:
            ref = data.get("referee")
            if isinstance(ref, dict):
                ref = ref.get("name")
            coverage[label] = {"referee"} if isinstance(ref, str) and ref.strip() else set()
    return code, coverage, gaps

def main():
    key = os.environ.get("PITCHAPI_KEY")
    if not key:
        raise SystemExit("Falta configurar el secreto de PitchAPI.")
    d = json.loads(Path("data/futbol/history.json").read_text())
    assert d["source"] == "PitchAPI" and d["schema_version"] == 1
    chosen = []
    for code, league in d["competitions"].items():
        finals = [(mid, m["start"]) for mid, m in league["events"].items()
                  if ident(mid, "m") and m.get("status") == "verified"]
        chosen.extend((code, mid) for mid, _ in sorted(finals, key=lambda x:x[1], reverse=True)[:2])
    assert len(chosen) <= 18 and chosen
    get = http_api(key, max_calls=72)
    counts, gaps, observed = collections.defaultdict(collections.Counter), collections.defaultdict(set), collections.defaultdict(set)
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        for code, coverage, issues in pool.map(lambda x: routes(get, x), chosen):
            counts[code]["sample"] += 1
            gaps[code].update(issues)
            for route, fields in coverage.items():
                counts[code][route] += int(route != "summary" or bool(fields))
                observed[route].update(fields)
    lines = ["| Competición | Probados | Respuestas verificadas (estadísticas / avanzadas / tiros / árbitro) | Incidencias |",
             "| --- | ---: | --- | --- |"]
    for code, row in counts.items():
        lines.append("| " + code + " | " + str(row["sample"]) + " | " +
                     " / ".join(str(row[r]) for r in ("stats", "advanced", "shots", "summary")) +
                     " | " + (", ".join(sorted(gaps[code])) or "—") + " |")
    lines.append("")
    for route, fields in sorted(observed.items()):
        safe = sorted(f for f in fields if isinstance(f, str) and re.fullmatch(r"[a-zA-Z0-9]{1,55}",f))
        lines.append(route + " · " + ", ".join(safe))
    report = "\n".join(lines) + "\n"
    print(report, end="")
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as out:
        out.write(report)
    if not any(row["stats"] or row["shots"] for row in counts.values()):
        raise SystemExit("No se pudo verificar cobertura táctica.")
if __name__ == "__main__":
    main()
