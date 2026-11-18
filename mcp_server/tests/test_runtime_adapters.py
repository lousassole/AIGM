import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCHEMAS = ROOT / "godot_project" / "component_schemas"
RUNTIME = ROOT / "godot_project" / "addons" / "game_master" / "runtime"

class RuntimeAdapterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = json.loads((ROOT / "godot_project" / "runtime_adapters.json").read_text())

    def test_every_builtin_schema_has_adapter(self):
        schema_types = {p.stem for p in SCHEMAS.glob("*.json")}
        adapter_types = set(self.catalog["adapters"])
        self.assertEqual(schema_types, adapter_types)

    def test_every_catalog_script_exists(self):
        for entry in self.catalog["adapters"].values():
            self.assertTrue((RUNTIME / entry["script"]).is_file(), entry["script"])

    def test_entity_runtime_loads_all_builtin_adapters(self):
        source = (RUNTIME / "gm_entity_runtime.gd").read_text()
        for component_type in self.catalog["adapters"]:
            self.assertIn(f'"{component_type}": preload(', source)

    def test_health_adapter_exposes_damage_and_healing(self):
        source = (RUNTIME / "gm_health_component.gd").read_text()
        self.assertIn("func apply_damage", source)
        self.assertIn("func heal", source)
        self.assertIn("signal died", source)

    def test_inventory_adapter_enforces_both_capacities(self):
        source = (RUNTIME / "gm_inventory_component.gd").read_text()
        self.assertIn("items.size() >= slot_capacity", source)
        self.assertIn("current_weight() + _weight_of(item) > weight_capacity", source)

    def test_manifest_builder_is_registered_before_server_start(self):
        server = (ROOT / "mcp_server" / "server.py").read_text()
        self.assertIn('def build_entity_runtime_manifest', server)
        self.assertGreater(server.rfind('if __name__ == "__main__"'), server.find('def build_entity_runtime_manifest'))

    def test_navigation_perception_and_controller_schemas_have_adapters(self):
        for component_type in ("navigation", "perception", "player_controller"):
            self.assertIn(component_type, self.catalog["adapters"])
            self.assertTrue((SCHEMAS / f"{component_type}.json").is_file())

    def test_navigation_adapter_supports_both_agent_dimensions(self):
        source = (RUNTIME / "gm_navigation_component.gd").read_text()
        self.assertIn("NavigationAgent3D", source)
        self.assertIn("NavigationAgent2D", source)
        self.assertIn("func set_destination", source)

    def test_perception_adapter_supports_groups_range_and_line_of_sight(self):
        source = (RUNTIME / "gm_perception_component.gd").read_text()
        self.assertIn("get_nodes_in_group", source)
        self.assertIn("detection_range", source)
        self.assertIn("intersect_ray", source)
        self.assertIn("target_detected", source)

    def test_player_controller_uses_configurable_input_map_actions(self):
        source = (RUNTIME / "gm_player_controller_component.gd").read_text()
        self.assertIn("InputMap.has_action", source)
        self.assertIn("movement_component.move_direction", source)

    def test_interaction_enforces_optional_line_of_sight(self):
        source = (RUNTIME / "gm_interaction_component.gd").read_text()
        self.assertIn("_has_line_of_sight(actor)", source)
        self.assertIn("intersect_ray", source)

    def test_combat_resolves_health_by_component_type_not_child_name(self):
        source = (RUNTIME / "gm_combat_component.gd").read_text()
        self.assertIn('get_component_by_type("health")', source)

    def test_player_controller_resolves_movement_component_by_type(self):
        source = (RUNTIME / "gm_player_controller_component.gd").read_text()
        self.assertIn('get_component_by_type("movement")', source)

if __name__ == "__main__":
    unittest.main()
