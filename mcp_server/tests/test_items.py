import copy
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import characters as ch
import items
import rules_modules as rm

PROJECT = Path(__file__).resolve().parents[2] / "godot_project"
FIXTURE = PROJECT / "tests" / "fixtures" / "item_vectors.json"


class ItemTests(unittest.TestCase):
    def setUp(self):
        self.items = rm.get(PROJECT, "items", "fantasy_items")
        self.effects = rm.get(PROJECT, "effects", "fantasy_effects")

    def test_the_shared_cases_are_current(self):
        # Godot's items_test checks the same file; regenerate it with items.vectors after a rule change.
        self.assertEqual(items.vectors(PROJECT), json.loads(FIXTURE.read_text()))

    def test_bundled_modules_and_systems_are_valid(self):
        for kind in rm.KINDS:
            for m in rm.list_modules(PROJECT, kind):
                self.assertEqual(rm.validate(PROJECT, kind, rm.get(PROJECT, kind, m["module_id"])), [], m["module_id"])
        self.assertEqual(rm.validate_system_modules(PROJECT, ch.get_system(PROJECT, "heroic_fantasy")), [])
        self.assertEqual([s["system_id"] for s in rm.used_by(PROJECT, "items", "street_items")], ["neon_street"])

    def test_generation_follows_the_module(self):
        seen_tiers = set()
        for i in range(400):
            it = items.generate(self.items, 3, f"t{i}")
            seen_tiers.add(it["tier"])
            base = next(b for b in self.items["bases"] if b["id"] == it["base"])
            tier = next(t for t in self.items["tiers"] if t["id"] == it["tier"])
            self.assertLessEqual(base["level"], 3)
            self.assertLessEqual(tier["min_level"], 3)
            self.assertNotEqual(it["kind"], "consumable")
            groups = [next(a for a in self.items["affixes"] if a["id"] == x["id"])["group"] for x in it["affixes"] if x["type"] != "unique"]
            self.assertEqual(len(groups), len(set(groups)))  # one affix per group
            self.assertLessEqual(sum(1 for x in it["affixes"] if x["type"] == "prefix"), tier.get("prefixes", 0))
            self.assertEqual(it["identified"], it["tier"] not in self.items["identification"]["tiers"])
        self.assertNotIn("mastercrafted", seen_tiers)  # min level 8
        self.assertTrue({"common", "magic"} <= seen_tiers)
        self.assertEqual(items.generate(self.items, 3, "x"), items.generate(self.items, 3, "x"))
        ring = items.generate(self.items, 9, "r", base="ring")
        self.assertIn(ring["tier"], ("magic", "legendary", "unique"))
        self.assertNotIn("durability", ring)
        pot = items.generate(self.items, 1, "p", base="healing_potion")
        self.assertTrue(pot["stack"] and pot["use"]["effect"] == "restore_health")
        self.assertEqual(items.generate(self.items, 1, "none", base="plate_armor"), {})  # level 10 base

    def test_uniques_and_fallback(self):
        found = [items.generate(self.items, 9, f"u{i}", base="longsword", tier="unique") for i in range(10)]
        self.assertTrue(all(f["tier"] == "unique" and f["unique"] == "cinder_fang" and f["name"] == "Cinder Fang" for f in found))
        axe = items.generate(self.items, 9, "u", base="war_axe", tier="unique")
        self.assertEqual(axe["tier"], "legendary")  # no unique axe: the tier's fallback
        text = items.describe({**found[0], "identified": True}, self.items, self.effects)
        self.assertIn("never loses durability", text)
        self.assertTrue(any(line.endswith("fire damage on hit") for line in text))
        hidden = items.describe(found[0], self.items, self.effects)
        self.assertEqual(hidden[0], "Unidentified Longsword")
        self.assertIn("Its properties are hidden until it is identified.", hidden)

    def test_validation_catches_mistakes(self):
        def broken(change, kind="items"):
            m = copy.deepcopy(self.items if kind == "items" else self.effects)
            change(m)
            return " ".join(rm.validate(PROJECT, kind, m))
        self.assertIn("unknown effect", broken(lambda m: m["affixes"][0].update(effect="explode")))
        self.assertIn("trigger on_hit cannot carry", broken(lambda m: m["affixes"][0].update(trigger="on_hit")))
        self.assertIn("fallback", broken(lambda m: m["tiers"][-1].pop("fallback")))
        self.assertIn("slot must be", broken(lambda m: m["bases"][0].update(slot="tail")))
        self.assertIn("unknown skill", broken(lambda m: m["identification"]["check"].update(skill="haggling")))
        self.assertIn("unknown names", broken(lambda m: m["durability"].update(wear_chance="0.1 * mojo")))
        self.assertIn("unknown names", broken(lambda m: m.update(item_level="1 + level")))
        self.assertIn("name_format", broken(lambda m: m["tiers"][0].update(name_format="{base} {colour}")))
        self.assertIn("no attribute", broken(lambda m: m["effects"][0].update(target="attr.LUCK"), "effects"))
        self.assertIn("special effects", broken(lambda m: m["effects"].append({"id": "teleport", "name": "T", "apply": "special"}), "effects"))
        system = {**ch.get_system(PROJECT, "heroic_fantasy"), "modules": {"items": "no_such"}}
        self.assertIn("no items module", " ".join(ch.validate_system(PROJECT, system)))
        mixed = {**ch.get_system(PROJECT, "heroic_fantasy"), "modules": {"effects": "street_effects", "items": "fantasy_items"}}
        self.assertIn("different effects module", " ".join(rm.validate_system_modules(PROJECT, mixed)))

    def test_only_the_gm_saves_modules(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        shutil.copytree(PROJECT / "content" / "rules", root / "content" / "rules")
        shutil.copytree(PROJECT / "content" / "characters" / "systems", root / "content" / "characters" / "systems")
        shutil.copytree(PROJECT / "content" / "ui" / "assets", root / "content" / "ui" / "assets")
        shutil.copytree(PROJECT / "assets" / "ui", root / "assets" / "ui")
        mine = {**copy.deepcopy(self.items), "module_id": "grim_items", "name": "Grim items"}
        with self.assertRaises(PermissionError):
            rm.save(root, "items", mine, "agent")
        out = rm.save(root, "items", mine, "gm")
        self.assertEqual((out["saved"], out["used_by"]), ("grim_items", []))
        with self.assertRaises(rm.RulesError):
            rm.save(root, "items", mine, "gm")
        mine["identification"]["enabled"] = False  # a campaign turns a feature off
        rm.save(root, "items", mine, "coding", overwrite=True)
        self.assertTrue(items.generate(rm.get(root, "items", "grim_items"), 9, "x", tier="legendary")["identified"])  # nothing hidden
        self.assertEqual([m["module_id"] for m in rm.list_modules(root, "items")], ["fantasy_items", "grim_items", "street_items"])

    def test_street_tiers_have_their_own_names(self):
        street = rm.get(PROJECT, "items", "street_items")
        fx = rm.get(PROJECT, "effects", "street_effects")
        tiers = {items.generate(street, 9, f"s{i}")["tier"] for i in range(300)}
        self.assertTrue(tiers <= {t["id"] for t in street["tiers"]} and "custom" in tiers)
        chip = items.generate(street, 3, "c", base="neural_chip")
        self.assertEqual(items.describe(chip, street, fx)[0], "Unscanned Neural Chip")


    def test_worn_pieces_are_single_and_layered(self):
        import copy
        boot = items.generate(self.items, 12, "b1", base="boot")
        self.assertEqual(boot["layer"], "clothing")
        self.assertIn(boot["side"], ("l", "r"))
        self.assertEqual(boot["covers"], [f"foot_{boot['side']}"])
        regions = items.regions(self.items)
        self.assertIn("foot_l", regions)
        self.assertEqual(regions["hand_r"]["name"], "Right hand")
        sizes = [len(items.drop(self.items, 12, f"d{i}", "gauntlet")) for i in range(80)]
        self.assertTrue(sizes.count(2) > 50 and sizes.count(1) > 2)
        pair = next(items.drop(self.items, 12, f"d{i}", "gauntlet") for i in range(80) if sizes[i] == 2)
        left, right = pair
        self.assertEqual((left["side"], right["side"]), ("l", "r"))
        self.assertNotEqual(left["uid"], right["uid"])
        self.assertEqual({k: v for k, v in left.items() if k not in ("uid", "side", "covers")}, {k: v for k, v in right.items() if k not in ("uid", "side", "covers")})
        self.assertEqual(len(items.drop(self.items, 12, "s", "cloak")), 1)
        bad = copy.deepcopy(self.items)
        b = next(x for x in bad["bases"] if x["id"] == "glove")
        b["covers"] = ["hand_l"]
        b["layer"] = "skin"
        c = next(x for x in bad["bases"] if x["id"] == "cloak")
        c["pair"] = True
        c["covers"] = ["torso", "foot"]
        errors = items.validate_items(bad, self.effects, [])
        self.assertTrue(any("glove: layer" in e for e in errors) and any("glove: a sided piece" in e for e in errors))
        self.assertTrue(any("cloak: only a sided piece comes in pairs" in e for e in errors) and any("cloak: name a side" in e for e in errors))


if __name__ == "__main__":
    unittest.main()
