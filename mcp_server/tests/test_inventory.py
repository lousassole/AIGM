import copy
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import characters as ch
import inventory
import items
import rules_modules as rm
import ui_assets

PROJECT = Path(__file__).resolve().parents[2] / "godot_project"
FIXTURE = PROJECT / "tests" / "fixtures" / "item_shapes.json"


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.grid = rm.get(PROJECT, "inventory", "grid_inventory")
        self.items = rm.get(PROJECT, "items", "fantasy_items")

    def test_the_shared_shapes_are_current(self):
        # Godot's inventory_test checks the same file; regenerate it with inventory.vectors after new art.
        self.assertEqual(inventory.vectors(PROJECT), json.loads(FIXTURE.read_text()))

    def test_every_base_has_approved_art_that_fits(self):
        for mid in ("fantasy_items", "street_items"):
            for b in rm.get(PROJECT, "items", mid)["bases"]:
                record = ui_assets.resolve_asset(PROJECT, b["art"], ["item_art"])
                self.assertEqual(record["license"]["type"], "generated")
        self.assertEqual(rm.validate_system_modules(PROJECT, ch.get_system(PROJECT, "heroic_fantasy")), [])
        self.assertEqual(rm.validate(PROJECT, "inventory", self.grid), [])

    def test_shapes_follow_the_art(self):
        sword = inventory.shape(inventory.art_bytes(PROJECT, "item.fantasy.longsword"), 8)
        self.assertEqual((sword["width"], sword["height"]), (3, 13))
        self.assertEqual(sword["rows"][0], ".#.")  # the blade, one cell wide
        self.assertIn("###", sword["rows"])        # the crossguard
        pistol = inventory.shape(inventory.art_bytes(PROJECT, "item.street.pistol"), 8)
        self.assertEqual(pistol["rows"][-1], "...###")  # the grip leaves room under the barrel
        coarse = inventory.shape(inventory.art_bytes(PROJECT, "item.fantasy.longsword"), 16)
        self.assertLess(coarse["height"], sword["height"])  # the cell size sets the grid's density
        sword_item = items.generate(self.items, 1, "s", base="longsword")
        self.assertEqual(sword_item["art"], "item.fantasy.longsword")
        bag = items.generate(self.items, 1, "b", base="satchel")
        self.assertEqual((bag["kind"], bag["slot"], bag["bag"]), ("bag", "bag", [16, 8]))

    def test_validation(self):
        def broken(change):
            m = copy.deepcopy(self.grid)
            change(m)
            return " ".join(rm.validate(PROJECT, "inventory", m))
        self.assertIn("grid.width", broken(lambda m: m["grid"].update(width=500)))
        self.assertIn("grid.rotation", broken(lambda m: m["grid"].update(rotation="sideways")))
        self.assertIn("unknown names", broken(lambda m: m["weight"].update(capacity="MIGHT * 4")))
        self.assertIn("unknown names", broken(lambda m: m["weight"].update(slow="1 - weight")))
        self.assertIn("containers.chest", broken(lambda m: m["containers"].update(chest=[2, 2])))
        tiny = copy.deepcopy(self.grid)
        tiny["grid"].update(width=8, height=8)
        self.assertIn("too big", " ".join(inventory.check_art(PROJECT, self.items, [tiny])))
        no_art = copy.deepcopy(self.items)
        no_art["bases"][0]["art"] = "item.fantasy.missing"
        self.assertIn("Unknown asset", " ".join(inventory.check_art(PROJECT, no_art, [self.grid])))
        bad_bag = copy.deepcopy(self.items)
        next(b for b in bad_bag["bases"] if b["id"] == "satchel").pop("bag")
        self.assertIn("a bag needs bag", " ".join(inventory.check_art(PROJECT, bad_bag, [self.grid])))

    def test_unapproved_art_is_refused(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        shutil.copytree(PROJECT / "content" / "ui", root / "content" / "ui")
        shutil.copytree(PROJECT / "assets" / "ui", root / "assets" / "ui")
        (root / "assets" / "ui" / "item.fantasy.ring.png").write_bytes(b"\x89PNG\r\n\x1a\nswapped")
        with self.assertRaises(ui_assets.AssetError):
            inventory.art_bytes(root, "item.fantasy.ring")  # a swapped file fails its pinned hash


if __name__ == "__main__":
    unittest.main()
