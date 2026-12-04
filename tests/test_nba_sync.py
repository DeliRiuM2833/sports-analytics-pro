"""Regression coverage for the shared data server's new multi-sport scope."""
import importlib.util
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("sap_server", Path(__file__).resolve().parents[1]/"scripts/serve_preview.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class DataSyncTests(unittest.TestCase):
    def test_loads_both_sports_from_local_archive(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            for sport in ("nhl","nba"):
                path=root/"data"/sport/"context.json";path.parent.mkdir(parents=True)
                path.write_text(json.dumps({"sport":sport}))
            store=module.DataStore(root)
            self.assertEqual(set(store.files),{"/data/nhl/context.json","/data/nba/context.json"})

    def test_remote_nba_changes_update_revision_without_losing_nhl(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            def git(*args):
                return subprocess.run(["git",*args],cwd=root,check=True,capture_output=True).stdout.decode().strip()
            git("init","-q");git("config","user.name","Fixture");git("config","user.email","fixture@example.invalid")
            for sport in ("nhl","nba"):
                path=root/"data"/sport/"context.json";path.parent.mkdir(parents=True);path.write_text('{"version":1}')
            git("add","data");git("commit","-qm","initial");git("update-ref","refs/remotes/origin/main",git("rev-parse","HEAD"))
            store=module.DataStore(root);revision=store.revision;nhl=store.files["/data/nhl/context.json"]
            (root/"data/nba/context.json").write_text('{"version":2}')
            git("add","data/nba");git("commit","-qm","nba only");git("update-ref","refs/remotes/origin/main",git("rev-parse","HEAD"))
            self.assertTrue(store.refresh(fetch=False))
            self.assertNotEqual(revision,store.revision)
            self.assertEqual(store.files["/data/nhl/context.json"],nhl)
            self.assertEqual(json.loads(store.files["/data/nba/context.json"])["version"],2)


if __name__=="__main__":unittest.main()
