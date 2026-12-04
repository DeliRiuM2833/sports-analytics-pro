import argparse
import fcntl
import hashlib
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
PORT = 8001
URL = f"http://127.0.0.1:{PORT}/__data_status"
LOG = Path(tempfile.gettempdir()) / "sports-analytics-preview.log"


def running():
    try:
        with urlopen(URL, timeout=1) as response:
            data = json.load(response)
            return (
                data.get("service") == "sap-auto-sync-v1"
                and data.get("project") == str(ROOT)
            )
    except (URLError, TimeoutError, OSError, ValueError):
        return False


def stop_legacy_server():
    for process in Path("/proc").iterdir():
        if not process.name.isdigit():
            continue
        try:
            if process.stat().st_uid != os.getuid():
                continue
            args = (
                (process / "cmdline").read_bytes().decode().split("\0")
            )
            if args[1:4] != ["-m", "http.server", str(PORT)]:
                continue
            if (process / "cwd").resolve() != ROOT:
                continue
            os.kill(int(process.name), signal.SIGTERM)
            time.sleep(0.3)
        except (OSError, UnicodeError):
            continue


def stop_current_preview():
    """Stop only this checkout's same-user private preview on port 8001."""
    ours = []
    for process in Path("/proc").iterdir():
        if not process.name.isdigit():
            continue
        try:
            if process.stat().st_uid != os.getuid() or (process / "cwd").resolve() != ROOT:
                continue
            args = (process / "cmdline").read_bytes().decode().rstrip("\0").split("\0")
            expected = [str(ROOT / "scripts/serve_preview.py"), "--port", str(PORT),
                        "--root", str(ROOT)]
            if args[1:] == expected:
                ours.append(int(process.name))
        except (OSError, UnicodeError):
            continue

    if not ours and running():
        raise SystemExit("La vista previa activa no coincide con este proyecto; no se detuvo.")
    for pid in ours:
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    for _ in range(30):
        if not running():
            return
        time.sleep(0.2)
    raise SystemExit("La vista previa no se detuvo. No se inició otra instancia.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--restart", action="store_true")
    args = parser.parse_args()
    key = hashlib.sha256(str(ROOT).encode()).hexdigest()[:12]
    lock_path = Path(tempfile.gettempdir()) / f"sap-start-{key}.lock"

    with lock_path.open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)

        if args.restart:
            stop_current_preview()

        if running():
            print(f"Sincronizacion automatica activa: http://localhost:{PORT}")
            return

        stop_legacy_server()

        with LOG.open("a", encoding="utf-8") as output:
            process = subprocess.Popen(
                [
                    sys.executable,
                    str(ROOT / "scripts/serve_preview.py"),
                    "--port", str(PORT),
                    "--root", str(ROOT),
                ],
                cwd=ROOT,
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )

        for _ in range(60):
            if running():
                print(f"Sincronizacion automatica activa: http://localhost:{PORT}")
                return
            if process.poll() is not None:
                break
            time.sleep(0.25)

        raise SystemExit(f"No se pudo iniciar la pagina. Revisa {LOG}")


if __name__ == "__main__":
    main()
