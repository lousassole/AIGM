"""Focused tests for the registry-backed resource collection selector.

Run from this directory's parent with: python -m unittest discover -s tests
The MCP SDK is stubbed so these core data tests do not require an MCP host.
"""
import importlib.util
import sys
import tempfile
import types
import unittest
from pathlib import Path


class FakeMCP:
    def __init__(self, *args, **kwargs):
        pass

    def tool(self):
        return lambda function: function

    def run(self, *args, **kwargs):
        pass


mcp_pkg = types.ModuleType("mcp")
server_pkg = types.ModuleType("mcp.server")
fastmcp_mod = types.ModuleType("mcp.server.fastmcp")
fastmcp_mod.FastMCP = FakeMCP
sys.modules.update({"mcp": mcp_pkg, "mcp.server": server_pkg, "mcp.server.fastmcp": fastmcp_mod})
SERVER_PATH = Path(__file__).resolve().parents[1] / "server.py"
spec = importlib.util.spec_from_file_location("gm_server_under_test", SERVER_PATH)
server = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = server
spec.loader.exec_module(server)


class CollectionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name) / "godot_project"
        root.mkdir()
        server.ROOT = root
        server.CONTENT = root / "content"
        server.REGISTRY_ROOT = server.CONTENT / "registry" / "resources"
        server.COLLECTIONS = server.CONTENT / "collections"
        server.SELECTION_STATE = server.CONTENT / "registry" / "selection_state"
        for rid, tags, weight in [
            ("wall_a", ["stone", "dungeon"], 5),
            ("wall_b", ["stone", "dungeon", "damaged"], 2),
            ("wall_c", ["wood"], 1),
        ]:
            server.register_resource(rid, "texture", "asset", path=f"res://assets/{rid}.png",
                                     tags=tags, metadata={"biome": "underground"})
        server.create_resource_collection("dungeon_walls", [
            {"resource_id": "wall_a", "resource_type": "texture", "weight": 5},
            {"resource_id": "wall_b", "resource_type": "texture", "weight": 2},
            {"resource_id": "wall_c", "resource_type": "texture", "weight": 1},
        ], tags=["environment", "dungeon"])

    def tearDown(self):
        self.temp.cleanup()

    def test_registry_integration_and_filtering(self):
        self.assertEqual(server.get_resource("dungeon_walls")["resource_type"], "resource_collection")
        result = server.select_collection_resources("dungeon_walls", mode="weighted_random", count=3,
            resource_type="texture", required_tags=["stone", "dungeon"],
            excluded_tags=["damaged"], seed="crypt-01")
        self.assertEqual([x["resource_id"] for x in result["selected"]], ["wall_a"])

    def test_seeded_selection_is_reproducible(self):
        a = server.select_collection_resources("dungeon_walls", mode="weighted_random", count=2, seed="same")
        b = server.select_collection_resources("dungeon_walls", mode="weighted_random", count=2, seed="same")
        self.assertEqual(a["selected"], b["selected"])

    def test_fixed_and_sequential_modes(self):
        fixed = server.select_collection_resources("dungeon_walls", mode="fixed", count=1, fixed_ids=["wall_c"])
        self.assertEqual(fixed["selected"][0]["resource_id"], "wall_c")
        first = server.select_collection_resources("dungeon_walls", mode="sequential", count=1)
        second = server.select_collection_resources("dungeon_walls", mode="sequential", count=1)
        self.assertNotEqual(first["selected"][0]["resource_id"], second["selected"][0]["resource_id"])

    def test_invalid_update_is_not_saved(self):
        version = server.get_resource_collection("dungeon_walls")["version"]
        with self.assertRaises(FileNotFoundError):
            server.update_resource_collection("dungeon_walls", entries=[{"resource_id": "missing", "resource_type": "texture"}])
        self.assertEqual(server.get_resource_collection("dungeon_walls")["version"], version)


if __name__ == "__main__":
    unittest.main()
