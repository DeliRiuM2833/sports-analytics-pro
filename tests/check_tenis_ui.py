"""Check de UI de tenis: la ficha no desborda en ancho móvil.

Regresión de la captura de Jesus (Alexandrova vs Falkowska, Limoges,
2026-12-15): la columna central de la cabecera se dimensionaba por su
línea más larga y empujaba a la segunda jugadora fuera de pantalla,
solapando «Ranking #32» con «Superficie sin confirmar · Primera
ronda», y la tabla comparativa se salía del ancho chico.

Fixture determinista con ese mismo partido (nombres largos, superficie
sin confirmar, una jugadora sin ranking en la captura) servido por
intercepción; cara a cara y Elo degradan a «sin datos guardados».
"""
import functools
import json
import threading
from datetime import datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
WIDTHS = (360, 390, 520, 1280)


def player(name, country, seed, ranking, age, sets):
    return {
        "id": name, "name": name, "short_name": name, "country": country,
        "flag": None, "seed": seed, "ranking": ranking,
        "ranking_points": None, "photo": None, "age": age,
        "winner": False,
        "sets": [{"games": g, "tiebreak": None, "won": g == 6}
                 for g in sets],
    }


def context_fixture():
    match = {
        "id": "fixture-1", "tournament_id": "504-2026",
        "start": "2026-12-15T17:15:00+00:00", "time_valid": True,
        "state": "post", "complete": True, "status": "Final",
        "retired": False, "round": "Primera ronda",
        "round_en": "Round 1", "court": "Centre",
        "venue": "Limoges, France", "best_of": 3,
        "players": [
            player("Ekaterina Alexandrova", "Russia", 1, 32, 32, [6, 6]),
            player("Weronika Falkowska", "Poland", None, None, 26, [3, 3]),
        ],
    }
    tournament = {
        "id": "504-2026", "name": "Open BLS de Limoges",
        "start": "2026-12-13T05:00Z", "end": "2026-12-21T04:59Z",
        "venue": "Centre, Limoges, France", "major": False,
        "surface": None,
    }
    empty = {"source_ok": True, "tournaments": [], "matches": [],
             "rankings_count": 0, "coverage": {}}
    return {
        "schema_version": 1, "source": "fixture", "date": "2026-12-15",
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "tours": {
            "atp": empty,
            "wta": {"source_ok": True, "tournaments": [tournament],
                    "matches": [match], "rankings_count": 150,
                    "coverage": {}},
        },
    }


def perf_player(name, wins):
    form = [{"d": "2026-11-01", "t": "Torneo", "s": "dura",
             "r": "Primera ronda", "o": "Rival", "sc": "6-3 6-3",
             "w": 1 if i < wins else 0, "min": 90} for i in range(10)]
    srv = {"m": 49, "fp": 0.575, "fw": 0.668, "sw": 0.461, "sp": 0.58,
           "hold": 0.696, "ace": 4.6, "df": 4.9, "bps": 0.573}
    ret = {"m": 49, "rp": 0.421, "r1": 0.354, "r2": 0.524,
           "brk": 0.309, "bpc": 0.414}
    return {
        "n": name, "hand": "R", "rank": 32, "last": "2026-11-01",
        "form": form,
        "rec": {"season": [23, 26], "dura": [17, 17],
                "arcilla": [1, 5], "grama": [5, 4]},
        "srv": {key: dict(srv) for key in
                ("season", "l10", "dura", "arcilla", "grama")},
        "ret": {key: dict(ret) for key in
                ("season", "l10", "dura", "arcilla", "grama")},
        "vs": {"top10": [4, 3], "zurdos": [2, 4], "tb": [5, 10],
               "decisivo": [7, 12], "remonta": [4, 21], "cierra": [17, 4]},
        "load": {"dias": 44, "m14": 0, "min14": 0},
    }


def performance_fixture():
    block = {
        "files": [], "source_mtime": None, "source_through": "2026-11-22",
        "coverage": {},
        "players": {
            "ekaterina alexandrova": perf_player("Ekaterina Alexandrova", 6),
            "weronika falkowska": perf_player("Weronika Falkowska", 1),
        },
    }
    return {"schema_version": 1, "source": "fixture", "attribution": "",
            "season": 2026, "date": "2026-12-15",
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "tours": {"atp": dict(block, players={}), "wta": block}}


