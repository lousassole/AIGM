"""Godot writes a batch, Python thinks with a fake model, Godot applies the decision.
Runs only when GODOT names a Godot 4.5 binary (run_tests.sh sets it)."""
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from http.server import HTTPServer
from pathlib import Path

import director_brain as brain
import director_memory as dm
import model_registry as models
from test_director_brain import FakeChat, GOOD_REPLY

GODOT = os.environ.get("GODOT", "")
PROJECT = Path(__file__).resolve().parents[2] / "godot_project"


@unittest.skipUnless(GODOT and Path(GODOT).exists(), "GODOT not set")
class DirectorEndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not (PROJECT / ".godot").exists():  # a fresh checkout has no import cache
            subprocess.run([GODOT, "--headless", "--path", str(PROJECT), "--import"], capture_output=True, timeout=300)

    def test_round_trip(self):
        server = HTTPServer(("127.0.0.1", 0), FakeChat)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        FakeChat.reply, FakeChat.requests = GOOD_REPLY, []
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copytree(PROJECT / "content" / "director_profiles", root / "content" / "director_profiles")
            models.register_endpoint(root, "brain", "Brain", "local_openai_compatible",
                                     f"http://127.0.0.1:{server.server_address[1]}", ["fake"], ["world_director"])
            models.set_route(root, "world_director", "brain", "fake")
            bridge = root / "content" / "director"
            (bridge / "inbox").mkdir(parents=True)
            proc = subprocess.Popen([GODOT, "--headless", "--path", str(PROJECT), "res://tests/director_e2e.tscn", "--", str(bridge)],
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            deadline = time.time() + 30
            while time.time() < deadline and not list((bridge / "inbox").glob("batch_*.json")):
                if proc.poll() is not None:
                    break
                time.sleep(0.1)
            chat, model = brain.chat_caller(root, brain.load_profile(root, "default_director"))
            out = brain.think(root, "default_director", chat=chat, model_id=model)
            stdout, _ = proc.communicate(timeout=60)
            server.shutdown()
            self.assertEqual(out["batches"], 1, stdout)
            line = next(l for l in stdout.splitlines() if l.startswith("RESULT "))
            result = json.loads(line[7:])
            self.assertEqual(result["announced"], ["The river remembers what the bridge forgot."])
            self.assertEqual(result["requested"], ["propose_quest"])
            self.assertEqual(result["reports"][0]["id"], out["decision"])
            self.assertIn("q_bridge", FakeChat.requests[0]["messages"][1]["content"])
            self.assertTrue(dm.recall(root, "default_director", "raider_1"))


if __name__ == "__main__":
    unittest.main()
