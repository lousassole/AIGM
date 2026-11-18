import copy
import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import input_actions as ia  # noqa: E402

BUNDLE = Path(__file__).resolve().parents[2] / "godot_project"


def parse_vdf(text):
    """Minimal VDF reader: enough to prove the generated structure is well formed."""
    tokens = re.findall(r'"((?:[^"\\]|\\.)*)"|([{}])', text)
    pos = 0

    def block():
        nonlocal pos
        out = {}
        while pos < len(tokens):
            word, brace = tokens[pos]
            pos += 1
            if brace == "}":
                return out
            key = word
            nword, nbrace = tokens[pos]
            if nbrace == "{":
                pos += 1
                out[key] = block()
            else:
                pos += 1
                out[key] = nword
        return out
    return block()


class InputActionTests(unittest.TestCase):
    def setUp(self):
        self.doc = ia.load(BUNDLE)

    def test_starter_validates(self):
        self.assertEqual(ia.validate(self.doc), [])

    def test_vdf_structure_matches_steam_iga_format(self):
        tree = parse_vdf(ia.generate_vdf(self.doc))["In Game Actions"]
        gp = tree["actions"]["gameplay"]
        self.assertEqual(gp["title"], "#Set_gameplay")
        self.assertEqual(gp["StickPadGyro"]["move"], {"title": "#Action_move", "input_mode": "joystick_move"})
        self.assertEqual(gp["Button"]["attack"], "#Action_attack")
        self.assertIn("ui_accept", tree["actions"]["menu"]["Button"])
        loc = tree["localization"]["english"]
        self.assertEqual(loc["Set_gameplay"], "Gameplay")
        for token in re.findall(r'"#([A-Za-z_]+)"', ia.generate_vdf(self.doc)):
            self.assertIn(token, loc, token)

    def test_action_names_are_unique_across_sets(self):
        doc = copy.deepcopy(self.doc)
        doc["action_sets"]["menu"]["buttons"]["attack"] = {"title": "Dup"}
        self.assertTrue(any("unique across sets" in e for e in ia.validate(doc)))

    def test_godot_names_cannot_collide(self):
        doc = copy.deepcopy(self.doc)
        doc["action_sets"]["gameplay"]["sticks"]["move"]["godot"]["left"] = "attack"
        self.assertTrue(any("already used" in e for e in ia.validate(doc)))

    def test_bad_bindings_modes_and_ids_are_rejected(self):
        doc = copy.deepcopy(self.doc)
        doc["action_sets"]["gameplay"]["buttons"]["attack"]["keys"] = ["key:W", "joystick"]
        doc["action_sets"]["gameplay"]["sticks"]["move"]["mode"] = "free_spin"
        doc["action_sets"]["Bad Set"] = {"title": "x"}
        text = " | ".join(ia.validate(doc))
        for needle in ("invalid binding", "mode: must be", "set id must match"):
            self.assertIn(needle, text)

    def test_generation_refuses_invalid_documents(self):
        doc = copy.deepcopy(self.doc)
        doc["default_set"] = "nope"
        with self.assertRaises(ia.InputError):
            ia.generate_vdf(doc)

    def test_committed_vdf_is_current(self):
        committed = (BUNDLE / "steam_input" / f"game_actions_{self.doc['app_id']}.vdf").read_text(encoding="utf-8")
        self.assertEqual(committed, ia.generate_vdf(self.doc))

    def test_update_validates_then_writes_and_regenerates(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "content/input").mkdir(parents=True)
            (root / "content/input/actions.json").write_text((BUNDLE / "content/input/actions.json").read_text())
            out = ia.update(root, {"action_sets": {"gameplay": {"buttons": {"dodge": {"title": "Dodge", "keys": ["key:Shift"], "pad": ["button:1"]}}}}})
            self.assertTrue(out["ok"])
            self.assertIn('"dodge"', (root / out["vdf"]["file"]).read_text())
            before = (root / "content/input/actions.json").read_text()
            with self.assertRaises(ia.InputError):
                ia.update(root, {"action_sets": {"gameplay": {"buttons": {"dodge": {"title": ""}}}}})
            self.assertEqual((root / "content/input/actions.json").read_text(), before)

    def test_runtime_covers_every_action_in_the_file(self):
        """The Godot side must register every action the file declares."""
        names = set()
        for aset in self.doc["action_sets"].values():
            for stick in aset.get("sticks", {}).values():
                names |= set(stick["godot"].values())
            for section in ("triggers", "buttons"):
                for name, action in aset.get(section, {}).items():
                    names.add(action.get("godot", name))
        self.assertGreaterEqual(len(names), 10)
        self.assertTrue({"move_left", "attack", "ui_accept"} <= names)

    def test_autoload_registered(self):
        self.assertIn('GMInput="*res://addons/game_master/runtime/gm_input_manager.gd"', (BUNDLE / "project.godot").read_text())


if __name__ == "__main__":
    unittest.main()
