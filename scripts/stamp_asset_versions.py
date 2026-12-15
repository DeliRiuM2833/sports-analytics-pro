#!/usr/bin/env python3
"""Sella una versión única anti-caché en estilos y scripts.

Problema: las páginas referenciaban CSS/JS con etiquetas ``?v=`` puestas
a mano, distintas para el mismo archivo según la página, y algunas sin
versión (todo fútbol, el registro). El teléfono podía quedarse con una
copia vieja en caché aunque el arreglo ya estuviera publicado.

Mecanismo: una sola versión para todos los assets, calculada como hash
del contenido de ``assets/css`` y ``assets/js``. Este script la escribe
en cada referencia:

- ``href``/``src`` hacia ``assets/...`` en los HTML de la raíz.
- imports relativos (``./``/``../``) entre módulos JS, incluidos los
  dinámicos ``import(...)``.
- ``@import`` entre archivos CSS, si aparece alguno.
- imports que los checks de navegador (``scripts/check_*_browser.py``)
  inyectan en la página real: si llevaran otra versión, el navegador
  cargaría el mismo módulo dos veces como si fueran dos distintos.

Al cambiar cualquier asset cambia la versión y el navegador descarga
todo de nuevo (son ~0,8 MB en total); a cambio, ningún módulo puede
quedar mezclado con una copia vieja de otro, que es lo que pasaba con
las etiquetas manuales. El hash se calcula sobre el contenido sin los
``?v=`` ya sellados, así que sellar dos veces da el mismo resultado.

Uso:
    python3 scripts/stamp_asset_versions.py           # sella
    python3 scripts/stamp_asset_versions.py --check   # solo verifica

La verificación también corre en la CI (tests/test_asset_versions.py):
si un cambio toca un asset y nadie selló, la CI falla y dice qué correr.
Nunca edites un ``?v=`` a mano.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASSET_EXTENSIONS = {".css", ".js", ".mjs"}

# href/src hacia assets/ en los HTML de la raíz.
HTML_REF = re.compile(
    r"(?P<pre>\b(?:href|src)\s*=\s*)"
    r"(?P<q>[\"'])(?P<path>(?:\./)?assets/[^\"'\s?#]+\.(?:css|js|mjs))"
    r"(?:\?v=(?P<v>[^\"']*))?(?P=q)"
)
# Imports relativos entre módulos JS: from "...", import "...", import("...").
JS_REF = re.compile(
    r"(?P<pre>\b(?:from|import)\s*\(?\s*)"
    r"(?P<q>[\"'])(?P<path>\.{1,2}/[^\"'\s?#]+\.(?:js|mjs))"
    r"(?:\?v=(?P<v>[^\"']*))?(?P=q)"
)
# @import entre CSS, con o sin url(...) y con o sin comillas.
CSS_REF = re.compile(
    r"(?P<pre>@import\s+(?:url\(\s*)?)"
    r"(?P<q>[\"']?)(?P<path>[^\"'\s?#()]+\.css)"
    r"(?:\?v=(?P<v>[^\"'\s)]*))?(?P=q)(?P<post>\s*\))?"
)

PATTERNS = {
    ".html": HTML_REF, ".js": JS_REF, ".mjs": JS_REF, ".css": CSS_REF,
    # Solo para scripts/check_*_browser.py (ver reference_files).
    ".py": JS_REF,
}


def asset_files(root: Path) -> list[Path]:
    """Todos los CSS/JS que forman la versión, en orden estable."""
    files = []
    for folder in (root / "assets" / "css", root / "assets" / "js"):
        if folder.is_dir():
            files.extend(
                p for p in folder.rglob("*")
                if p.is_file() and p.suffix in ASSET_EXTENSIONS
            )
    return sorted(files, key=lambda p: p.relative_to(root).as_posix())


def reference_files(root: Path) -> list[Path]:
    """Archivos cuyas referencias se sellan.

    HTML de la raíz, los propios assets (imports entre módulos) y los
    checks de navegador que inyectan un import en la página real.
    """
    pages = sorted(root.glob("*.html"))
    browser_checks = sorted((root / "scripts").glob("check_*_browser.py"))
    return pages + asset_files(root) + browser_checks


def _strip_versions(text: str, suffix: str) -> str:
    """Quita los ?v= sellados para que el hash no dependa de sí mismo."""
    pattern = PATTERNS.get(suffix)
    if pattern is None:
        return text
    return pattern.sub(
        lambda m: m.group("pre") + m.group("q") + m.group("path")
        + m.group("q") + (m.groupdict().get("post") or ""),
        text,
    )


def compute_version(root: Path = ROOT) -> str:
    """Versión única: hash corto del contenido de todos los assets."""
    digest = hashlib.sha256()
    for path in asset_files(root):
        text = path.read_text(encoding="utf-8")
        normalized = _strip_versions(text, path.suffix)
        digest.update(path.relative_to(root).as_posix().encode("utf-8"))
        digest.update(b"\0")
        digest.update(normalized.encode("utf-8"))
        digest.update(b"\0")
    return digest.hexdigest()[:12]


def references(root: Path = ROOT) -> list[tuple[Path, str, str | None]]:
    """(archivo que referencia, ruta referenciada, versión actual o None)."""
    found = []
    for path in reference_files(root):
        pattern = PATTERNS[path.suffix]
        text = path.read_text(encoding="utf-8")
        for match in pattern.finditer(text):
            found.append((path, match.group("path"), match.group("v")))
    return found


def check(root: Path = ROOT) -> list[str]:
    """Problemas de versionado; lista vacía significa todo sellado."""
    version = compute_version(root)
    problems = []
    for path, target, current in references(root):
        where = path.relative_to(root).as_posix()
        # Los checks de navegador inyectan el import en la página de la
        # raíz, así que su ruta se resuelve desde la raíz, no desde scripts/.
        base = root if path.suffix == ".py" else path.parent
        resolved = (base / target).resolve()
        if not resolved.is_file():
            problems.append(f"{where}: referencia a un archivo que no existe: {target}")
        elif current != version:
            shown = f"?v={current}" if current else "sin ?v="
            problems.append(
                f"{where}: {target} lleva {shown} y la versión vigente es ?v={version}"
            )
    return problems


def stamp(root: Path = ROOT) -> list[str]:
    """Escribe la versión vigente en cada referencia. Devuelve los tocados."""
    version = compute_version(root)
    changed = []
    for path in reference_files(root):
        pattern = PATTERNS[path.suffix]
        text = path.read_text(encoding="utf-8")
        stamped = pattern.sub(
            lambda m: m.group("pre") + m.group("q") + m.group("path")
            + f"?v={version}" + m.group("q")
            + (m.groupdict().get("post") or ""),
            text,
        )
        if stamped != text:
            path.write_text(stamped, encoding="utf-8")
            changed.append(path.relative_to(root).as_posix())
    return changed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--check", action="store_true",
        help="solo verifica; sale con error si falta sellar",
    )
    args = parser.parse_args(argv)

    version = compute_version(ROOT)
    if args.check:
        problems = check(ROOT)
        if problems:
            print(f"Versión vigente de assets: ?v={version}")
            for problem in problems:
                print(f"  {problem}")
            print("Corre: python3 scripts/stamp_asset_versions.py")
            return 1
        print(f"Assets sellados con la versión vigente ?v={version}")
        return 0

    changed = stamp(ROOT)
    print(f"Versión de assets: ?v={version}")
    if changed:
        print("Archivos actualizados:")
        for name in changed:
            print(f"  {name}")
    else:
        print("Nada que actualizar: ya estaba sellado.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
