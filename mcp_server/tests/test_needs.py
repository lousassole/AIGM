import copy
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import needs
import rules_modules as rm

PROJECT = Path(__file__).resolve().parents[2] / "godot_project"


class NeedsTests(unittest.TestCase):
    def setUp(self):
        self.system = json.loads((PROJECT / "content/characters/systems/heroic_fantasy.json").read_text())
        self.module = rm.get(PROJECT, "needs", "survival_needs")
        self.items = rm.get(PROJECT, "items", "fantasy_items")

    def test_bundled_module_is_valid(self):
        self.assertEqual(rm.validate(PROJECT, "needs", self.module), [])
        self.assertEqual(rm.validate_system_modules(PROJECT, self.system), [])

    def test_validation_catches_mistakes(self):
        bad = copy.deepcopy(self.module)
        bad["applies_to"] = "cats"
        bad["needs"][0]["levels"][1]["at"] = 10
        bad["needs"][1]["rate"] = "5 + mystery"
        bad["needs"][2]["levels"][1]["condition"] = "sleepy"
        problems = " | ".join(rm.validate(PROJECT, "needs", bad))
        for text in ("applies_to", "levels rise", "unknown names", "no condition sleepy"):
            self.assertIn(text, problems)

    def test_food_blocks(self):
        self.assertEqual(needs.validate_food("x", {"hunger": 10, "spoils_hours": 5, "sick": {"condition": "poisoned", "chance": 20, "hours": 1}}), [])
        self.assertTrue(needs.validate_food("x", {"hunger": "lots"}))
        self.assertTrue(needs.validate_food("x", {"sick": {"condition": "poisoned", "chance": 200, "hours": 1}}))
        foods = [b for b in self.items["bases"] if b.get("food")]
        self.assertGreaterEqual(len(foods), 9)

    def test_raw_food_has_two_uses(self):
        import crafting
        acts = rm._actions_of(PROJECT, [self.system])
        uses = crafting.uses(rm.get(PROJECT, "crafting", "fantasy_crafting"), self.items, acts)
        for base in ("raw_meat", "raw_fish", "dirty_water"):
            self.assertGreaterEqual(len(uses[base]), 2, base)


if __name__ == "__main__":
    unittest.main()
