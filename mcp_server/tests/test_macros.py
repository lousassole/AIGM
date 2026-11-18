import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import agent_runtime
import macros

PROJECT = Path(__file__).resolve().parents[2] / "godot_project"


def sample(**extra):
    return {"macro_id": "check_spot", "description": "Walk to a spot and look.",
            "params": {"x": {"type": "number"}, "y": {"type": "number"}, "line": {"type": "string", "default": "Hm."}},
            "steps": [{"do": "move", "args": {"x": "$x", "y": "$y"}}, {"do": "observe"},
                      {"do": "speak", "args": {"text": "I see $line"}},
                      {"do": "move", "args": {"x": "$origin_x", "y": "$origin_y"}}], **extra}


class MacroTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_bundled_macros_are_valid(self):
        listed = macros.list_macros(PROJECT)
        self.assertEqual([m["macro_id"] for m in listed], ["greet_and_return", "investigate", "sentry"])
        for m in listed:
            self.assertEqual(macros.validate(macros.get(PROJECT, m["macro_id"])), [], m["macro_id"])
        self.assertTrue(listed[1]["params"]["x"]["required"])
        self.assertFalse(listed[1]["params"]["line"]["required"])

    def test_validate_catches_problems(self):
        self.assertEqual(macros.validate(sample()), [])
        bad = sample(steps=[{"do": "move", "args": {"x": "$nope"}}])
        self.assertIn("undefined parameter", " ".join(macros.validate(bad)))
        self.assertTrue(macros.validate(sample(steps=[{"do": "run_macro"}])))
        self.assertTrue(macros.validate(sample(steps=[{"do": "run_macro", "args": {"macro_id": "$x"}}])))
        self.assertTrue(macros.validate(sample(steps=[{"do": "stop"}])))
        self.assertTrue(macros.validate(sample(steps=[{"do": "teleport"}])))
        self.assertTrue(macros.validate(sample(steps=[{"do": "routine", "args": {"kind": "dance"}}])))
        self.assertTrue(macros.validate(sample(steps=[{"do": "wait"}] * 33)))
        self.assertTrue(macros.validate(sample(macro_id="../x")))
        self.assertTrue(macros.validate(sample(params={"self": {"type": "entity"}})))
        self.assertTrue(macros.validate(sample(params={"x": {"type": "number", "default": "$y"}})))
        self.assertIn("looping", " ".join(macros.validate(sample(loop=True, steps=[{"do": "observe"}]))))
        self.assertEqual(macros.validate(sample(loop=True)), [])

    def test_save_is_gated_and_versioned(self):
        with self.assertRaises(PermissionError):
            macros.save(self.root, sample(), "agent")
        with self.assertRaises(macros.MacroError):
            macros.save(self.root, sample(steps=[]), "gm")
        self.assertEqual(macros.save(self.root, sample(), "gm")["version"], 1)
        with self.assertRaises(macros.MacroError):
            macros.save(self.root, sample(), "gm")
        self.assertEqual(macros.save(self.root, sample(), "coding", overwrite=True)["version"], 2)
        self.assertEqual(macros.get(self.root, "check_spot")["version"], 2)
        self.assertFalse(list(macros.macro_dir(self.root).glob("*.tmp")))
        with self.assertRaises(macros.MacroError):
            macros.get(self.root, "../secrets")

    def test_nesting_allows_loops_and_refuses_cycles(self):
        def m(mid, *children, loop=False):
            steps = [{"do": "run_macro", "args": {"macro_id": c}, "for_seconds": 5} for c in children] or [{"do": "wait", "args": {"seconds": 1}}]
            return {"macro_id": mid, "steps": steps, "loop": loop}
        macros.save(self.root, m("spin", loop=True), "gm")
        macros.save(self.root, m("leaf"), "gm")
        self.assertEqual(macros.save(self.root, m("outer", "spin", "leaf", "spin"), "gm")["version"], 1)
        self.assertEqual(macros.validate(m("outer2", "outer", loop=True), self.root), [])
        self.assertIn("circular macros: spin > spin", " ".join(macros.validate(m("spin", "spin"), self.root)))
        with self.assertRaises(macros.MacroError) as err:
            macros.save(self.root, m("spin", "outer"), "gm", overwrite=True)
        self.assertIn("spin > outer > spin", str(err.exception))
        self.assertEqual(macros.get(self.root, "spin")["version"], 1)
        self.assertIn("unknown macro 'ghost'", " ".join(macros.validate(m("x1", "ghost"), self.root)))
        for i in range(8):  # d7 runs eight frames deep: the limit
            macros.save(self.root, m(f"d{i}", *([f"d{i - 1}"] if i else [])), "gm")
        self.assertIn("deeper than 8", " ".join(macros.validate(m("d8", "d7"), self.root)))
        self.assertEqual(macros.validate(m("d8", "d7")), [])  # without root, only the definition is checked

    def test_prompt_lists_movement_and_macros(self):
        profile = json.loads((PROJECT / "content" / "agents" / "profiles").glob("*.json").__next__().read_text()) \
            if (PROJECT / "content" / "agents" / "profiles").is_dir() else {"agent_id": "a", "persona": "guard"}
        caps = ["move", "steer", "stop", "routine", "run_macro", "speak"]
        msgs = agent_runtime.build_messages(profile, {"entity_id": "g", "capabilities": {"actions": caps}},
                                            ["A noise."], [], {}, None, macros.list_macros(PROJECT))
        text = json.dumps(msgs)
        for word in ("steer", "routine", "patrol", "run_macro", "investigate", "sentry"):
            self.assertIn(word, text)


if __name__ == "__main__":
    unittest.main()
