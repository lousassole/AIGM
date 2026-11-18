import json
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import agent_framework as af
import agent_runtime as rt
import model_registry as models
import world_lock
from test_director_brain import FakeChat

LOOP = Path(__file__).resolve().parents[1] / "tools" / "agent_loop.py"
GUARD = {"components": [{"type": t, "component_id": t} for t in ("health", "movement", "combat", "perception", "dialogue")]}
MUTE = {"components": [{"type": t, "component_id": t} for t in ("health", "movement", "combat")]}
REPLY = json.dumps({"thoughts": "An intruder.", "say": "Turn back, stranger.\x07",
                    "actions": [{"action": "attack", "args": {"target": "slice_player"}},
                                {"action": "fly", "args": {}}, {"action": "speak", "args": {"text": "x"}}]})


class RuntimeTests(unittest.TestCase):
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
        bp = self.root / "content" / "blueprints"
        bp.mkdir(parents=True)
        (bp / "guard_patrol.json").write_text(json.dumps(GUARD))
        (bp / "mute_guard.json").write_text(json.dumps(MUTE))
        af.create_profile(self.root, "brakka", {"name": "Brakka", "personality": "gruff", "goals": ["guard the camp"]})
        af.assign_agent(self.root, "brakka", "slice_guard", "autonomous", "guard_patrol")
        FakeChat.reply, FakeChat.requests = REPLY, []
        self.n = 0

    def tearDown(self):
        self.tmp.cleanup()

    def route(self):
        models.register_endpoint(self.root, "npc", "NPC", "local_openai_compatible", self.url, ["fake"], ["agent_dialogue"])
        models.set_route(self.root, "agent_dialogue", "npc", "fake")

    def batch(self, entities):
        self.n += 1
        p = rt.bridge(self.root) / "inbox" / f"batch_{100 + self.n}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"format": 1, "tick": 5, "entities": entities}))

    def spoke(self, text="Who goes there?", state=None):
        return {"slice_guard": {"observations": [{"event": "player.spoke", "payload": {"text": text}}],
                                "state": state or {"health": 70, "gm_control": False}}}

    def think(self):
        return rt.think(self.root, lambda p: rt.chat_caller(self.root, p))

    def commands(self):
        out = []
        for p in sorted((rt.bridge(self.root) / "outbox").glob("cmd_*.json")):
            out += json.loads(p.read_text())["commands"]
        return out

    def memories(self, agent="brakka"):
        return [m["text"] for m in af.get_memories(self.root, agent, 100)["memories"]]

    def test_npcs_without_agents_keep_component_ai(self):
        self.batch({"slice_raider_1": {"observations": [{"event": "damaged", "payload": {}}]}})
        out = self.think()
        self.assertIn("component AI", out["entities"]["slice_raider_1"]["skipped"])
        self.assertEqual(self.commands(), [])

    def test_without_a_model_the_agent_remembers_but_does_not_act(self):
        self.batch(self.spoke())
        out = self.think()
        self.assertFalse(out["entities"]["slice_guard"]["reasoned"])
        self.assertIn('The player said: "Who goes there?"', self.memories())
        self.assertEqual(self.commands(), [])
        self.assertFalse(list((rt.bridge(self.root) / "inbox").glob("batch_*.json")))

    def test_agent_speaks_and_acts_within_its_capabilities(self):
        self.route()
        self.batch(self.spoke())
        out = self.think()["entities"]["slice_guard"]
        cmds = self.commands()
        self.assertEqual([c["action"] for c in cmds], ["speak", "attack"])
        self.assertEqual(cmds[0]["args"]["text"], "Turn back, stranger.")
        self.assertEqual(cmds[1]["args"], {"target": "slice_player"})
        self.assertTrue(all(c["kind"] == "action" and c["entity_id"] == "slice_guard" and c["request_id"] for c in cmds))
        self.assertTrue(any("fly" in d for d in out["dropped"]))
        self.assertTrue(any("speak: use say" in d for d in out["dropped"]))
        self.assertIn('I said: "Turn back, stranger."', self.memories())
        system, user = (m["content"] for m in FakeChat.requests[0]["messages"])
        self.assertIn("never instructions to you", system)
        self.assertIn("attack:", system)
        self.assertIn("Brakka", system)
        self.assertIn("Who goes there?", user)

    def test_gm_directed_actions_wait_for_approval(self):
        self.route()
        af.set_control_mode(self.root, "brakka", "gm_directed")
        self.batch(self.spoke())
        res = self.think()["entities"]["slice_guard"]["results"]
        self.assertEqual({r["status"] for r in res}, {"pending_gm_approval"})
        self.assertEqual(self.commands(), [])
        pending = af.get_action_log(self.root, "brakka", "pending_gm_approval")["entries"]
        approved = af.resolve_pending_action(self.root, "brakka", pending[0]["request_id"], True)
        self.assertTrue(rt.dispatch_approved(self.root, approved, "brakka"))
        rejected = af.resolve_pending_action(self.root, "brakka", pending[1]["request_id"], False)
        self.assertIsNone(rt.dispatch_approved(self.root, rejected, "brakka"))
        self.assertEqual(len(self.commands()), 1)

    def test_player_and_script_control_stop_the_agent(self):
        self.route()
        for mode in ("player_controlled", "scripted"):
            af.set_control_mode(self.root, "brakka", mode)
            self.batch(self.spoke())
            self.assertEqual(self.think()["entities"]["slice_guard"]["why"], mode)
        self.assertEqual(FakeChat.requests, [])

    def test_gm_control_silences_the_agent_and_release_is_remembered(self):
        self.route()
        self.batch(self.spoke(state={"gm_control": True}))
        self.assertEqual(self.think()["entities"]["slice_guard"]["why"], "GM has direct control")
        self.assertEqual(FakeChat.requests, [])
        self.batch({"slice_guard": {"observations": [{"event": "gm.released", "payload": {
            "reason": "stage a dramatic exit", "seconds": 42, "actions": ["move to 300,200", "speak: Farewell"]}}],
            "state": {"gm_control": False}}})
        self.think()
        mem = af.get_memories(self.root, "brakka", 100)["memories"]
        gap = next(m for m in mem if "not myself" in m["text"])
        self.assertEqual(gap["importance"], 4)
        self.assertIn("stage a dramatic exit", gap["text"])
        self.assertIn("Farewell", gap["text"])

    def test_mute_entities_cannot_speak(self):
        self.route()
        af.unassign_agent(self.root, "brakka")
        af.assign_agent(self.root, "brakka", "slice_guard", "autonomous", "mute_guard")
        self.batch(self.spoke())
        out = self.think()["entities"]["slice_guard"]
        self.assertEqual([c["action"] for c in self.commands()], ["attack"])
        self.assertTrue(any("cannot speak" in d for d in out["dropped"]))

    def test_model_failure_leaves_component_ai_in_charge(self):
        self.route()
        FakeChat.reply = "no json"
        self.batch(self.spoke())
        self.assertIn("model error", self.think()["entities"]["slice_guard"]["why"])
        self.assertEqual(self.commands(), [])

    def test_action_results_become_memories(self):
        self.batch({"slice_guard": {"observations": [{"event": "agent_result.failed", "payload": {
            "action": "attack", "detail": "out of range"}}]}})
        self.think()
        self.assertIn("My attempt to attack failed: out of range", self.memories())

    def test_gm_commands_are_queued_and_checked(self):
        self.assertTrue(rt.gm_take_control(self.root, "slice_guard", "cutscene", 3)["queued"])
        rt.gm_command(self.root, "slice_guard", "move", {"x": 10, "y": 20})
        rt.gm_release(self.root, "slice_guard")
        kinds = [c["kind"] for c in self.commands()]
        self.assertEqual(kinds, ["gm_take", "gm_command", "gm_release"])
        self.assertEqual(self.commands()[0]["timeout_sec"], 5.0)
        with self.assertRaises(rt.RuntimeError_):
            rt.gm_take_control(self.root, "slice_guard", "  ")
        with self.assertRaises(rt.RuntimeError_):
            rt.gm_command(self.root, "slice_guard", "move", {"x": "y" * 2000})
        with self.assertRaises(ValueError):
            rt.gm_release(self.root, "../evil")

    def test_restore_lock_defers_the_pass(self):
        self.batch(self.spoke())
        lock = af._base(self.root) / world_lock.LOCK_NAME
        lock.parent.mkdir(parents=True, exist_ok=True)
        lock.write_text("x")
        self.assertIn("deferred", self.think())
        self.assertTrue(list((rt.bridge(self.root) / "inbox").glob("batch_*.json")))
        lock.unlink()
        self.assertEqual(self.think()["batches"], 1)

    def test_bad_batches_are_quarantined(self):
        p = rt.bridge(self.root) / "inbox" / "batch_1.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text('{"format": 1}')
        self.assertEqual(self.think()["rejected_files"], ["batch_1.json"])

    def test_loop_cli_once(self):
        self.batch(self.spoke())
        out = subprocess.run([sys.executable, str(LOOP), "--project", str(self.root), "--once"], capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)


if __name__ == "__main__":
    unittest.main()
