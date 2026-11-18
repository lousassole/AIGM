import copy
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import advancement as adv
import characters as ch

PROJECT = Path(__file__).resolve().parents[2] / "godot_project"
FIXTURE = PROJECT / "tests" / "fixtures" / "advancement_vectors.json"


class AdvancementTests(unittest.TestCase):
    def setUp(self):
        self.fantasy = ch.get_system(PROJECT, "heroic_fantasy")
        self.gothic = ch.get_system(PROJECT, "gothic_nocturne")

    def test_the_shared_cases_are_current(self):
        # Godot's advancement_test checks the same file; regenerate it with advancement.vectors after a rule change.
        self.assertEqual(adv.vectors(PROJECT), json.loads(FIXTURE.read_text()))

    def test_levels_and_points(self):
        rules = self.fantasy["advancement"]
        r = adv.award(rules, adv.new_state(), 2700)
        self.assertEqual((r["state"]["level"], r["gained"]), (4, {"levels": 3, "attribute": 2, "skill": 3}))
        self.assertEqual(adv.next_level_xp(rules, 4), 6500)
        self.assertIsNone(adv.next_level_xp(rules, 10))
        self.assertEqual(adv.award(rules, r["state"], -50)["state"]["xp"], 2700)  # never negative
        sheet = {"attributes": {"STR": 17, "CON": 20}, "skills": {"athletics": 5}, "archetype": "warrior"}
        state = r["state"]
        self.assertIn("at its cap", adv.raise_check(self.fantasy, sheet, state, "skill", "athletics")["detail"])
        self.assertIn("at its cap", adv.raise_check(self.fantasy, sheet, state, "attribute", "CON")["detail"])
        out = adv.apply_raise(self.fantasy, sheet, state, "attribute", "STR")
        self.assertEqual((out["sheet"]["attributes"]["STR"], out["state"]["points"]["attribute"]), (18, 1))
        self.assertEqual(sheet["attributes"]["STR"], 17)  # the input is not changed
        with self.assertRaises(adv.AdvancementError):
            adv.apply_raise(self.fantasy, sheet, adv.new_state(), "skill", "lore")

    def test_spend_and_choice_limits(self):
        sheet = {"attributes": {"strength": 2}, "skills": {"brawl": 2}, "archetype": "elder"}
        state = {**adv.new_state(), "xp": 20.0}
        out = adv.apply_raise(self.gothic, sheet, state, "attribute", "strength")
        self.assertEqual(out["state"]["spent"], 15.0)
        self.assertIn("costs 9", adv.raise_check(self.gothic, out["sheet"], out["state"], "skill", "brawl")["detail"])
        narrow = copy.deepcopy(self.gothic)
        narrow["advancement"]["skill_choice"] = "archetype"
        rich = {**adv.new_state(), "xp": 100.0}
        self.assertIn("archetype", adv.raise_check(narrow, sheet, rich, "skill", "larceny")["detail"])
        self.assertTrue(adv.raise_check(narrow, sheet, rich, "skill", "occult")["ok"])  # an elder's skill
        self.assertTrue(adv.raise_check(narrow, sheet, rich, "skill", "brawl")["ok"])  # already above 0

    def test_validation(self):
        def broken(change):
            s = copy.deepcopy(self.fantasy)
            change(s["advancement"])
            return " ".join(adv.validate(s))
        self.assertEqual(adv.validate(self.fantasy), [])
        self.assertIn("model", broken(lambda a: a.update(model="karma")))
        self.assertIn("xp_per_level", broken(lambda a: a.update(xp_per_level=[0, 300, 200])))
        self.assertIn("only new and old", broken(lambda a: a["costs"].update(skill="new*level")))
        self.assertIn("cannot evaluate", broken(lambda a: a["costs"].update(skill="new**2")))
        self.assertIn("awards", broken(lambda a: a["awards"].update(sleep=5)))
        self.assertIn("approval", broken(lambda a: a.update(approval="vote")))
        no_floor = copy.deepcopy(self.fantasy)
        no_floor["derived"]["hp"] = "hit_die // 2"
        self.assertIn("derived hp", " ".join(adv.validate(no_floor)))
        self.assertIn("advancement", " ".join(ch.validate_system(PROJECT, {**self.fantasy, "advancement": {"model": "x"}})))

    def test_derive_matches_the_sheet_math(self):
        out = adv.derive(self.fantasy, {"CON": 9, "DEX": 13, "STR": 15, "WIS": 12}, {}, 1, {"hit_die": 10})
        self.assertEqual(out["derived"]["mod_con"], -1.0)
        self.assertEqual(out["components"]["health.max_health"], 45.0)

    def test_living_sheets_follow_the_game(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        shutil.copytree(PROJECT / "content" / "characters", root / "content" / "characters", ignore=shutil.ignore_patterns("npcs", "looks"))
        shutil.copytree(PROJECT / "content" / "blueprints", root / "content" / "blueprints")
        t = ch.get_template(root, "fantasy_town_guard")
        npc = {"npc_id": "g1", **ch.generate_npc(root, t, 7)}
        comps = ch.runtime_components(root, npc)
        self.assertEqual(comps["sheet"]["progress"], adv.new_state(npc["level"]))
        self.assertEqual(comps["sheet"]["numbers"], {"hit_die": 10})
        ch.create_living(root, "g1", npc)
        state = {"sheet": {"attributes": npc["attributes"], "trackers": {}, "skills": {"athletics": 4}, "level": 5,
                           "progress": {"xp": 7000, "spent": 0, "level": 5, "points": {"attribute": 1, "skill": 2}, "next_level_xp": 14000, "pending": []}}}
        ch.write_body(root, "g1", state)
        eff = ch.effective(ch.load_living(root, "g1"))
        self.assertEqual((eff["level"], eff["skills"]["athletics"], eff["advancement"]["points"]["skill"]), (5, 4, 2))
        text = ch.brief(ch.load_living(root, "g1"))
        self.assertIn("level 5", text)
        self.assertIn("Experience: 7000 of 14000 for the next level; unspent: 1 attribute point, 2 skill points.", text)


if __name__ == "__main__":
    unittest.main()