MEASURE = """() => {
  const rect = (el) => {
    const r = el.getBoundingClientRect();
    return {left: r.left, right: r.right, top: r.top, bottom: r.bottom,
            width: r.width};
  };
  const hero = document.querySelector('.hero');
  const players = [...document.querySelectorAll('.hero .player')];
  const meta = document.querySelector('.hero-meta .rank');
  const table = document.querySelector('table.compare');
  const scroll = table.closest('.scroll');
  const overlap = (a, b) => a.left < b.right - 1 && b.left < a.right - 1
    && a.top < b.bottom - 1 && b.top < a.bottom - 1;
  return {
    inner: window.innerWidth,
    docScroll: document.documentElement.scrollWidth,
    hero: rect(hero),
    players: players.map(rect),
    ranks: players.map((p) => rect(p.querySelector('.rank'))),
    meta: rect(meta),
    metaOverlapsRank: players.some(
      (p) => overlap(rect(p.querySelector('.rank')), rect(meta))),
    table: rect(table),
    tableScrolls: scroll.scrollWidth > scroll.clientWidth + 1,
  };
}"""


def main():
    output = ROOT / "diagnostics/tenis-ui"
    output.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer(
        ("127.0.0.1", 0),
        functools.partial(SimpleHTTPRequestHandler, directory=str(ROOT)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    errors = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            for width in WIDTHS:
                context = browser.new_context(
                    viewport={"width": width, "height": 900})
                context.route("**/data/tenis/context.json",
                              lambda route: route.fulfill(
                                  json=context_fixture()))
                context.route("**/data/tenis/performance.json",
                              lambda route: route.fulfill(
                                  json=performance_fixture()))
                context.route("**/data/tenis/matchup-*.json",
                              lambda route: route.fulfill(
                                  status=404, json={}))
                context.route("**/data/tenis/elo.json",
                              lambda route: route.fulfill(
                                  status=404, json={}))
                page = context.new_page()
                page.on("pageerror",
                        lambda error: errors.append(str(error)))
                page.goto(base + "/tenis.html")
                page.get_by_text("Ekaterina Alexandrova").first.wait_for()
                page.get_by_text(
                    "Comparativa general · temporada 2026").wait_for()
                page.wait_for_function(
                    "document.querySelector('table.compare') !== null")
                m = page.evaluate(MEASURE)
                if m["docScroll"] > m["inner"] + 1:
                    raise AssertionError(
                        f"Desbordamiento horizontal a {width}px: "
                        f"scrollWidth={m['docScroll']} inner={m['inner']}")
                for name, box in [("hero", m["hero"]),
                                  ("jugadora 1", m["players"][0]),
                                  ("jugadora 2", m["players"][1]),
                                  ("tabla comparativa", m["table"])]:
                    if box["left"] < -1 or box["right"] > m["inner"] + 1:
                        raise AssertionError(
                            f"{name} fuera de pantalla a {width}px: {box}")
                if m["metaOverlapsRank"]:
                    raise AssertionError(
                        f"Datos del torneo solapan el ranking a {width}px")
                if width <= 760 and m["tableScrolls"]:
                    raise AssertionError(
                        f"Tabla comparativa exige scroll horizontal "
                        f"a {width}px")
                page.screenshot(path=str(output / f"ficha-{width}.png"),
                                full_page=True)
                context.close()
            browser.close()
        if errors:
            raise AssertionError("Errores JS: " + "; ".join(errors))
        (output / "resultado.json").write_text(json.dumps(
            {"status": "ok", "widths": list(WIDTHS)}))
        print("Tenis: ficha sin desborde ni solapes a "
              + ", ".join(f"{w}px" for w in WIDTHS))
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    try:
        main()
    except Exception as error:  # visible en anotaciones de Actions
        print(f"::error title=check_tenis_ui::{type(error).__name__}: {error}")
        raise
