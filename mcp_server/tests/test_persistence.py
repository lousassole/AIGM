import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROJECT = ROOT / "godot_project"

class PersistenceTests(unittest.TestCase):
    def test_save_manager_is_registered_as_autoload(self):
        project = (PROJECT / "project.godot").read_text()
        self.assertIn('GMSaves="*res://addons/game_master/runtime/gm_save_manager.gd"', project)

    def test_supported_components_expose_persistence_hooks(self):
        for name in ("health", "inventory", "quest", "faction", "state_machine"):
            source = (PROJECT / "addons/game_master/runtime" / f"gm_{name}_component.gd").read_text()
            self.assertIn("func capture_state()", source, name)
            self.assertIn("func restore_state(", source, name)

    def test_demo_scene_is_project_startup(self):
        project = (PROJECT / "project.godot").read_text()
        self.assertIn('run/main_scene="res://scenes/main_menu.tscn"', project)  # the title screen starts the demo (docs/MENUS.md)
        menu = json.loads((PROJECT / "content/ui/menu.json").read_text())
        self.assertIn("res://scenes/vertical_slice.tscn", [g["scene"] for g in menu["games"]])
        self.assertTrue((PROJECT / "scenes/gameplay_test.tscn").exists())
        self.assertTrue((PROJECT / "scenes/gameplay_test.gd").exists())

    def test_persistent_entity_ids_and_save_controls_exist(self):
        demo = (PROJECT / "scenes/gameplay_test.gd").read_text()
        for marker in ('"demo_player"', '"demo_raider"', '"save_game"', '"load_game"'):
            self.assertIn(marker, demo)
        self.assertIn('add_to_group("gm_persistent")', demo)

    def test_catalog_documents_save_service(self):
        catalog = json.loads((PROJECT / "runtime_adapters.json").read_text())
        self.assertEqual(catalog["runtime_adapter_version"], 6)
        self.assertIn("save_manager", catalog["services"])

if __name__ == "__main__":
    unittest.main()
