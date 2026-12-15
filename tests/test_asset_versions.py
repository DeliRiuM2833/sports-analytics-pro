"""La versión anti-caché de CSS/JS debe estar sellada y pareja.

Si este test falla tras tocar un asset, corre:
    python3 scripts/stamp_asset_versions.py
y suma los archivos que actualice al mismo cambio.
"""

from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import stamp_asset_versions as stamp

ROOT = Path(__file__).resolve().parents[1]


def write(root: Path, relative: str, text: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def sample_site(root: Path) -> None:
    write(root, "index.html",
          '<link rel="stylesheet" href="assets/css/main.css?v=vieja">\n'
          '<script type="module" src="assets/js/main.js"></script>\n')
    write(root, "assets/css/main.css", '@import "extra.css";\nbody { color: red; }\n')
    write(root, "assets/css/extra.css", "p { margin: 0; }\n")
    write(root, "assets/js/main.js",
          "import { x } from './util.js?v=otra-vieja';\n"
          "const lazy = () => import(\"./lazy.mjs\");\n")
    write(root, "assets/js/util.js", "export const x = 1;\n")
    write(root, "assets/js/lazy.mjs", "export const y = 2;\n")
    write(root, "scripts/check_demo_browser.py",
          'script = \'import { x } from "./assets/js/util.js";\'\n')


class StampAssetVersions(unittest.TestCase):
    def test_stamp_makes_every_reference_carry_the_same_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sample_site(root)
            self.assertTrue(stamp.check(root), "antes de sellar debe haber problemas")

            version = stamp.compute_version(root)
            changed = stamp.stamp(root)
            self.assertEqual(
                sorted(changed),
                ["assets/css/main.css", "assets/js/main.js", "index.html",
                 "scripts/check_demo_browser.py"],
            )
            self.assertEqual(stamp.check(root), [])
            versions = {v for _, _, v in stamp.references(root)}
            self.assertEqual(versions, {version})

    def test_stamp_is_idempotent_and_version_ignores_itself(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sample_site(root)
            before = stamp.compute_version(root)
            stamp.stamp(root)
            self.assertEqual(stamp.compute_version(root), before)
            self.assertEqual(stamp.stamp(root), [])

    def test_changing_an_asset_changes_the_version_until_restamped(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sample_site(root)
            stamp.stamp(root)
            old_version = stamp.compute_version(root)

            write(root, "assets/js/util.js", "export const x = 2;\n")
            self.assertNotEqual(stamp.compute_version(root), old_version)
            self.assertTrue(stamp.check(root), "sin resellar debe fallar la revisión")

            stamp.stamp(root)
            self.assertEqual(stamp.check(root), [])

    def test_missing_target_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sample_site(root)
            write(root, "assets/js/main.js", "import './no-existe.js';\n")
            stamp.stamp(root)
            problems = stamp.check(root)
            self.assertTrue(any("no-existe.js" in p for p in problems), problems)

    def test_repository_assets_are_stamped(self):
        problems = stamp.check(ROOT)
        self.assertEqual(
            problems, [],
            "corre python3 scripts/stamp_asset_versions.py y suma el resultado",
        )
        versions = {v for _, _, v in stamp.references(ROOT)}
        self.assertEqual(versions, {stamp.compute_version(ROOT)})


if __name__ == "__main__":
    unittest.main()
