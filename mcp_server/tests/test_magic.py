import copy
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import magic
import rules_modules as rm
import tuning

PROJECT = Path(__file__).resolve().parents[2] / "godot_project"
FIXTURE = PROJECT / "tests" / "fixtures" / "magic_vectors.json"


class MagicTests(unittest.TestCase):
    def setUp(self):
        self.module, self.effects = magic.load(PROJECT, "fantasy_magic")
        self.systems = rm.used_by(PROJECT, "magic", "fantasy_magic")
        self.mage = {"attributes": {"STR": 8, "DEX": 12, "CON": 12, "INT": 16, "WIS": 14, "CHA": 10},
                     "skills": {"destruction": 3, "restoration": 1}, "level": 3}

    def spell(self, sid):
        return copy.deepcopy(next(s for s in self.module["spells"] if s["id"] == sid))

    def test_bundled_module_is_valid(self):
        self.assertEqual(rm.validate(PROJECT, "magic", self.module), [])
        system = json.loads((PROJECT / "content/characters/systems/heroic_fantasy.json").read_text())
        self.assertEqual(rm.validate_system_modules(PROJECT, system), [])

    def test_cost_grows_with_parameters_and_delivery(self):
        bolt = self.spell("firebolt")
        cheap = magic.spell_cost(self.module, self.effects, bolt)
        bolt["effects"][0]["params"]["magnitude"] = [20, 30]
        self.assertGreater(magic.spell_cost(self.module, self.effects, bolt), cheap)
        bolt["delivery"] = "self"
        self.assertLess(magic.spell_cost(self.module, self.effects, bolt), magic.spell_cost(self.module, self.effects, {**bolt, "delivery": "target"}))

    def test_chance_uses_the_school_skill(self):
        caster = magic.caster_values(self.mage, self.module)
        self.assertEqual(caster["mana"], caster["mana_max"])  # start: max
        self.assertEqual(caster["mana_max"], 16 * 2 + 14 + 3 * 2)
        bolt = self.spell("firebolt")
        good = magic.chance(self.module, self.effects, bolt, caster)
        weak = magic.chance(self.module, self.effects, bolt, {**caster, "destruction": 0})
        self.assertAlmostEqual(good - weak, 30.0)
        self.assertEqual(magic.school_of(self.module, self.effects, {**bolt, "school": ""}), "destruction")
        self.assertAlmostEqual(magic.fail_cost(self.module, self.effects, bolt, caster), magic.spell_cost(self.module, self.effects, bolt) / 2)

    def test_free_parameters(self):
        module = copy.deepcopy(self.module)
        module["params"]["fury"] = {"name": "Fury", "min": 0, "max": 9}
        module["cost"]["effect"] = "base_cost * (1 + magnitude/4) * (1 + fury)"
        self.assertEqual(magic.validate_module(module, self.effects, self.systems), [])
        bolt = self.spell("firebolt")
        bolt["effects"][0]["params"]["fury"] = 2
        self.assertEqual(magic.validate_spell(module, self.effects, bolt, self.systems), [])
        self.assertAlmostEqual(magic.spell_cost(module, self.effects, bolt), 3 * (1 + 11 / 4) * 3 * 1.5)
        bolt["effects"][0]["params"]["fury"] = 10
        self.assertTrue(any("within" in e for e in magic.validate_spell(module, self.effects, bolt, self.systems)))
        bolt["effects"][0]["params"]["rage"] = 1
        self.assertTrue(any("no parameter rage" in e for e in magic.validate_spell(module, self.effects, bolt, self.systems)))

    def test_bad_spells_are_refused(self):
        bad = self.spell("fireball")
        bad["delivery"] = "teleport"
        bad["effects"][0]["save"]["attribute"] = "LUCK"
        bad["effects"].append({"effect": "identify", "params": {}})
        problems = magic.validate_spell(self.module, self.effects, bad, self.systems)
        self.assertTrue(any("delivery" in p for p in problems))
        self.assertTrue(any("no attribute LUCK" in p for p in problems))
        self.assertTrue(any("cannot be cast" in p for p in problems))
        module = copy.deepcopy(self.module)
        module["resource"]["max"] = "INT * mojo"
        module["casting"]["chance"] = "skill + cost + nonsense"
        problems = magic.validate_module(module, self.effects, self.systems)
        self.assertTrue(any("resource.max" in p for p in problems) and any("casting.chance" in p for p in problems))

    def test_any_resource_name(self):
        module = copy.deepcopy(self.module)
        module["resource"] = {"id": "essence", "name": "Essence", "max": "WIS*3", "regen": "1"}
        module["casting"]["chance"] = "clamp(essence - cost, 0, 100)"
        self.assertEqual(magic.validate_module(module, self.effects, self.systems), [])
        caster = magic.caster_values(self.mage, module)
        self.assertEqual(caster["essence"], 42)
        module["resource"]["enabled"] = False
        self.assertEqual(magic.resource_max(module, caster), 0.0)

    def test_save_and_preview(self):
        root = Path(tempfile.mkdtemp())
        try:
            for rel in ("content/rules", "content/characters/systems", "content/tuning", "component_schemas"):
                shutil.copytree(PROJECT / rel, root / rel)
            tuning.set_root(root)
            spell = {"id": "spark", "name": "Spark", "delivery": "touch", "effects": [{"effect": "shock_damage", "params": {"magnitude": 4}}]}
            with self.assertRaises(PermissionError):
                magic.save_spell(root, "fantasy_magic", spell, "agent")
            out = magic.save_spell(root, "fantasy_magic", spell, "gm")
            self.assertEqual(out["saved"], "spark")
            with self.assertRaises(magic.MagicError):
                magic.save_spell(root, "fantasy_magic", spell, "gm")
            self.assertIn("spark", [s["id"] for s in rm.get(root, "magic", "fantasy_magic")["spells"]])
            view = magic.preview(root, "fantasy_magic", "spark", self.mage)
            self.assertEqual(view["problems"], [])
            self.assertTrue(view["can_pay"] and 0 <= view["chance"] <= 100 and view["resource"]["name"] == "Mana")
            self.assertEqual(view["price"], round(view["cost"] * 5, 2))
        finally:
            tuning.set_root(PROJECT)
            shutil.rmtree(root)

    def test_vectors_fixture_is_current(self):
        # Godot's magic_test checks the same cases; regenerate with magic.vectors after changing a module.
        self.assertEqual(json.loads(FIXTURE.read_text()), json.loads(json.dumps(magic.vectors(PROJECT))))


if __name__ == "__main__":
    unittest.main()
