import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import agent_framework as af
import tuning


class AgentFrameworkTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        blueprints = self.root / "content" / "blueprints"
        blueprints.mkdir(parents=True)
        (blueprints / "guard_patrol.json").write_text(json.dumps({"components": [
            {"type": "health"}, {"type": "movement"}, {"type": "combat"}, {"type": "perception"}]}))
        (blueprints / "statue.json").write_text(json.dumps({"components": [{"type": "health"}]}))
        directors = self.root / "content" / "director_profiles"
        directors.mkdir(parents=True)
        (directors / "chatty.json").write_text(json.dumps({"permissions": {"issue_agent_instruction": True}}))
        (directors / "silent.json").write_text(json.dumps({"permissions": {"issue_agent_instruction": False}}))
        af.create_profile(self.root, "mara", {"goals": ["protect the camp"], "risk_tolerance": "low"})

    def tearDown(self):
        self.tmp.cleanup()

    def test_profile_defaults_validation_and_versioning(self):
        profile = af.get_profile(self.root, "mara")
        self.assertEqual(profile["version"], 1)
        self.assertEqual(profile["memory_policy"]["mode"], "summary")
        with self.assertRaises(FileExistsError):
            af.create_profile(self.root, "mara", {})
        self.assertEqual(af.create_profile(self.root, "mara", {"goals": []}, overwrite=True)["profile"]["version"], 2)
        for bad in ({"risk_tolerance": "reckless"}, {"goals": "x"}, {"memory_policy": {"mode": "all"}},
                    {"memory_policy": {"mode": "full", "max_entries": 9999}}):
            with self.assertRaises(ValueError):
                af.create_profile(self.root, "bad", bad)
        with self.assertRaises(ValueError):
            af.create_profile(self.root, "../escape", {})

    def test_agent_can_exist_without_entity(self):
        self.assertIsNone(af.find_assignment(self.root, "mara"))
        self.assertEqual(af.request_action(self.root, "mara", "move")["reason"], "agent_not_inhabiting_entity")

    def test_capabilities_come_from_components(self):
        caps = af.resolve_capabilities(self.root, "guard_patrol")
        self.assertEqual(caps["actions"], ["attack", "interact", "move", "observe", "routine", "run_macro", "schedule", "steer", "stop"])
        self.assertFalse(af.resolve_capabilities(self.root, "missing")["found"])

    def test_one_agent_per_entity_and_one_entity_per_agent(self):
        af.assign_agent(self.root, "mara", "guard_1", "autonomous", definition_id="guard_patrol")
        af.create_profile(self.root, "tobin", {})
        with self.assertRaises(ValueError):
            af.assign_agent(self.root, "tobin", "guard_1")
        with self.assertRaises(ValueError):
            af.assign_agent(self.root, "mara", "guard_2")
        af.unassign_agent(self.root, "mara")
        self.assertIsNone(af.find_assignment(self.root, "mara"))

    def test_control_modes_gate_actions(self):
        af.assign_agent(self.root, "mara", "guard_1", "autonomous", definition_id="guard_patrol")
        self.assertEqual(af.request_action(self.root, "mara", "attack")["status"], "accepted")
        self.assertEqual(af.request_action(self.root, "mara", "speak")["reason"], "action_not_exposed_by_entity_components")
        af.set_control_mode(self.root, "mara", "player_controlled")
        self.assertEqual(af.request_action(self.root, "mara", "move")["reason"], "player_controls_entity")
        af.set_control_mode(self.root, "mara", "scripted")
        self.assertEqual(af.request_action(self.root, "mara", "move")["reason"], "script_controls_entity")
        af.set_control_mode(self.root, "mara", "gm_directed")
        pending = af.request_action(self.root, "mara", "move")
        self.assertEqual(pending["status"], "pending_gm_approval")
        resolved = af.resolve_pending_action(self.root, "mara", pending["request_id"], True, "ok")
        self.assertEqual(resolved["status"], "accepted")
        with self.assertRaises(ValueError):
            af.resolve_pending_action(self.root, "mara", pending["request_id"], False)
        history = af.find_assignment(self.root, "mara")["history"]
        self.assertEqual([h["event"] for h in history], ["assigned", "mode_changed", "mode_changed", "mode_changed"])

    def test_unknown_definition_exposes_no_actions(self):
        af.assign_agent(self.root, "mara", "mystery_entity", "autonomous")
        self.assertEqual(af.request_action(self.root, "mara", "move")["status"], "rejected")

    def test_memory_policy_and_eviction(self):
        af.create_profile(self.root, "tiny", {"memory_policy": {"mode": "full", "max_entries": 2}})
        af.add_memory(self.root, "tiny", "minor", importance=1)
        af.add_memory(self.root, "tiny", "vital", importance=5)
        af.add_memory(self.root, "tiny", "middling", importance=3)
        texts = [m["text"] for m in af.get_memories(self.root, "tiny")["memories"]]
        self.assertEqual(texts, ["vital", "middling"])
        af.create_profile(self.root, "blank", {"memory_policy": {"mode": "none", "max_entries": 0}})
        with self.assertRaises(PermissionError):
            af.add_memory(self.root, "blank", "anything")
        with self.assertRaises(ValueError):
            af.add_memory(self.root, "tiny", "x", importance=9)
        self.assertEqual(af.clear_memories(self.root, "tiny")["cleared"], 2)

    def test_director_instruction_requires_permission_and_stays_advisory(self):
        with self.assertRaises(PermissionError):
            af.receive_director_instruction(self.root, "mara", "Fall back", "silent")
        item = af.receive_director_instruction(self.root, "mara", "Fall back", "chatty")
        self.assertTrue(item["advisory"])
        self.assertEqual(item["status"], "delivered")
        af.assign_agent(self.root, "mara", "guard_1", "gm_directed", definition_id="guard_patrol")
        gated = af.receive_director_instruction(self.root, "mara", "Advance", "chatty")
        self.assertEqual(gated["status"], "pending_gm_approval")
        self.assertEqual(len(af.get_inbox(self.root, "mara")["inbox"]), 2)
        self.assertEqual(af.get_profile(self.root, "mara")["goals"], ["protect the camp"])

    def test_action_log_is_bounded(self):
        for _ in range(tuning.current("agents.max_log") + 10):
            af.request_action(self.root, "mara", "move")
        self.assertEqual(len(af.get_action_log(self.root, "mara", limit=10**6)["entries"]), tuning.current("agents.max_log"))


if __name__ == "__main__":
    unittest.main()
