import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import progression
import rules_modules as rm

PROJECT = Path(__file__).resolve().parents[2] / "godot_project"


class ProgressionTests(unittest.TestCase):
    def setUp(self):
        self.prog = rm.get(PROJECT, "progression", "learn_by_doing")
        self.rest = rm.get(PROJECT, "rest", "fantasy_rest")
        self.systems = rm.used_by(PROJECT, "progression", "learn_by_doing")

    def test_bundled_modules_are_valid(self):
        self.assertEqual(rm.validate(PROJECT, "progression", self.prog), [])
        self.assertEqual(rm.validate(PROJECT, "rest", self.rest), [])
        self.assertTrue(self.prog["enabled"] and self.rest["enabled"])

    def test_bad_progression(self):
        bad = copy.deepcopy(self.prog)
        bad["gain"]["swim"] = "1"
        bad["need"] = "rank ** 2"
        bad["attack_skills"]["melee"] = "swordplay"
        bad["enabled"] = "yes"
        problems = progression.validate_progression(bad, self.systems)
        for word in ("gain maps", "need", "no skill swordplay", "enabled"):
            self.assertTrue(any(word in p for p in problems), word)

    def test_bad_rest(self):
        bad = copy.deepcopy(self.rest)
        bad["per_hour"]["health current"] = "1"
        bad["per_hour"]["tracker.mana"] = "mana_max / mojo"
        bad["long_rest"]["clears"] = ["Bad Id"]
        problems = rm.validate(PROJECT, "rest", bad)
        for word in ("a target is", "unknown names ['mojo']", "long_rest.clears"):
            self.assertTrue(any(word in p for p in problems), word)


if __name__ == "__main__":
    unittest.main()
