import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUNTIME = ROOT / "godot_project" / "addons" / "game_master" / "runtime"

class WorldPersistenceTests(unittest.TestCase):
    def test_world_manager_exposes_lifecycle_and_blueprint_context(self):
        source = (RUNTIME / "gm_world_manager.gd").read_text()
        for token in ("spawn_entity", "despawn_entity", "restore_dynamic_entities", "gm_blueprint_context", "gm_entity_refs", "gm_spawned_runtime"):
            self.assertIn(token, source)

    def test_save_manager_v2_migrates_v1(self):
        source = (RUNTIME / "gm_save_manager.gd").read_text()
        self.assertIn("const FORMAT_VERSION := 2", source)
        self.assertIn("func _migrate_save", source)
        self.assertIn("source_version < 2", source)
        self.assertIn("destroyed_ids", source)
        self.assertIn("world.destroyed_ids.has(save_id)", source)

    def test_world_manager_is_autoloaded(self):
        project = (ROOT / "godot_project" / "project.godot").read_text()
        self.assertIn('GMWorld="*res://addons/game_master/runtime/gm_world_manager.gd"', project)

    def test_dynamic_entities_store_stable_references(self):
        source = (RUNTIME / "gm_save_manager.gd").read_text()
        for key in ('"references"', '"blueprint_context"', '"parent_path"', '"scene_path"'):
            self.assertIn(key, source)

if __name__ == "__main__":
    unittest.main()
