import copy
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import worldgen

PROJECT = Path(__file__).resolve().parents[2] / "godot_project"


def manifest(key="r_0_0", visited=False):
    grid = ["#" * 16] + ["#" + "." * 14 + "#" for _ in range(14)] + ["#" * 16]
    return {"key": key, "region": [0, 0], "biome": "grassland", "kind": "dungeon", "cell": 32, "origin": [0, 0],
            "grid": grid, "entrances": [[16.0 * 16, 16.0]], "doors": [[48.0, 48.0]], "visited": visited,
            "spawns": [{"id": "rg_0_0_0", "blueprint": "guard_patrol", "position": [80.0, 80.0]},
                       {"id": "rg_0_0_1", "blueprint": "loot_cache", "position": [112.0, 80.0]}]}


class WorldgenTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        shutil.copytree(PROJECT / "content" / "blueprints", self.root / "content" / "blueprints")
        shutil.copytree(PROJECT / "content" / "characters", self.root / "content" / "characters",
                        ignore=shutil.ignore_patterns("npcs", "looks"))
        shutil.copytree(PROJECT / "content" / "appearance", self.root / "content" / "appearance",
                        ignore=shutil.ignore_patterns("inbox", "campaigns.json"))
        shutil.copytree(PROJECT / "content" / "schedules", self.root / "content" / "schedules")
        (self.root / "content" / "worldgen").mkdir(parents=True)
        shutil.copy(worldgen.rules_path(PROJECT), worldgen.rules_path(self.root))
        self.rules = worldgen.get_rules(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_bundled_rules_are_valid(self):
        self.assertEqual(worldgen.validate_rules(PROJECT, worldgen.get_rules(PROJECT)), [])

    def test_validation_catches_problems(self):
        def broken(change):
            r = copy.deepcopy(self.rules)
            change(r)
            return " ".join(worldgen.validate_rules(self.root, r))
        self.assertIn("unknown blueprint", broken(lambda r: r["biomes"]["grassland"]["encounters"].append({"blueprint": "dragon"})))
        self.assertIn("where must be", broken(lambda r: r["dungeon"]["loot"].append({"blueprint": "loot_cache", "where": "sky"})))
        self.assertIn("gap", broken(lambda r: r["biomes"]["badlands"].update(noise=[0.2, 1.01])))
        self.assertIn("overlaps", broken(lambda r: r["biomes"]["badlands"].update(noise=[0.0, 1.01])))
        self.assertIn("cover -1 to 1", broken(lambda r: r["biomes"]["grassland"].update(noise=[-0.5, 0.05])))
        self.assertIn("multiple of cell", broken(lambda r: r.update(region_size=1000)))
        self.assertIn("too large", broken(lambda r: r["dungeon"].update(room_size=[4, 30])))
        self.assertIn("count must be", broken(lambda r: r["biomes"]["grassland"]["scatter"][0].update(count=[5, 2])))
        self.assertIn("locked_door_chance", broken(lambda r: r["dungeon"].update(locked_door_chance=2)))
        self.assertIn("key_blueprint", broken(lambda r: r["dungeon"].update(key_blueprint="skeleton_key")))
        self.assertIn("lore.settlement_encounters", broken(lambda r: r["lore"]["settlement_encounters"].append({"blueprint": "nobody"})))
        self.assertIn("map_units_per_region", broken(lambda r: r["lore"].update(map_units_per_region=1)))
        self.assertIn("overrides", broken(lambda r: r["lore"]["beast_encounter"].update(overrides=[1])))
        self.assertIn("unknown character template", broken(lambda r: r["settlement"]["street"].append({"role": "bard", "template": "nobody"})))
        self.assertIn("role must be", broken(lambda r: r["settlement"]["street"][0].update(role="Town Crier")))
        self.assertIn("settlement.buildings", broken(lambda r: r["settlement"].update(buildings=[5, 2])))
        self.assertIn("size must be", broken(lambda r: r["settlement"]["kinds"][0].update(size=[2, 6])))
        self.assertIn("needs a kind id", broken(lambda r: r["settlement"]["kinds"].append({"kind": "Big House"})))
        self.assertIn("wild_chance", broken(lambda r: r["settlement"].update(wild_chance=3)))
        self.assertIn("fallback_blueprint", broken(lambda r: r["settlement"].update(fallback_blueprint="ghost")))
        self.assertEqual(broken(lambda r: r.pop("settlement")), "")  # settlements are optional
        self.assertIn("mountain_biome", broken(lambda r: r["terrain"].update(mountain_biome="glacier")))
        self.assertIn("river_source_level must be above", broken(lambda r: r["terrain"].update(river_source_level=-0.5)))
        self.assertIn("terrain.max_river", broken(lambda r: r["terrain"].update(max_river=100)))
        self.assertIn("shape must be", broken(lambda r: r["landmarks"]["kinds"][0].update(shape="pyramid")))
        self.assertIn("levels_below", broken(lambda r: r["landmarks"]["kinds"][-1].update(levels_below=[0, 1])))
        self.assertIn("dungeon.levels_below", broken(lambda r: r["dungeon"].update(levels_below=[2, 9])))
        self.assertIn("landmarks.kinds[1].loot", broken(lambda r: r["landmarks"]["kinds"][0]["loot"].append({"blueprint": "gold"})))
        self.assertIn("noise", broken(lambda r: r["biomes"]["highlands"].pop("terrain_only")))  # only terrain biomes skip noise
        self.assertEqual(broken(lambda r: (r.pop("terrain"), r.pop("landmarks"))), "")  # both optional

    def test_save_is_gated(self):
        with self.assertRaises(PermissionError):
            worldgen.save_rules(self.root, self.rules, "agent")
        bad = copy.deepcopy(self.rules)
        bad["biomes"] = {}
        with self.assertRaises(worldgen.WorldgenError):
            worldgen.save_rules(self.root, bad, "gm")
        self.rules["biomes"]["grassland"]["ground"] = "#445533"
        self.assertTrue(worldgen.save_rules(self.root, self.rules, "coding")["saved"])
        self.assertEqual(worldgen.get_rules(self.root)["biomes"]["grassland"]["ground"], "#445533")

    def test_manifests_list_preview_discard(self):
        d = worldgen.world_dir(self.root, "w1")
        d.mkdir(parents=True)
        (d / "r_0_0.json").write_text(json.dumps(manifest()))
        (d / "r_1_0.json").write_text(json.dumps(manifest("r_1_0", visited=True)))
        listed = worldgen.list_regions(self.root, "w1")
        self.assertEqual([(r["key"], r["visited"], r["spawns"]) for r in listed], [("r_0_0", False, 2), ("r_1_0", True, 2)])
        text = worldgen.preview(worldgen.get_region(self.root, "w1", "r_0_0"))
        lines = text.splitlines()
        self.assertEqual(lines[0], "r_0_0 grassland dungeon")
        self.assertEqual(lines[1][8], "+")
        self.assertEqual(lines[2][1], "D")
        self.assertEqual(lines[3][2:4], "ab")
        self.assertEqual(lines[-1], "legend: a guard_patrol, b loot_cache")
        with self.assertRaises(worldgen.WorldgenError):
            worldgen.get_region(self.root, "w1", "../r_0_0")
        with self.assertRaises(worldgen.WorldgenError):
            worldgen.world_dir(self.root, "../x")
        with self.assertRaises(PermissionError):
            worldgen.discard_region(self.root, "w1", "r_0_0", "coding")
        with self.assertRaises(worldgen.WorldgenError):
            worldgen.discard_region(self.root, "w1", "r_1_0", "gm")
        self.assertEqual(worldgen.discard_region(self.root, "w1", "r_0_0", "gm"), {"discarded": "r_0_0"})
        self.assertEqual([r["key"] for r in worldgen.list_regions(self.root, "w1")], ["r_1_0"])

    def test_roads_join_standing_sites(self):
        import lore_api
        sites = [{"id": "s_a", "x": 0, "y": 0, "civ": "c1", "ruin": False, "destroyed": None},
                 {"id": "s_b", "x": 100, "y": 0, "civ": "c1", "ruin": False, "destroyed": None},
                 {"id": "s_c", "x": 100, "y": 30, "civ": "c2", "ruin": False, "destroyed": None},
                 {"id": "s_d", "x": 50, "y": 50, "civ": "", "ruin": True, "destroyed": 12}]
        roads = lore_api.roads(sites)
        self.assertEqual(roads, [["s_a", "s_b"], ["s_b", "s_c"]])  # shortest joins; the ruin gets none
        self.assertEqual(lore_api.roads(list(reversed(sites))), roads)  # order of input does not matter
        self.assertEqual(lore_api.roads(sites[:1]), [])

    def _town(self, key="r_0_0", visited=False, templates=("fantasy_townsfolk", "fantasy_townsfolk", "fantasy_town_guard")):
        m = manifest(key, visited)
        m.update(kind="overworld", place_name="Oakvale", settlement=True, world_seed=7, doors=[{"id": "door_0_0_0", "rect": [32.0, 96.0, 32.0, 32.0]}],
                 roads=[{"dir": "n", "rect": [224.0, 0.0, 64.0, 288.0]}],
                 buildings=[{"id": "bld_0_0_0", "kind": "house", "name": "House", "rect": [32.0, 32.0, 128.0, 128.0],
                             "floor": [64.0, 64.0, 64.0, 64.0], "door": "door_0_0_0"}],
                 residents=[{"id": f"res_0_0_{i}", "role": "guard" if "guard" in t else "resident", "template": t, "building": "",
                             "position": [80.0 + 32 * i, 400.0], "faction": "townsfolk", "blueprint": "townsperson",
                             "scene": "res://scenes/guard.tscn", "name": "Oakvale resident", "appearance": {}, "npc": None}
                            for i, t in enumerate(templates)])
        d = worldgen.world_dir(self.root, "w1")
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{key}.json").write_text(json.dumps(m))
        return m

    def test_terrain_and_levels_in_preview(self):
        m = manifest("r_2_0")
        m.update(kind="overworld", coast=["w"], rivers=["n"], elevation=0.3, below=1,
                 walls=[{"rect": [0.0, 0.0, 96.0, 512.0], "color": "#3b6ea5", "kind": "water"}],
                 landmark={"id": "lm_2_0", "kind": "cave", "name": "Wolf den", "rect": [160.0, 160.0, 224.0, 224.0]},
                 stairs=[{"id": "stairs_2_0_0_down", "dir": "down", "to": 1, "rect": [256.0, 288.0, 32.0, 32.0]}])
        level = manifest("r_2_0_d1")
        level.update(kind="level", depth=1, below=1, entrances=[], stairs=[{"id": "stairs_2_0_d1_up", "dir": "up", "to": 0, "rect": [160.0, 160.0, 32.0, 32.0]}])
        d = worldgen.world_dir(self.root, "w1")
        d.mkdir(parents=True)
        (d / "r_2_0.json").write_text(json.dumps(m))
        (d / "r_2_0_d1.json").write_text(json.dumps(level))
        lines = worldgen.preview(worldgen.get_region(self.root, "w1", "r_2_0")).splitlines()
        self.assertEqual(lines[1][:3], "~~~")
        self.assertEqual(lines[10][8], ">")
        self.assertIn("landmark: Wolf den (cave)", lines)
        self.assertIn("stairs_2_0_0_down to depth 1", lines)
        self.assertEqual(worldgen.preview(worldgen.get_region(self.root, "w1", "r_2_0_d1")).splitlines()[6][5], "<")
        listed = {r["key"]: r for r in worldgen.list_regions(self.root, "w1")}
        self.assertEqual((listed["r_2_0"]["landmark"], listed["r_2_0"]["levels_below"], listed["r_2_0"]["coast"]), ("Wolf den", 1, ["w"]))
        self.assertEqual(listed["r_2_0_d1"]["depth"], 1)
        with self.assertRaises(worldgen.WorldgenError):
            worldgen.get_region(self.root, "w1", "r_2_0_x1")

    def test_settlement_preview_and_listing(self):
        self._town()
        listed = worldgen.list_regions(self.root, "w1")[0]
        self.assertEqual((listed["settlement"], listed["buildings"], listed["roads"], listed["residents"], listed["residents_filled"]),
                         (True, 1, ["n"], 3, 0))
        lines = worldgen.preview(worldgen.get_region(self.root, "w1", "r_0_0")).splitlines()
        self.assertEqual(lines[0], "r_0_0 grassland overworld Oakvale")
        self.assertEqual(lines[2][7:9], "==")
        self.assertEqual(lines[4][1], "D")
        self.assertEqual(lines[13][2], "R")
        self.assertIn("bld_0_0_0 House (house)", lines)
        self.assertIn("res_0_0_2 guard: Oakvale resident (unfilled)", lines)

    def test_populate_fills_unvisited_settlements(self):
        import characters
        self._town()
        self._town("r_1_0", visited=True)
        with self.assertRaises(PermissionError):
            worldgen.populate(self.root, "w1", "director")
        # Nothing approved yet: every slot is reported, none filled.
        none = worldgen.populate(self.root, "w1", "gm")
        self.assertEqual(none["filled"], [])
        self.assertIn("not approved for campaign default", json.dumps(none["skipped"]))
        self.assertIn({"region": "r_1_0", "reason": "visited"}, none["skipped"])
        characters.decide(self.root, "templates", "fantasy_townsfolk", "approve", "gm", "default")
        some = worldgen.populate(self.root, "w1", "gm")
        self.assertEqual([f["slot"] for f in some["filled"]], ["res_0_0_0", "res_0_0_1"])
        self.assertEqual(some["regions"], ["r_0_0"])
        self.assertIn("fantasy_town_guard is not approved", json.dumps(some["skipped"]))
        m = worldgen.get_region(self.root, "w1", "r_0_0")
        slot = m["residents"][0]
        npc = characters.get_npc(self.root, slot["npc"]["npc_id"])
        self.assertTrue(characters.approved_for(npc, "default"))  # in the pool, ready to cast
        self.assertEqual(slot["name"], npc["name"])
        self.assertEqual(slot["appearance"], npc["appearance"])
        self.assertIn("sheet", slot["npc"]["components"])
        self.assertNotIn("appearance", slot["npc"]["components"])
        self.assertEqual(characters.appearance.validate_spec(characters.appearance.get_catalog(self.root), slot["appearance"], {"allow": ["fantasy"]}), [])
        self.assertNotEqual(m["residents"][0]["npc"]["npc_id"], m["residents"][1]["npc"]["npc_id"])
        self.assertIsNone(worldgen.get_region(self.root, "w1", "r_1_0")["residents"][0]["npc"])  # visited: untouched
        again = worldgen.populate(self.root, "w1", "gm", key="r_0_0")  # filled slots are kept
        self.assertEqual(again["filled"], [])
        self.assertEqual(worldgen.get_region(self.root, "w1", "r_0_0"), m)
        characters.decide(self.root, "templates", "fantasy_town_guard", "approve", "gm", "default")
        self.assertEqual([f["role"] for f in worldgen.populate(self.root, "w1", "gm")["filled"]], ["guard"])

    def test_pregenerate_limits(self):
        with self.assertRaises(worldgen.WorldgenError):
            worldgen.pregenerate(self.root, "w1", 1, 0, 0, 30, 30, godot="/bin/true")
        with self.assertRaises(worldgen.WorldgenError):
            worldgen.pregenerate(self.root, "w1", 1, 0, 0, 1, 1, godot="/no/such/godot")

    @unittest.skipUnless(os.environ.get("GODOT") and Path(os.environ.get("GODOT", "")).exists(), "GODOT not set")
    def test_pregenerate_through_godot(self):
        project = self.root / "project"
        shutil.copytree(PROJECT, project, ignore=shutil.ignore_patterns(".godot", "regions"))
        result = worldgen.pregenerate(project, "pre", 99, -1, 0, 1, 1)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["count"], 6)
        listed = worldgen.list_regions(project, "pre")
        self.assertEqual(len(listed), 6)
        self.assertFalse(any(r["visited"] for r in listed))
        again = worldgen.pregenerate(project, "pre2", 99, 0, 0, 0, 0)
        self.assertTrue(again["ok"])
        a, b = worldgen.get_region(project, "pre", "r_0_0"), worldgen.get_region(project, "pre2", "r_0_0")
        for m in (a, b):
            m.pop("world_id"), m.pop("generated_at")
        self.assertEqual(a, b)
        self.assertIn("r_0_0", worldgen.preview(a).splitlines()[0])
        self.assertTrue(a["settlement"] and a["buildings"] and a["residents"], "the start region is a settlement")
        self.assertTrue(all(slot["appearance"].get("parts") for slot in a["residents"]), "pregeneration dresses residents")
        self.assertEqual(worldgen.discard_region(project, "pre", "r_1_1", "gm"), {"discarded": "r_1_1"})


if __name__ == "__main__":
    unittest.main()
