"""The player speaks in Godot; the agent answers through Python; the guard speaks in Godot."""
import json
import os
import subprocess
import tempfile
import threading
import time
import unittest
from http.server import HTTPServer
from pathlib import Path

import agent_framework as af
import agent_runtime as rt
import model_registry as models
from test_director_brain import FakeChat

GODOT = os.environ.get("GODOT", "")
PROJECT = Path(__file__).resolve().parents[2] / "godot_project"


@unittest.skipUnless(GODOT and Path(GODOT).exists(), "GODOT not set")
class AgentsEndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not (PROJECT / ".godot").exists():
            subprocess.run([GODOT, "--headless", "--path", str(PROJECT), "--import"], capture_output=True, timeout=300)

    def test_guard_answers_the_player(self):
        server = HTTPServer(("127.0.0.1", 0), FakeChat)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        FakeChat.reply = json.dumps({"say": "This camp is closed to travelers.", "actions": []})
        FakeChat.requests = []
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bp = root / "content" / "blueprints"
            bp.mkdir(parents=True)
            (bp / "guard_patrol.json").write_text((PROJECT / "content/blueprints/guard_patrol.json").read_text())
            af.create_profile(root, "brakka", {"name": "Brakka", "personality": "gruff"})
            af.assign_agent(root, "brakka", "slice_guard", "autonomous", "guard_patrol")
            models.register_endpoint(root, "npc", "NPC", "local_openai_compatible", f"http://127.0.0.1:{server.server_address[1]}", ["fake"], ["agent_dialogue"])
            models.set_route(root, "agent_dialogue", "npc", "fake")
            rt.think(root)  # creates the inbox: the runtime is listening
            bridge = rt.bridge(root)
            proc = subprocess.Popen([GODOT, "--headless", "--path", str(PROJECT), "res://tests/agents_e2e.tscn", "--",
                                     str(bridge), str(root / "content" / "agents")], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            deadline = time.time() + 30
            while time.time() < deadline and not list((bridge / "inbox").glob("batch_*.json")) and proc.poll() is None:
                time.sleep(0.1)
            out = rt.think(root, lambda p: rt.chat_caller(root, p))
            stdout, _ = proc.communicate(timeout=60)
            server.shutdown()
            self.assertTrue(out["entities"]["slice_guard"]["reasoned"], stdout)
            result = json.loads(next(l for l in stdout.splitlines() if l.startswith("RESULT "))[7:])
            self.assertEqual(result["said"], [{"entity": "slice_guard", "text": "This camp is closed to travelers."}])
            self.assertIn("This camp is closed to travelers.", result["message"])
            self.assertIn("What is this place?", FakeChat.requests[0]["messages"][1]["content"])
            texts = [m["text"] for m in af.get_memories(root, "brakka", 50)["memories"]]
            self.assertTrue(any("What is this place?" in t for t in texts))
            self.assertTrue(any("closed to travelers" in t for t in texts))


if __name__ == "__main__":
    unittest.main()
