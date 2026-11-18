import copy
import json
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import combat
import dice
import rules_modules as rm

PROJECT = Path(__file__).resolve().parents[2] / "godot_project"


class CombatTests(unittest.TestCase):
    def setUp(self):
        self.module = rm.get(PROJECT, "combat", "d20_combat")
        self.systems = rm.used_by(PROJECT, "combat", "d20_combat")
        self.bases = {b["id"]: b for b in rm.get(PROJECT, "items", "fantasy_items")["bases"]}
        self.warrior = next(a for a in self.systems[0]["archetypes"] if a["id"] == "warrior")["proficiencies"]

    def test_bundled_module_is_valid(self):
        self.assertEqual(rm.validate(PROJECT, "combat", self.module), [])
        self.assertEqual(rm.validate_system_modules(PROJECT, self.systems[0]), [])

    def test_numbers(self):
        sheet = {"attributes": {"STR": 16, "DEX": 14, "CON": 14, "INT": 8, "WIS": 10, "CHA": 10}, "level": 5}
        s = combat.summary(self.module, sheet, [self.bases["chain_mail"], self.bases["round_shield"]], self.bases["longsword"], self.warrior)
        self.assertEqual(s["armor_class"], 10 + 2 + 3 + 2)
        self.assertEqual((s["attack_bonus"], s["damage_bonus"], s["damage_dice"]), (6, 3, "1d8"))
        self.assertEqual((s["saves"]["STR"], s["saves"]["DEX"]), (6, 2))
        plate = combat.summary(self.module, sheet, [self.bases["plate_armor"]], self.bases["dagger"], {"weapons": [], "armor": []})
        self.assertEqual(plate["armor_class"], 13)  # plate allows no Dexterity
        self.assertEqual(plate["attack_bonus"], 3)  # finesse: the better of STR and DEX, no proficiency
        self.assertEqual(plate["untrained_armor"], ["plate_armor"])
        self.assertEqual(combat.summary(self.module, sheet)["damage_dice"], "1")

    def test_advantage(self):
        rule = self.systems[0]["checks"]
        sheet = {"attributes": {"WIS": 10}, "skills": {}}
        rng = random.Random(3)
        up = sum(dice.check(sheet, rule, {"attribute": "WIS", "edge": 1}, rng)["score"] for _ in range(400)) / 400
        down = sum(dice.check(sheet, rule, {"attribute": "WIS", "edge": -1}, rng)["score"] for _ in range(400)) / 400
        self.assertGreater(up - down, 5)

    def test_bad_modules(self):
        bad = copy.deepcopy(self.module)
        bad["attack"]["melee"] = "mod_LUCK + prof"
        bad["conditions"][0]["attack"] = "maybe"
        bad["conditions"][1]["saves"] = {"FOO": "fail"}
        bad["critical"] = {"dice": "triple"}
        problems = combat.validate_module(bad, self.systems)
        for word in ("attack.melee", "condition prone", "condition frightened", "critical.dice"):
            self.assertTrue(any(word in p for p in problems), word)

    def test_vectors_fixture_is_current(self):
        fixture = PROJECT / "tests" / "fixtures" / "combat_vectors.json"
        self.assertEqual(json.loads(fixture.read_text()), json.loads(json.dumps(combat.vectors(PROJECT))))


if __name__ == "__main__":
    unittest.main()
