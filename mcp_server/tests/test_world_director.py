import json
import tempfile
import unittest
from pathlib import Path

class WorldDirectorProfileTests(unittest.TestCase):
    def test_default_profile_is_valid_and_least_privilege(self):
        path = Path(__file__).resolve().parents[2] / "godot_project/content/director_profiles/default_director.json"
        data = json.loads(path.read_text())
        self.assertEqual(data["profile_id"], "default_director")
        self.assertTrue(data["permissions"]["broadcast"])
        self.assertFalse(data["permissions"]["modify_world"])
        self.assertFalse(data["permissions"]["request_encounter"])

    def test_world_director_autoload_registered(self):
        project = Path(__file__).resolve().parents[2] / "godot_project/project.godot"
        text = project.read_text()
        self.assertIn('GMDirector="*res://addons/game_master/runtime/gm_world_director.gd"', text)

    def test_runtime_catalog_exposes_director_service(self):
        path = Path(__file__).resolve().parents[2] / "godot_project/runtime_adapters.json"
        data = json.loads(path.read_text())
        self.assertEqual(data["services"]["world_director"]["autoload"], "GMDirector")
        self.assertIn("permission_gated_action_requests", data["services"]["world_director"]["capabilities"])

if __name__ == "__main__":
    unittest.main()
