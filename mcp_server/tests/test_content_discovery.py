import json
import tempfile
import unittest
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import content_discovery as discovery


class ContentDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.package("ashen_ruins", "1.2.0", {
            "title": "Ashen Ruins Environment", "description": "Dark fantasy ruined keep and volcanic wasteland",
            "categories": ["environment", "world"], "tags": ["dark-fantasy", "ruins", "volcanic", "medieval"],
            "required_components": ["navigation", "health"], "godot_compatibility": ">=4.5", "framework_compatibility": ">=1.0",
            "dependencies": [{"package_id": "shared_fx", "version": "^1.0.0"}]
        }, trust="approved", active=True)
        self.package("shared_fx", "1.1.0", {"title": "Shared Effects", "tags": ["effects"]}, trust="approved", active=True)
        self.package("untested_audio", "1.0.0", {"title": "Dark Ambient Audio", "tags": ["dark-fantasy", "audio", "ambient"]}, trust="untrusted", active=False)

    def tearDown(self):
        self.tmp.cleanup()

    def package(self, pid, version, extra, trust="untrusted", active=False):
        path = self.root / "content/community_packages" / pid / version
        path.mkdir(parents=True, exist_ok=True)
        manifest = {"package_id": pid, "version": version, "title": pid, "description": "", "categories": [],
                    "tags": [], "dependencies": [], "required_components": [], "godot_compatibility": ">=4.5",
                    "framework_compatibility": ">=1.0"}
        manifest.update(extra)
        (path / "gm_package.json").write_text(json.dumps(manifest), encoding="utf-8")
        (path / "INSTALL_INFO.json").write_text(json.dumps({"trust_status": trust, "activated": active}), encoding="utf-8")

    def test_recommendations_match_profile_tags_and_categories(self):
        result = discovery.recommend_content(self.root, {"genre": "dark fantasy", "tags": ["ruins", "volcanic"],
            "godot_version": "4.5.1", "framework_version": "1.2.0", "supported_components": ["navigation", "health"]})
        self.assertEqual(result["recommendations"][0]["package_id"], "ashen_ruins")
        self.assertEqual(result["recommendations"][0]["compatibility"]["issues"], [])
        self.assertTrue(result["advisory_only"])
        self.assertFalse(result["installs_performed"])

    def test_untrusted_package_is_flagged_and_can_be_filtered(self):
        all_items = discovery.recommend_content(self.root, {"tags": ["dark-fantasy"]})["recommendations"]
        audio = next(x for x in all_items if x["package_id"] == "untested_audio")
        self.assertTrue(audio["gm_approval_required"])
        approved_only = discovery.recommend_content(self.root, {"tags": ["dark-fantasy"]}, include_untrusted=False)
        self.assertNotIn("untested_audio", {x["package_id"] for x in approved_only["recommendations"]})

    def test_compatibility_gaps_are_explained(self):
        result = discovery.recommend_content(self.root, {"tags": ["ruins"], "godot_version": "4.2.0",
            "framework_version": "0.8.0", "supported_components": ["navigation"]})
        item = result["recommendations"][0]
        self.assertFalse(item["compatibility"]["compatible"])
        self.assertIn("health", item["compatibility"]["missing_components"])
        self.assertTrue(item["compatibility"]["issues"])

    def test_explain_match_reports_dependencies_and_trust(self):
        result = discovery.explain_package_match(self.root, "ashen_ruins", {"tags": ["ruins"]})
        self.assertEqual(result["dependencies"][0]["package_id"], "shared_fx")
        self.assertEqual(result["trust_status"], "approved")
        self.assertTrue(result["no_changes_performed"])

    def test_missing_package_explanation_fails_clearly(self):
        with self.assertRaises(FileNotFoundError):
            discovery.explain_package_match(self.root, "not_installed", {})

    def test_curated_collections_are_recommended_as_bundles(self):
        collection_root = self.root / "content/community_collections"
        collection_root.mkdir(parents=True, exist_ok=True)
        (collection_root / "ashen_kingdom.json").write_text(json.dumps({
            "collection_id": "ashen_kingdom", "version": "1.0.0", "title": "The Ashen Kingdom",
            "description": "A dark fantasy kingdom setting", "tags": ["dark-fantasy", "kingdom"],
            "packages": [{"package_id": "ashen_ruins", "version": "^1.0.0", "role": "environment"}]
        }), encoding="utf-8")
        result = discovery.recommend_content(self.root, {"tags": ["dark-fantasy"]})
        self.assertEqual(result["collection_recommendations"][0]["collection_id"], "ashen_kingdom")
        self.assertEqual(result["collection_recommendations"][0]["installed_member_count"], 1)

    def test_result_limit_is_bounded(self):
        result = discovery.recommend_content(self.root, {"tags": ["dark-fantasy", "audio"]}, limit=1000)
        self.assertLessEqual(len(result["recommendations"]), 50)


if __name__ == "__main__":
    unittest.main()
