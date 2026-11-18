"""Python approves a retcon; Godot reads the new canon from the same folder."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import retcon

GODOT = os.environ.get("GODOT", "")
PROJECT = Path(__file__).resolve().parents[2] / "godot_project"


@unittest.skipUnless(GODOT and Path(GODOT).exists(), "GODOT not set")
class RetconEndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not (PROJECT / ".godot").exists():
            subprocess.run([GODOT, "--headless", "--path", str(PROJECT), "--import"], capture_output=True, timeout=300)

    def test_godot_reads_python_canon(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copytree(PROJECT / "content" / "canon", root / "content" / "canon")
            entry = retcon.propose(root, "text", "camp_title", "THE RAIDERS CAMP", props=["the banner by the tent"])
            retcon.review(root, entry["id"], "approve", reviewed_by_gm=True)
            out = subprocess.run([GODOT, "--headless", "--path", str(PROJECT), "res://tests/canon_e2e.tscn", "--",
                                  str(root / "content" / "canon")], capture_output=True, text=True, timeout=120)
            line = next(l for l in out.stdout.splitlines() if l.startswith("RESULT "))
            result = json.loads(line[7:])
            self.assertEqual(result["camp_title"], "THE RAIDERS CAMP")
            self.assertEqual(result["version"], 1)


if __name__ == "__main__":
    unittest.main()
