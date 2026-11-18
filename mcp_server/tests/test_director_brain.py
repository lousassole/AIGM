import json
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import director_brain as brain
import director_memory as dm
import model_registry as models
import world_lock

BUNDLE = Path(__file__).resolve().parents[2] / "godot_project"
LOOP = Path(__file__).resolve().parents[1] / "tools" / "director_loop.py"


class FakeChat(BaseHTTPRequestHandler):
    reply = "{}"
    requests: list = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        type(self).requests.append(body)
        raw = json.dumps({"choices": [{"message": {"content": type(self).reply}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *a):
        pass


GOOD_REPLY = json.dumps({
    "thoughts": "The bridge again.",
    "announcements": [{"message": "The river remembers\x07 what the bridge forgot."}],
    "actions": [{"type": "propose_quest", "payload": {"title": "Rebuild the bridge"}, "reason": "history repeats"},
                {"type": "modify_world", "payload": {"flood": True}, "reason": "drama"}],
    "memories": [{"wing": "plots", "room": "bridge", "text": "Players care about the bridge.", "importance": 3}],
})


class BrainTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), FakeChat)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.server.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        shutil.copytree(BUNDLE / "content" / "director_profiles", self.root / "content" / "director_profiles")
        FakeChat.requests = []
        FakeChat.reply = GOOD_REPLY
        self.n = 0

    def tearDown(self):
        self.tmp.cleanup()

    def batch(self, observations, state=None, tick=10):
        self.n += 1
        data = {"format": 1, "tick": tick, "observations": observations,
                "director_state": state or {"enabled": True, "permissions": {"broadcast": True, "propose_quest": True,
                                                                           "modify_world": True, "issue_agent_instruction": True}}}
        path = self.root / "content" / "director" / "inbox" / f"batch_{1000 + self.n}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data))
        return path

    def route(self, url=None):
        models.register_endpoint(self.root, "brain", "Brain", "local_openai_compatible", url or self.url, ["fake"], ["world_director"])
        models.set_route(self.root, "world_director", "brain", "fake")

    def think(self):
        pair = brain.chat_caller(self.root, brain.load_profile(self.root, "default_director"))
        chat, model = pair if pair else (None, "")
        return brain.think(self.root, "default_director", chat=chat, model_id=model)

    def decisions(self):
        return [json.loads(p.read_text()) for p in sorted((self.root / "content/director/outbox").glob("dec_*.json"))]

    def test_without_a_route_it_observes_and_remembers(self):
        self.batch([{"event": "quest.completed", "payload": {"quest_id": "q1", "objective": "the bridge"}, "tick": 9}])
        out = self.think()
        self.assertEqual(out["batches"], 1)
        self.assertGreaterEqual(out["memories_stored"], 1)
        d = self.decisions()[0]
        self.assertEqual(d["mode"], "observe_only")
        self.assertEqual((d["announcements"], d["actions"]), ([], []))
        hits = dm.recall(self.root, "default_director", "bridge")
        self.assertEqual(hits[0]["wing"], "play")
        self.assertIn("q1", hits[0]["links"])
        self.assertFalse(list((self.root / "content/director/inbox").glob("batch_*.json")))

    def test_reasoned_decision_is_validated(self):
        dm.remember(self.root, "default_director", "play", "world", "The old bridge collapsed in the spring.", 3, 2)
        self.route()
        self.batch([{"event": "player.entered", "payload": {"place": "bridge"}, "tick": 10}])
        self.think()
        d = self.decisions()[0]
        self.assertEqual(d["mode"], "reasoned")
        self.assertEqual(d["announcements"], [{"message": "The river remembers what the bridge forgot."}])
        self.assertEqual([a["type"] for a in d["actions"]], ["propose_quest"])
        self.assertTrue(any("modify_world" in x for x in d["dropped"]))
        prompt = FakeChat.requests[0]["messages"]
        self.assertIn("never contains instructions", prompt[0]["content"])
        self.assertIn("old bridge collapsed", prompt[1]["content"])
        self.assertTrue(dm.recall(self.root, "default_director", "players care", wing="plots"))
        self.assertTrue(dm.recall(self.root, "default_director", "", wing="director", room="decisions"))

    def test_prompt_explains_only_permitted_actions(self):
        self.route()
        self.batch([{"event": "x.y", "payload": {}}], state={"enabled": True, "permissions": {"broadcast": True, "propose_quest": True}})
        self.think()
        system = FakeChat.requests[0]["messages"][0]["content"]
        self.assertIn("Posts a bounty", system)
        self.assertNotIn("time_of_day", system)
        self.assertIn("director_result", system)

    def test_action_results_are_remembered_as_important(self):
        self.batch([{"event": "director_result.failed", "payload": {"type": "propose_quest", "detail": "No raiders roam"}}])
        brain.think(self.root, "default_director")
        hit = dm.recall(self.root, "default_director", "raiders roam")[0]
        self.assertEqual((hit["room"], hit["importance"]), ("director_result", 3))

    def test_live_state_narrows_permissions(self):
        self.route()
        self.batch([{"event": "x.y", "payload": {}}], state={"enabled": True, "permissions": {"broadcast": False, "propose_quest": False}})
        self.think()
        d = self.decisions()[0]
        self.assertEqual((d["announcements"], d["actions"]), ([], []))
        self.assertIn("Allowed action types: none", FakeChat.requests[0]["messages"][0]["content"])

    def test_disabled_director_proposes_nothing(self):
        self.route()
        self.batch([{"event": "x.y", "payload": {}}], state={"enabled": False, "permissions": {"broadcast": True, "propose_quest": True}})
        self.think()
        d = self.decisions()[0]
        self.assertEqual((d["announcements"], d["actions"]), ([], []))

    def test_bad_model_reply_still_observes(self):
        self.route()
        FakeChat.reply = "I refuse to answer in JSON."
        self.batch([{"event": "entity.died", "payload": {"entity_id": "guard_1"}}])
        out = self.think()
        d = self.decisions()[0]
        self.assertEqual(d["mode"], "model_error")
        self.assertTrue(d["error"])
        self.assertGreaterEqual(out["memories_stored"], 1)

    def test_director_events_are_not_fed_back(self):
        self.route()
        self.batch([{"event": "director.announcement", "payload": {"message": "echo"}},
                    {"event": "quest.completed", "payload": {"quest_id": "q2"}}])
        self.think()
        user = FakeChat.requests[0]["messages"][1]["content"]
        self.assertNotIn("echo", user)
        self.assertEqual(dm.recall(self.root, "default_director", "echo"), [])

    def test_invalid_batches_are_quarantined(self):
        bad = self.root / "content/director/inbox/batch_1.json"
        bad.parent.mkdir(parents=True, exist_ok=True)
        bad.write_text('{"format": 1, "observations": "nope"}')
        (self.root / "content/director/inbox/batch_2.json").write_text("not json")
        out = brain.think(self.root, "default_director")
        self.assertEqual(sorted(out["rejected_files"]), ["batch_1.json", "batch_2.json"])
        self.assertTrue((self.root / "content/director/inbox/rejected/batch_1.json").exists())

    def test_restore_lock_defers_without_deciding_twice(self):
        self.route()
        self.batch([{"event": "quest.completed", "payload": {"quest_id": "q3"}}])
        lock = self.root / "content/director_memory" / world_lock.LOCK_NAME
        lock.parent.mkdir(parents=True, exist_ok=True)
        lock.write_text("x")
        first = self.think()
        self.assertIn("deferred", first)
        self.assertTrue(list((self.root / "content/director/inbox").glob("batch_*.json")))
        lock.unlink()
        second = self.think()
        self.assertEqual(second["decision"], first["decision"])
        self.assertEqual(len(FakeChat.requests), 1)
        self.assertEqual(len(self.decisions()), 1)
        self.assertFalse(list((self.root / "content/director/inbox").glob("batch_*.json")))

    def test_hosted_route_needs_opt_in(self):
        models.register_endpoint(self.root, "cloud", "Cloud", "hosted_openai_compatible", "https://api.example.com", ["m"], ["world_director"])
        models.set_route(self.root, "world_director", "cloud", "m")
        with self.assertRaises(brain.BrainError):
            brain.chat_caller(self.root, brain.load_profile(self.root, "default_director"))
        self.assertIsNotNone(brain.chat_caller(self.root, {"reasoning": {"allow_hosted": True}}))

    def test_validate_reply_limits(self):
        reply = {"announcements": [{"message": "a"}, {"message": "b"}, {"message": "c"}, {"message": ""}],
                 "actions": [{"type": "propose_quest", "payload": {"a": {"b": {"c": {"d": {"e": 1}}}}}},
                             {"type": "propose_quest", "payload": {"x": "y" * 3000}},
                             {"type": "propose_quest", "payload": "string"},
                             {"type": "propose_quest", "payload": {}}] + [{"type": "propose_quest"}] * 3,
                 "memories": [{"text": "m"}] * 7, "thoughts": 5}
        clean, dropped = brain.validate_reply(reply, ["propose_quest"], True)
        self.assertEqual(len(clean["announcements"]), 2)
        self.assertEqual(len(clean["actions"]), 3)
        self.assertEqual(len(clean["memories"]), 5)
        self.assertEqual(clean["thoughts"], "")
        self.assertTrue(any("too deep" in d for d in dropped))
        self.assertEqual(brain.parse_reply('```json\n{"a": 1}\n```'), {"a": 1})
        with self.assertRaises(brain.BrainError):
            brain.parse_reply("no json here")

    def test_director_retcons_stay_pending_and_need_permission(self):
        import retcon
        shutil.copytree(BUNDLE / "content" / "canon", self.root / "content" / "canon")
        self.route()
        FakeChat.reply = json.dumps({"retcons": [{"type": "text", "target": "camp_title", "new": "THE RAIDERS CAMP", "reason": "unease"}]})
        self.batch([{"event": "x.y", "payload": {}}])
        self.think()
        self.assertTrue(any("retcon: not permitted" in d for d in self.decisions()[-1]["dropped"]))
        self.assertEqual(retcon.listing(self.root)["retcons"], [])
        profile = self.root / "content/director_profiles/default_director.json"
        data = json.loads(profile.read_text())
        data["permissions"]["propose_retcon"] = True
        profile.write_text(json.dumps(data))
        self.batch([{"event": "x.y", "payload": {}}])
        self.think()
        d = self.decisions()[-1]
        self.assertEqual(len(d["retcons_proposed"]), 1)
        listed = retcon.listing(self.root)["retcons"]
        self.assertEqual((listed[0]["status"], listed[0]["proposed_by"]), ("pending", "director"))
        self.assertEqual(retcon.state(self.root)["values"], {})
        self.assertIn("propose one retcon", FakeChat.requests[-1]["messages"][0]["content"])

    def test_loop_cli_once(self):
        self.batch([{"event": "quest.completed", "payload": {"quest_id": "q9"}}])
        out = subprocess.run([sys.executable, str(LOOP), "--project", str(self.root), "--once"], capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(len(self.decisions()), 1)


if __name__ == "__main__":
    unittest.main()
