import copy
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import actions
import crafting
import items
import rules_modules as rm

PROJECT = Path(__file__).resolve().parents[2] / "godot_project"


class ActionTests(unittest.TestCase):
    def setUp(self):
        self.system = json.loads((PROJECT / "content/characters/systems/heroic_fantasy.json").read_text())
        self.module = rm.get(PROJECT, "actions", "survival_actions")
        self.items = rm.get(PROJECT, "items", "fantasy_items")
        self.crafting = rm.get(PROJECT, "crafting", "fantasy_crafting")

    def test_bundled_module_is_valid(self):
        self.assertEqual(rm.validate(PROJECT, "actions", self.module), [])
        self.assertEqual(rm.validate_system_modules(PROJECT, self.system), [])

    def test_validation_catches_mistakes(self):
        bad = copy.deepcopy(self.module)
        bad["actions"].append({"id": "x", "name": "X", "target": "object:nothing", "tools": {"any": ["teleport"]},
                               "consume": [{"base": "unobtainium", "count": 1}], "near": ["forge"], "object": "explode", "seconds": "foo*2"})
        bad["objects"]["tree"]["becomes"] = "nothing"
        problems = " | ".join(actions.validate_module(bad, [self.system], [self.items]))
        for text in ("target is", "tools.any", "consume lists", "near names", "object is deplete", "becomes must be", "unknown names"):
            self.assertIn(text, problems)

    def test_every_material_and_tool_has_two_uses(self):
        uses = crafting.uses(self.crafting, self.items, [self.module])
        for base in ("log", "branch", "plank", "stone", "iron_ore", "nails"):
            self.assertGreaterEqual(len(uses[base]), 2, base)
        text = rm.formulas_text(PROJECT, [self.system], self.items)
        tools = items.tool_uses(self.items, text, actions.tool_functions_used(self.module))
        self.assertGreaterEqual(len(tools), 15)
        for bid, u in tools.items():
            self.assertGreaterEqual(len(u), 2, bid)
        self.assertIn("chop", tools["hatchet"])
        self.assertIn("repair", tools["smiths_hammer"])

    def test_dropping_an_action_strands_its_material(self):
        fewer = copy.deepcopy(self.module)
        fewer["actions"] = [a for a in fewer["actions"] if a["id"] not in ("make_lockpicks", "forge_hatchet", "forge_pickaxe", "forge_saw")]
        problems = " | ".join(rm.validate(PROJECT, "actions", fewer))
        self.assertIn("iron_ore has 1 crafting use", problems)

    def test_tool_bonus_names_real_skills(self):
        bad = copy.deepcopy(self.items)
        next(b for b in bad["bases"] if b["id"] == "rope")["tool"]["bonus"] = {"juggling": 2}
        self.assertIn("tool.bonus names skills", " ".join(rm.validate(PROJECT, "items", bad)))


if __name__ == "__main__":
    unittest.main()
