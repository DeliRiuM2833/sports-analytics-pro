import json
import sys
import threading
import unittest
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from serve_preview import Handler, LINEUPS_PATH, ThreadingHTTPServer


class LineupsByGameTests(unittest.TestCase):
    def setUp(self):
        self.root = TemporaryDirectory()
        self.snapshot = {"schema_version": 1, "date": "2026-12-03",
                         "games": {"2026020459": {"name": "Minnesota"},
                                   "2026020458": {"name": "Utah"}}}
        self.raw = json.dumps(self.snapshot, indent=2).encode()
        store = SimpleNamespace(root=Path(self.root.name), lock=threading.Lock(),
                                files={LINEUPS_PATH: self.raw})
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, store=store))
        self.worker = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        self.worker.start()
        self.base = "http://127.0.0.1:" + str(self.server.server_port) + LINEUPS_PATH

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.worker.join()
        self.root.cleanup()

    def test_no_query_preserves_legacy_file(self):
        with urlopen(self.base) as response:
            self.assertEqual(response.read(),self.raw)

    def test_game_preserves_metadata_and_filters_other_games(self):
        with urlopen(self.base + "?game_id=2026020459") as response:
            self.assertEqual(response.headers.get_content_type(),"application/json")
            self.assertEqual(json.load(response), {**self.snapshot, "games": {
                "2026020459": self.snapshot["games"]["2026020459"]}})

    def test_missing_game_is_not_reconstructed(self):
        with self.assertRaises(HTTPError) as error:
            urlopen(self.base + "?game_id=2026020999")
        self.assertEqual(error.exception.code,404)

    def test_invalid_or_duplicated_game_id_is_rejected(self):
        for query in ("?game_id=abc","?game_id=2026020459&game_id=2026020458"):
            with self.assertRaises(HTTPError) as error:
                urlopen(self.base + query)
            self.assertEqual(error.exception.code,400)


if __name__ == "__main__":
    unittest.main()
