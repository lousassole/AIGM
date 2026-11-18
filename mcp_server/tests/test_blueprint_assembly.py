"""Tests for hierarchical blueprint compilation and manifest generation."""
import importlib.util
import sys
import tempfile
import types
import unittest
from pathlib import Path

class FakeMCP:
    def __init__(self, *args, **kwargs): pass
    def tool(self): return lambda function: function
    def run(self, *args, **kwargs): pass

mcp_pkg = types.ModuleType("mcp")
server_pkg = types.ModuleType("mcp.server")
fastmcp_mod = types.ModuleType("mcp.server.fastmcp")
fastmcp_mod.FastMCP = FakeMCP
sys.modules.update({"mcp": mcp_pkg, "mcp.server": server_pkg, "mcp.server.fastmcp": fastmcp_mod})
SERVER_PATH = Path(__file__).resolve().parents[1] / "server.py"
spec = importlib.util.spec_from_file_location("gm_assembly_test", SERVER_PATH)
server = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = server
spec.loader.exec_module(server)

class AssemblyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name) / "project"
        root.mkdir()
        server.ROOT = root
        server.CONTENT = root / "content"
        server.BLUEPRINTS = server.CONTENT / "blueprints"
        server.INSTANCES = server.CONTENT / "instances"
        server.REGISTRY_ROOT = server.CONTENT / "registry" / "resources"
        server.COLLECTIONS = server.CONTENT / "collections"
        server.SELECTION_STATE = server.CONTENT / "registry" / "selection_state"
        server.create_prefab_blueprint("room", {
            "dimension": "2d",
            "parameters": {"theme": {"type": "enum", "options": ["stone", "ice"], "default": "stone"},
                           "difficulty": {"type": "integer", "default": 1, "min": 1, "max": 5}},
            "components": [], "references": []
        })
        server.create_prefab_blueprint("guard_post", {
            "parameters": {"difficulty": {"type": "integer", "default": 1, "min": 1, "max": 5}},
            "children": [{"blueprint_id": "room", "instance_id": "guard_room", "parameters": {"difficulty": 3},
                          "transform": {"position": {"x": 64, "y": 0}}}]
        })

    def tearDown(self): self.temp.cleanup()

    def test_expands_children_and_inherits_overrides(self):
        result = server.compile_blueprint_instance("guard_post", "instance_a", seed="seed")
        manifest = result["manifest"]
        self.assertEqual(manifest["summary"]["blueprint_instances"], 2)
        child = manifest["instances"][1]
        self.assertEqual(child["parent_instance_id"], "instance_a")
        self.assertEqual(child["parameters"]["difficulty"], 3)
        self.assertEqual(child["parameters"]["theme"], "stone")
        self.assertEqual(child["transform"]["position"]["x"], 64)

    def test_invalid_parameter_override_rejected(self):
        with self.assertRaises(ValueError):
            server.compile_blueprint_instance("guard_post", "bad_instance", parameters={"difficulty": 99})

    def test_inheritance_merges_parameters_and_children(self):
        server.create_prefab_blueprint("base_structure", {
            "parameters": {"theme": {"type": "enum", "options": ["stone", "ice"], "default": "ice"}},
            "children": [{"blueprint_id": "room", "instance_id": "base_room"}],
        })
        server.create_prefab_blueprint("fortified_structure", {
            "extends": "base_structure",
            "children": [{"blueprint_id": "room", "instance_id": "extra_room"}],
        })
        result = server.compile_blueprint_instance("fortified_structure", "fortress")
        self.assertEqual([x["instance_id"] for x in result["manifest"]["instances"]],
                         ["fortress", "base_room", "extra_room"])
        self.assertEqual(result["manifest"]["instances"][1]["parameters"]["theme"], "ice")

    def test_manifest_is_persisted(self):
        server.compile_blueprint_instance("room", "saved_instance", seed="fixed")
        manifest = server.get_blueprint_instance_manifest("saved_instance")
        self.assertEqual(manifest["seed"], "fixed")

    def test_existing_manifest_is_not_overwritten(self):
        server.compile_blueprint_instance("room", "unique_instance")
        with self.assertRaises(FileExistsError):
            server.compile_blueprint_instance("room", "unique_instance")

if __name__ == "__main__": unittest.main()
