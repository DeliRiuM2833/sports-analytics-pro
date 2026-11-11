"""Diagnóstico manual de NHL y Daily Faceoff."""
import json
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

mode = sys.argv[1]
if mode not in {"nhl", "dailyfaceoff"}:
    raise ValueError("Fuente de diagnóstico desconocida")

schedule = json.loads(
    Path("data/nhl/schedule.json").read_text(encoding="utf-8")
)
games = schedule.get("games", [])
season = games[0]["season"] if games else 20262027
team = games[0]["awayTeam"]["abbrev"] if games else "BUF"

query = urllib.parse.urlencode({
    "isAggregate": "false",
    "isGame": "true",
    "start": 0,
    "limit": 5,
    "cayenneExp": f"seasonId={season} and gameTypeId=2",
})

targets = {
    "roster": f"https://api-web.nhle.com/v1/roster/{team}/current",
    "appearances": (
        "https://api.nhle.com/stats/rest/en/goalie/summary?" + query
    ),
} if mode == "nhl" else {
    "starting_goalies": (
        "https://www.dailyfaceoff.com/starting-goalies/"
        + schedule["date"]
    ),
}

report = {
    "checked_at": datetime.now(timezone.utc).isoformat(),
    "date": schedule["date"],
    "source": mode,
    "responses": {},
    "errors": {},
}

for name, url in targets.items():
    try:
        request = urllib.request.Request(
            url, headers={"User-Agent": "SportsAnalyticsPro/1.0"}
        )
        with urllib.request.urlopen(request, timeout=45) as response:
            content = response.read(5_000_001)
            print(
                f"{name}: HTTP {response.status}; "
                f"URL: {response.geturl()}",
                flush=True,
            )

        if len(content) > 5_000_000:
            raise ValueError("Respuesta superior a 5 MB")

        text = content.decode("utf-8-sig")
        entry = {"url": url}
        report["responses"][name] = entry

        if mode == "nhl":
            data = json.loads(text)
            entry["payload"] = data
            print("Claves:", list(data), flush=True)

            rows = data.get(
                "goalies" if name == "roster" else "data"
            )
            if not isinstance(rows, list) or not rows:
                raise ValueError("No hay registros para inspeccionar")

            print("Campos del registro:", list(rows[0]), flush=True)
            print(
                "Muestra:",
                json.dumps(rows[0], ensure_ascii=False),
                flush=True,
            )

            if name == "appearances":
                print(
                    "Total declarado:", data.get("total"), flush=True
                )
                missing = {
                    "playerId", "gameId", "gamesStarted"
                } - set(rows[0])
                if missing:
                    raise ValueError(
                        f"Faltan campos de apariciones: {sorted(missing)}"
                    )

        else:
            entry["html"] = text
            match = re.search(
                r'<script\b[^>]*\bid=["\x27]__NEXT_DATA__["\x27][^>]*>(.*?)</script>',
                text,
                flags=re.S | re.I,
            )
            print(
                "NEXT_DATA disponible:", bool(match), flush=True
            )
            if match:
                data = json.loads(match.group(1))
                props = data.get("props", {}).get("pageProps", {})
                entry["page_props"] = props
                print(
                    "Campos de pageProps:", list(props), flush=True
                )

            if "starting goalies" not in text.lower():
                raise ValueError(
                    "La respuesta no identifica la página de porteros"
                )

    except Exception as error:
        report["errors"][name] = (
            f"{type(error).__name__}: {error}"
        )
        print(
            f"ERROR {name}: {report['errors'][name]}",
            flush=True,
        )

report["status"] = "error" if report["errors"] else "access_ok"
out = Path(f"diagnostics/goalie-context-{mode}.json")
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(
    json.dumps(report, ensure_ascii=False, indent=2),
    encoding="utf-8",
)
print(f"Informe guardado: {out}", flush=True)

if report["errors"]:
    raise SystemExit(1)
