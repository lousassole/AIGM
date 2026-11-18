import copy
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import crafting
import rules_modules as rm

PROJECT = Path(__file__).resolve().parents[2] / "godot_project"
FIXTURE = PROJECT / "tests" / "fixtures" / "crafting_vectors.json"


class CraftingTests(unittest.TestCase):
    def setUp(self):
        self.system = json.loads((PROJECT / "content/characters/systems/heroic_fantasy.json").read_text())
        self.module, self.effects, self.items = crafting.for_system(PROJECT, self.system)
        self.names = {**{a["id"]: 12.0 for a in self.system["attributes"]}, **{k["id"]: 3.0 for k in self.system["skills"]}, "level": 3.0}
        self.sword = {"name": "Longsword", "kind": "weapon", "item_level": 4, "value": 40, "affixes": []}

    def test_bundled_module_is_valid(self):
        self.assertEqual(rm.validate(PROJECT, "crafting", self.module), [])
        self.assertEqual(rm.validate(PROJECT, "items", self.items), [])
        self.assertEqual(rm.validate_system_modules(PROJECT, self.system), [])

    def test_fixture_matches(self):
        self.assertEqual(json.loads(FIXTURE.read_text()), json.loads(json.dumps(crafting.vectors(PROJECT))),
                         "run crafting.vectors and rewrite tests/fixtures/crafting_vectors.json")

    def test_generated_ingredients_cover_every_effect(self):
        stripped = {**self.items, "bases": [b for b in self.items["bases"] if b.get("kind") != "ingredient"]}
        made = crafting.generate_ingredients(self.module, self.effects, stripped, "t", 10)
        g = self.module["alchemy"]["generate"]
        pool = [e["id"] for e in self.effects["effects"] if e.get("apply") not in g["exclude_applies"]]
        carried = [x["effect"] for b in made + list(crafting.ingredient_bases(stripped).values()) for x in b["ingredient"]["effects"]]
        for eid in pool:
            self.assertGreaterEqual(carried.count(eid), g["coverage"], eid)
        self.assertEqual(len({b["id"] for b in made}), len(made))
        self.assertEqual(made, crafting.generate_ingredients(self.module, self.effects, stripped, "t", 10))
        problems = rm.validate(PROJECT, "items", {**stripped, "bases": stripped["bases"] + made})
        self.assertEqual([p for p in problems if "(min_recipes)" not in p], [])  # new ingredients still need recipes (generate_recipes)

    def test_saving_generated_content_appends_only(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            shutil.copytree(PROJECT, tmp, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".godot", "tests", "*.import"))
            before = rm.get(tmp, "items", "fantasy_items")
            r = crafting.save_generated(tmp, self.system, "ingredients", "gm", seed="more", count=3, save=True)
            after = rm.get(tmp, "items", "fantasy_items")
            self.assertEqual(after["bases"][: len(before["bases"])], before["bases"])
            self.assertEqual(len(after["bases"]), len(before["bases"]) + len(r["made"]))
            with self.assertRaises(PermissionError):
                crafting.save_generated(tmp, self.system, "ingredients", "player", save=True)
        finally:
            shutil.rmtree(tmp)

    def test_generated_affixes_fill_uncovered_effects(self):
        stripped = {**self.items, "affixes": [a for a in self.items["affixes"] if a["effect"] != "fortify_speed"]}
        made = crafting.generate_affixes(self.module, self.effects, stripped)
        self.assertEqual({a["effect"] for a in made}, {"fortify_speed"})
        self.assertEqual([a["level"] for a in made], [1, 6, 12])
        self.assertEqual(made[0]["name"], "of Minor Haste")
        self.assertEqual(rm.validate(PROJECT, "items", {**stripped, "affixes": stripped["affixes"] + made}), [])
        self.assertEqual(crafting.generate_affixes(self.module, self.effects, self.items), [])

    def test_brewing(self):
        saint = crafting.brew(self.module, self.effects, self.items, ["ghost_dust", "witch_fang"], self.names)
        self.assertEqual((saint["recipe"], saint["name"], saint["value"]), ("saints_draught", "Saint's Draught", 90))
        poison = crafting.brew(self.module, self.effects, self.items, ["bull_ore", "saint_berry"], self.names)
        self.assertTrue(poison["harmful"])
        self.assertTrue(poison["name"].startswith("Poison of"))
        self.assertFalse(crafting.brew(self.module, self.effects, self.items, ["bull_ore", "ghost_dust"], self.names)["ok"])
        self.assertFalse(crafting.brew(self.module, self.effects, self.items, ["bull_ore"], self.names)["ok"])
        stronger = crafting.brew(self.module, self.effects, self.items, ["bull_ore", "saint_berry"], {**self.names, "alchemy": 5.0})
        self.assertGreater(stronger["effects"][0]["magnitude"], poison["effects"][0]["magnitude"])

    def test_enchant_stack_infuse_and_fuse(self):
        r = crafting.enchant(self.module, self.effects, self.sword, "fire_damage", self.names)
        self.assertEqual((r["name"], r["affixes"][0]["trigger"], r["reagent"]["base"]), ("Longsword of Embers", "on_hit", "arcane_dust"))
        self.assertFalse(crafting.enchant(self.module, self.effects, {**self.sword, "kind": "armor"}, "fire_damage", self.names)["ok"])
        item = {**self.sword, "affixes": r["affixes"], "name": r["name"]}
        for layer in (2, 3):
            r = crafting.enchant(self.module, self.effects, item, "fire_damage", self.names)
            self.assertEqual(r["affixes"][0]["layers"], layer)
            item = {**item, "affixes": r["affixes"]}
        self.assertIn("stronger", crafting.enchant(self.module, self.effects, item, "fire_damage", self.names)["detail"])
        self.assertIn("no more", crafting.enchant(self.module, self.effects, item, "fortify_strength", self.names)["detail"])
        venom = crafting.brew(self.module, self.effects, self.items, ["star_shard", "bright_ichor"], self.names)
        inf = crafting.infuse(self.module, self.effects, item, venom, self.names)
        self.assertEqual(sorted(a["type"] for a in inf["affixes"]), ["enchantment", "infusion"])
        loot = {**self.sword, "affixes": [{"id": "sharp", "type": "prefix", "effect": "fortify_attack", "trigger": "equipped", "value": 2}]}
        self.assertIn("already magical", crafting.enchant(self.module, self.effects, loot, "fire_damage", self.names)["detail"])
        fresh = crafting.enchant(self.module, self.effects, self.sword, "fire_damage", self.names)
        target = {**self.sword, "affixes": fresh["affixes"], "value": 100}
        fused = crafting.fuse(self.module, self.effects, target, {**self.sword, "affixes": fresh["affixes"]}, self.names)
        self.assertEqual(fused["affixes"][0]["layers"], 2)
        self.assertEqual(fused["value"], 100 + 20)
        self.assertFalse(crafting.fuse(self.module, self.effects, target, loot, self.names)["ok"])

    def test_no_input_is_a_dead_end(self):
        acts = rm._actions_of(PROJECT, [self.system])
        self.assertEqual(crafting.stubs(self.module, self.items, acts), {})
        self.assertIn("enchanting reagent", crafting.uses(self.module, self.items)["arcane_dust"])  # it brews, and enchants
        lonely = copy.deepcopy(self.items)
        rare = next(b for b in lonely["bases"] if b["id"] == "bull_ore")
        rare["ingredient"]["effects"] = [{"effect": "fire_damage", "potency": 2.0}]
        rare["rarity"] = 1
        bare = {**copy.deepcopy(self.module), "min_recipes": 0}
        bare["alchemy"]["recipes"] = []
        problems = crafting.stub_errors(bare, [lonely])
        self.assertTrue(any("bull_ore has 1 crafting use" in p for p in problems), problems)
        one_trick = copy.deepcopy(self.module)
        one_trick["alchemy"]["generate"]["effects_per"] = [1, 3]
        self.assertIn("effects_per must start at min_uses", " ".join(rm.validate(PROJECT, "crafting", one_trick)))
        relaxed = {**one_trick, "min_uses": 1}
        self.assertEqual(crafting.stub_errors(relaxed, [lonely], acts), [])

    def test_every_ingredient_is_in_two_recipes(self):
        self.assertEqual(self.module["min_recipes"], 2)
        self.assertGreaterEqual(min(crafting.recipe_counts(self.module, self.items).values()), 2)
        fewer = copy.deepcopy(self.module)
        dropped = fewer["alchemy"]["recipes"].pop()
        problems = " | ".join(rm.validate(PROJECT, "crafting", fewer))
        self.assertIn("(min_recipes)", problems)
        refilled = crafting.generate_recipes(fewer, self.effects, self.items, "t", crafting.reference_names(self.system, fewer))
        self.assertTrue(refilled)
        fewer["alchemy"]["recipes"] += refilled
        self.assertEqual(rm.validate(PROJECT, "crafting", fewer), [])
        for r in refilled:  # each generated recipe brews: its ingredients share an effect
            self.assertTrue(crafting.brew({**fewer, "alchemy": {**fewer["alchemy"], "recipes": []}}, self.effects, self.items, r["ingredients"], self.names)["ok"])
        off = {**copy.deepcopy(self.module), "min_recipes": 0}
        off["alchemy"]["recipes"] = []
        self.assertEqual(crafting.recipe_errors(off, [self.items]), [])

    def test_new_ingredients_bring_their_recipes(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            shutil.copytree(PROJECT, tmp, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".godot", "tests", "*.import"))
            r = crafting.save_generated(tmp, self.system, "ingredients", "gm", seed="later", count=2, save=True)
            module = rm.get(tmp, "crafting", "fantasy_crafting")
            counts = crafting.recipe_counts(module, rm.get(tmp, "items", "fantasy_items"))
            for b in r["made"]:
                self.assertGreaterEqual(counts[b["id"]], 2, b["id"])
            self.assertEqual(rm.validate(tmp, "crafting", module), [])
        finally:
            shutil.rmtree(tmp)

    def test_switches(self):
        off = copy.deepcopy(self.module)
        off["alchemy"]["enabled"] = False
        off["stacking"]["enabled"] = False
        self.assertFalse(crafting.brew(off, self.effects, self.items, ["ghost_dust", "witch_fang"], self.names)["ok"])
        r = crafting.enchant(off, self.effects, self.sword, "fire_damage", self.names)
        again = crafting.enchant(off, self.effects, {**self.sword, "affixes": r["affixes"]}, "fire_damage", self.names)
        self.assertIn("already carries", again["detail"])

    def test_validation(self):
        bad = copy.deepcopy(self.module)
        bad["alchemy"]["magnitude"] = "potency * mystery"
        bad["alchemy"]["recipes"].append({"id": "x", "ingredients": ["nope"], "effects": [{"effect": "restore_health", "magnitude": 1}]})
        bad["enchanting"]["kinds"]["armor"] = {"on_hit": ["modifier"]}
        bad["stacking"]["value"] = "current + whatever"
        problems = " | ".join(rm.validate(PROJECT, "crafting", bad))
        for text in ("alchemy.magnitude: unknown names", "no ingredient nope", "enchanting.kinds.armor", "stacking.value"):
            self.assertIn(text, problems)


if __name__ == "__main__":
    unittest.main()
