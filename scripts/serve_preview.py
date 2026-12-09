import argparse
import hashlib
import json
import re
import subprocess
import threading
from datetime import datetime, timezone
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

SERVICE = "sap-auto-sync-v1"
LINEUPS_PATH = "/data/nhl/lineups.json"
SPORT_DATA_ROOTS = ("data/nhl", "data/nba", "data/futbol")
SPORT_DATA_PREFIXES = tuple("/" + path + "/" for path in SPORT_DATA_ROOTS)


def one_lineup_game(content, game_id):
    """Keep the published metadata and only the requested game."""
    doc = json.loads(content)
    if not isinstance(doc.get("games"), dict):
        raise ValueError("Invalid lineup snapshot")
    if game_id not in doc["games"]:
        raise KeyError(game_id)
    doc["games"] = {game_id: doc["games"][game_id]}
    return json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


class DataStore:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.lock = threading.Lock()
        self.files = {}
        self.revision = ""
        self.checked_at = None
        self.error = None

        if not self.refresh(fetch=False):
            files = {}
            paths = (path for directory in SPORT_DATA_ROOTS for path in (self.root / directory).rglob("*.json"))
            for path in sorted(paths):
                content = path.read_bytes()
                json.loads(content)
                files["/" + path.relative_to(self.root).as_posix()] = content

            digest = hashlib.sha256()
            for name, content in files.items():
                digest.update(name.encode())
                digest.update(content)

            self.files = files
            self.revision = "local-" + digest.hexdigest() if files else ""

    def git(self, *args):
        return subprocess.run(
            ["git", *args],
            cwd=self.root,
            capture_output=True,
            check=True,
            timeout=45,
        ).stdout

    def refresh(self, fetch=True):
        try:
            if fetch:
                self.git(
                    "fetch", "--quiet", "origin",
                    "refs/heads/main:refs/remotes/origin/main",
                )

            commit = self.git(
                "rev-parse", "refs/remotes/origin/main"
            ).decode().strip()

            roots = self.git("ls-tree", commit, "--", *SPORT_DATA_ROOTS)
            revision = hashlib.sha256(roots).hexdigest()

            if revision != self.revision:
                names = self.git(
                    "ls-tree", "-r", "-z", "--name-only",
                    commit, "--", *SPORT_DATA_ROOTS,
                ).decode().split("\0")

                files = {}
                for name in names:
                    if name.endswith(".json"):
                        content = self.git("show", commit + ":" + name)
                        json.loads(content)
                        files["/" + name] = content

                if not files:
                    raise ValueError("No sports JSON files")

                with self.lock:
                    self.files, self.revision = files, revision

            with self.lock:
                self.error = None
                self.checked_at = datetime.now(timezone.utc).isoformat()

            return True

        except (subprocess.SubprocessError, OSError, ValueError):
            with self.lock:
                self.error = (
                    "No se pudo consultar GitHub; "
                    "se conservan los datos disponibles."
                )
            return False

    def status(self):
        with self.lock:
            return dict(
                service=SERVICE,
                project=str(self.root),
                revision=self.revision,
                ready=bool(self.files),
                checked_at=self.checked_at,
                error=self.error,
            )


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, store, **kwargs):
        self.store = store
        super().__init__(*args, directory=str(store.root), **kwargs)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def respond(self, content, content_type):
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self):
        url = urlsplit(self.path)
        path = unquote(url.path)

        if path == "/__data_status":
            return self.respond(
                json.dumps(self.store.status()).encode(),
                "application/json; charset=utf-8",
            )

        if path.startswith(SPORT_DATA_PREFIXES) and path.endswith(".json"):
            with self.store.lock:
                content = self.store.files.get(path)
                ready = bool(self.store.files)

            if content is not None:
                query = parse_qs(url.query, keep_blank_values=True)
                if path == LINEUPS_PATH and "game_id" in query:
                    ids = query["game_id"]
                    if len(ids) != 1 or not re.fullmatch(r"[0-9]{10}", ids[0]):
                        return self.send_error(400, "Invalid game id")
                    try:
                        content = one_lineup_game(content, ids[0])
                    except KeyError:
                        return self.send_error(404, "Game lineups not available")
                    except (ValueError, TypeError, AttributeError):
                        return self.send_error(503, "Lineup data not available")
                return self.respond(
                    content, "application/json; charset=utf-8"
                )
            if ready:
                return self.send_error(404, "Data file not available")

        page = "index.html" if path == "/" else path.lstrip("/")

        if page in {"index.html", "partido.html", "nba.html", "nba-partido.html"}:
            source = self.store.root / page
            if source.is_file():
                revision = self.store.status()["revision"]
                extra = (
                    f'<meta name="sap-data-revision" content="{revision}">'
                    '<script type="module" '
                    'src="/assets/js/auto-refresh.js"></script>'
                )
                html = source.read_text(encoding="utf-8")
                html = (
                    html.replace("</head>", extra + "</head>", 1)
                    if "</head>" in html else html + extra
                )
                return self.respond(
                    html.encode(), "text/html; charset=utf-8"
                )

        return super().do_GET()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8001)
    parser.add_argument(
        "--root", type=Path,
        default=Path(__file__).resolve().parents[1],
    )
    args = parser.parse_args()

    store = DataStore(args.root)
    server = ThreadingHTTPServer(
        ("0.0.0.0", args.port), partial(Handler, store=store)
    )
    stop = threading.Event()

    def synchronize():
        while not stop.is_set():
            store.refresh()
            stop.wait(60)

    threading.Thread(target=synchronize, daemon=True).start()

    try:
        print(
            f"Pagina con sincronizacion automatica: http://localhost:{args.port}",
            flush=True,
        )
        server.serve_forever()
    finally:
        stop.set()
        server.server_close()


if __name__ == "__main__":
    main()

