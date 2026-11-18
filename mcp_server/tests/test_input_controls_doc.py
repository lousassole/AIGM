import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import input_actions as ia

PROJECT = Path(__file__).resolve().parents[2] / "godot_project"


class ControlsDocTests(unittest.TestCase):
    def test_controls_doc_is_current(self):
        doc = ia.load(PROJECT)
        self.assertEqual((PROJECT.parent / "docs" / "CONTROLS.md").read_text(), ia.controls_doc(doc),
                         "run input_actions.write_controls_doc(godot_project)")

    def test_combinations_are_valid_bindings(self):
        for spec in ("key:Ctrl+S", "key:Shift+Alt+F5", "key:Meta+Ctrl+Shift+Alt+Q"):
            self.assertIsNotNone(ia.BINDING.match(spec), spec)
        for spec in ("key:Hyper+S", "key:Ctrl+", "key:+S"):
            self.assertIsNone(ia.BINDING.match(spec), spec)
        self.assertEqual(ia.spec_text("button:0"), "Pad A")
        self.assertEqual(ia.spec_text("axis:1:-1"), "Left stick Y-")

    def test_menu_settings_have_scopes(self):
        menu = json.loads((PROJECT / "content/ui/menu.json").read_text())
        scopes = {s["id"]: s.get("scope") for s in menu["settings"]}
        self.assertEqual(scopes["fullscreen"], "machine")
        self.assertEqual(scopes["master_volume"], "profile")


if __name__ == "__main__":
    unittest.main()
