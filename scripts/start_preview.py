import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
PORT = 8001
URL = f"http://127.0.0.1:{PORT}/index.html"
LOG = Path(tempfile.gettempdir()) / "sports-analytics-preview.log"


def running():
    try:
        with urlopen(URL, timeout=1) as response:
            page = response.read(4096).decode("utf-8", errors="replace")
            return "Sports Analytics Pro" in page
    except (URLError, TimeoutError, OSError):
        return False



def sync_repository():
    try:
        branch = subprocess.run(
            ["git", "branch", "--show-current"],
            cwd=ROOT, capture_output=True, text=True,
            check=True, timeout=10,
        ).stdout.strip()

        changes = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=ROOT, capture_output=True, text=True,
            check=True, timeout=10,
        ).stdout.strip()

        if branch != "main":
            print("Sincronizacion aplazada: estas trabajando en otra rama.")
            return

        if changes:
            print("Sincronizacion aplazada: hay cambios locales pendientes.")
            print("Conserva tu trabajo antes de traer los datos nuevos.")
            return

        result = subprocess.run(
            ["git", "pull", "--ff-only"],
            cwd=ROOT, capture_output=True, text=True,
            timeout=45,
        )

        if result.returncode == 0:
            print("Repositorio sincronizado con GitHub.")
        else:
            print("No se pudo sincronizar automaticamente.")
            print("Revisa el resultado de git pull --ff-only en la terminal.")

    except (subprocess.SubprocessError, OSError):
        print("No se pudo completar la sincronizacion. Revisa la conexion.")

def main():
    sync_repository()
    if running():
        print(f"Pagina disponible: http://localhost:{PORT}")
        return

    with LOG.open("a", encoding="utf-8") as output:
        process = subprocess.Popen(
            [
                sys.executable, "-m", "http.server", str(PORT),
                "--bind", "0.0.0.0",
                "--directory", str(ROOT),
            ],
            cwd=ROOT,
            stdin=subprocess.DEVNULL,
            stdout=output,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )

    for _ in range(20):
        if running():
            print(f"Pagina disponible: http://localhost:{PORT}")
            return
        if process.poll() is not None:
            break
        time.sleep(0.25)

    raise SystemExit(f"No se pudo iniciar la pagina. Revisa {LOG}")


if __name__ == "__main__":
    main()
