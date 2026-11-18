import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "godot_project"
RUNTIME = ROOT / "addons" / "game_master" / "runtime"

class GameplayFrameworkTests(unittest.TestCase):
    def test_new_component_schemas_are_valid_json(self):
        for name in ("faction", "hitbox", "hurtbox", "quest", "state_machine"):
            with self.subTest(component=name):
                schema = json.loads((ROOT / "component_schemas" / f"{name}.json").read_text())
                self.assertEqual(schema["component_type"], name)
                self.assertIsInstance(schema["fields"], dict)

    def test_runtime_catalog_and_adapters_match(self):
        catalog = json.loads((ROOT / "runtime_adapters.json").read_text())
        self.assertEqual(catalog["runtime_adapter_version"], 6)
        runtime_script = (RUNTIME / "gm_entity_runtime.gd").read_text()
        for name in ("faction", "hitbox", "hurtbox", "quest", "state_machine"):
            with self.subTest(component=name):
                self.assertIn(f'"{name}": preload("gm_{name}_component.gd")', runtime_script)
                self.assertIn(name, catalog["adapters"])
                self.assertTrue((RUNTIME / f"gm_{name}_component.gd").exists())

    def test_event_bus_is_autoloaded_and_used_by_base_component(self):
        project = (ROOT / "project.godot").read_text()
        base = (RUNTIME / "gm_runtime_component.gd").read_text()
        self.assertIn('GMEvents="*res://addons/game_master/runtime/gm_event_bus.gd"', project)
        self.assertIn('bus.publish(event_name, envelope)', base)

    def test_quest_and_state_machine_subscribe_and_disconnect(self):
        for name in ("gm_quest_component.gd", "gm_state_machine_component.gd"):
            source = (RUNTIME / name).read_text()
            self.assertIn("event_published.connect(_on_event)", source)
            self.assertIn("event_published.disconnect(_on_event)", source)

if __name__ == "__main__":
    unittest.main()
