import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import director_memory as dm
import integrity
import role_tokens

TOOL = Path(__file__).resolve().parents[1] / "tools" / "integrity.py"
KEY = {"GM_INTEGRITY_KEY": "a-long-test-integrity-key"}


class IntegrityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def palace_file(self):
        return self.root / "content" / "director_memory" / "d.json"

    def test_without_a_key_nothing_changes(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GM_INTEGRITY_KEY", None)
            dm.remember(self.root, "d", "w", "r", "plain", 2, 1)
            self.assertNotIn("mac", json.loads(self.palace_file().read_text()))

    def test_short_key_is_refused(self):
        with mock.patch.dict(os.environ, {"GM_INTEGRITY_KEY": "short"}):
            with self.assertRaises(integrity.IntegrityError):
                integrity.key()

    def test_edited_palace_fails_closed(self):
        with mock.patch.dict(os.environ, KEY):
            dm.remember(self.root, "d", "vault", "r", "hidden plot", 2, 1)
            dm.restrict_wing(self.root, "d", "vault", ["spy"], enforce=True)
            self.assertTrue(json.loads(self.palace_file().read_text())["mac"])
            data = json.loads(self.palace_file().read_text())
            data["access"] = {}  # an agent with file access lifts the restriction
            self.palace_file().write_text(json.dumps(data))
            with self.assertRaises(dm.MemoryError_):
                dm.recall(self.root, "d", "plot")
            with self.assertRaises(dm.MemoryError_):
                dm.remember(self.root, "d", "vault", "r", "more", 2, 2)

    def test_signed_palace_round_trips(self):
        with mock.patch.dict(os.environ, KEY):
            dm.remember(self.root, "d", "w", "r", "first", 2, 1)
            dm.remember(self.root, "d", "w", "r", "second", 2, 2)
            self.assertEqual(len(dm.recall(self.root, "d", "")), 2)

    def test_wrong_key_fails_closed(self):
        with mock.patch.dict(os.environ, KEY):
            dm.remember(self.root, "d", "w", "r", "first", 2, 1)
        with mock.patch.dict(os.environ, {"GM_INTEGRITY_KEY": "another-long-key-value"}):
            with self.assertRaises(dm.MemoryError_):
                dm.recall(self.root, "d", "")

    def test_token_file_edits_and_deletion_fail_closed(self):
        with mock.patch.dict(os.environ, KEY):
            role_tokens.issue(self.root, "gm", "host")
            path = self.root / "content" / "ui" / "role_tokens.json"
            data = json.loads(path.read_text())
            data["tokens"][role_tokens._hash("forged")] = {"role": "gm", "label": "evil", "issued_at": "x"}
            path.write_text(json.dumps(data))
            with self.assertRaises(PermissionError):
                role_tokens.resolve(self.root, None, "forged")
            path.unlink()  # deleting the file must not switch enforcement off
            with self.assertRaises(PermissionError):
                role_tokens.resolve(self.root, "art", None)

    def test_cli_adopts_and_verifies(self):
        dm.remember(self.root, "d", "w", "r", "saved before the key", 2, 1)
        env = {**os.environ, **KEY}
        run = lambda cmd: subprocess.run([sys.executable, str(TOOL), "--project", str(self.root), cmd], env=env,
                                         capture_output=True, text=True)
        out = run("verify")
        self.assertEqual(out.returncode, 1)
        self.assertIn("CHANGED", out.stdout)
        self.assertEqual(run("sign").returncode, 0)
        self.assertEqual(run("verify").returncode, 0, run("verify").stdout)
        with mock.patch.dict(os.environ, KEY):
            self.assertEqual(len(dm.recall(self.root, "d", "")), 1)
            self.assertFalse(role_tokens.enforced(self.root))


if __name__ == "__main__":
    unittest.main()
