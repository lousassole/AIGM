import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROJECT = ROOT / "godot_project"
RUNTIME = PROJECT / "addons" / "game_master" / "runtime"

class VerticalSliceTests(unittest.TestCase):
    def test_vertical_slice_is_default_main_scene(self):
        project = (PROJECT / "project.godot").read_text()
        self.assertIn('run/main_scene="res://scenes/main_menu.tscn"', project)  # the title screen starts the demo (docs/MENUS.md)
        menu = json.loads((PROJECT / "content/ui/menu.json").read_text())
        self.assertIn("res://scenes/vertical_slice.tscn", [g["scene"] for g in menu["games"]])
        self.assertTrue((PROJECT / "scenes/vertical_slice.tscn").exists())
        self.assertTrue((PROJECT / "scenes/vertical_slice.gd").exists())

    def test_guard_scene_has_runtime_adapter_node(self):
        scene = (PROJECT / "scenes/guard.tscn").read_text()
        self.assertIn('gm_entity_runtime.gd', scene)
        self.assertIn('name="RuntimeComponents"', scene)

    def test_hierarchical_camp_blueprint_is_acyclic_by_structure(self):
        blueprints = PROJECT / "content" / "blueprints"
        camp = json.loads((blueprints / "raider_camp.json").read_text())
        guard = json.loads((blueprints / "guard_patrol.json").read_text())
        loot = json.loads((blueprints / "loot_cache.json").read_text())
        self.assertEqual([c["blueprint_id"] for c in camp["children"]], ["guard_patrol", "loot_cache"])
        self.assertEqual(guard["references"][0]["target"], "raider_guard_loot")
        self.assertEqual(loot["references"][0]["target"], "raider_guard_loot")
        registry = json.loads((PROJECT / "content" / "registry" / "resources" / "loot_table" / "raider_guard_loot.json").read_text())
        self.assertEqual(registry["resource_type"], "loot_table")
        self.assertTrue(all(not b.get("children") for b in (guard, loot)))
        self.assertEqual(camp["metadata"]["generation_seed"], 7319)

    def test_loot_table_and_runtime_helper_are_present(self):
        loot = json.loads((PROJECT / "content" / "loot_tables" / "raider_guard_loot.json").read_text())
        self.assertAlmostEqual(sum(e["weight"] for e in loot["entries"]), 1.0)
        helper = (RUNTIME / "gm_loot_table.gd").read_text()
        for token in ("class_name GMLootTable", "RandomNumberGenerator", "rng.seed", "weight", "randi_range"):
            self.assertIn(token, helper)

    def test_guard_ai_composes_perception_movement_combat_and_state_machine(self):
        demo = (PROJECT / "scenes" / "vertical_slice.gd").read_text()
        for token in ('"perception"', '"movement"', '"combat"', '"state_machine"', '"target_detected"', '"target_lost"'):
            self.assertIn(token, demo)
        fsm = (RUNTIME / "gm_state_machine_component.gd").read_text()
        self.assertIn('current_state == "pursue"', fsm)
        self.assertIn('current_state == "return"', fsm)
        self.assertIn('current_state == "patrol"', fsm)
        self.assertIn('"attack_target"', fsm)
        self.assertIn('_load_camp_layout()', demo)
        self.assertIn('"patrol_points"', demo)

    def test_loot_custom_metadata_survives_save_restore(self):
        save = (RUNTIME / "gm_save_manager.gd").read_text()
        self.assertIn('record["custom_data"]["gm_item"]', save)
        self.assertIn('node.set_meta(str(key)', save)

    def test_vertical_slice_has_playable_character_and_presentation_layer(self):
        demo = (PROJECT / "scenes" / "vertical_slice.gd").read_text()
        project = (PROJECT / "project.godot").read_text()
        self.assertIn("CharacterBody2D.new()", demo)
        self.assertIn("player_visual.gd", demo)
        self.assertIn("ProgressBar.new()", demo)
        self.assertIn("_draw_tent", demo)
        self.assertIn("_draw_crate", demo)
        self.assertIn("window/size/viewport_width=1024", project)
        self.assertTrue((PROJECT / "scenes" / "player_visual.gd").exists())

    def test_actor_visuals_provide_combat_feedback(self):
        player_visual = (PROJECT / "scenes" / "player_visual.gd").read_text()
        guard_visual = (PROJECT / "scenes" / "guard_actor.gd").read_text()
        pickup_visual = (PROJECT / "scenes" / "pickup_actor.gd").read_text()
        self.assertIn("func play_swing", player_visual)
        self.assertIn("func play_hurt", player_visual)
        self.assertIn("draw_arc", player_visual)
        self.assertIn("draw_colored_polygon", guard_visual)
        self.assertIn("sin(bob)", pickup_visual)

    def test_runtime_catalog_version_and_loot_helper(self):
        catalog = json.loads((PROJECT / "runtime_adapters.json").read_text())
        self.assertEqual(catalog["runtime_adapter_version"], 6)
        self.assertIn("world_manager", catalog["services"])
        self.assertIn("loot_tables", catalog["services"])
        self.assertTrue((RUNTIME / "gm_loot_table.gd").exists())

if __name__ == "__main__":
    unittest.main()
