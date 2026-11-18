import copy
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import construction
import crafting
import rules_modules as rm

PROJECT = Path(__file__).resolve().parents[2] / "godot_project"


class ConstructionTests(unittest.TestCase):
    def setUp(self):
        self.system = json.loads((PROJECT / "content/characters/systems/heroic_fantasy.json").read_text())
        self.module = rm.get(PROJECT, "construction", "survival_construction")
        self.items = rm.get(PROJECT, "items", "fantasy_items")

    def test_bundled_module_is_valid(self):
        self.assertEqual(rm.validate(PROJECT, "construction", self.module), [])
        self.assertEqual(rm.validate_system_modules(PROJECT, self.system), [])
        self.assertGreaterEqual(len(self.module["pieces"]), 13)

    def test_validation_catches_mistakes(self):
        bad = copy.deepcopy(self.module)
        bad["pieces"]["plank_wall"]["cells"] = [0, 1]
        bad["pieces"]["plank_wall"]["materials"] = [{"base": "adamant", "count": 1}]
        bad["pieces"]["plank_wall"]["tools"] = {"all": ["teleport"]}
        bad["pieces"]["crate"]["door"] = True
        bad["pieces"]["floor"]["layer"] = "ceiling"
        problems = " | ".join(construction.validate_module(bad, [self.system], [self.items]))
        for text in ("cells is", "materials lists", "tools.all", "door or a container", "layer is"):
            self.assertIn(text, problems)

    def test_pieces_count_as_uses(self):
        acts = rm._actions_of(PROJECT, [self.system])
        uses = crafting.uses(rm.get(PROJECT, "crafting", "fantasy_crafting"), self.items, acts)
        self.assertIn("action build_plank_wall", uses["plank"])
        self.assertIn("action build_stone_wall", uses["stone"])

    def test_actions_target_built_pieces(self):
        acts = rm.get(PROJECT, "actions", "survival_actions")
        self.assertEqual(rm.validate(PROJECT, "actions", acts), [])
        bad = copy.deepcopy(acts)
        bad["actions"].append({"id": "x", "name": "X", "target": "object:fire_pit,nowhere", "seconds": "1"})
        self.assertIn("target is", " ".join(rm.validate(PROJECT, "actions", bad)))


if __name__ == "__main__":
    unittest.main()
