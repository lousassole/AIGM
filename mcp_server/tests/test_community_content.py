import hashlib
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import community_content as cc


class CommunityContentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "project"
        self.root.mkdir()
        (self.root / "content" / "blueprints").mkdir(parents=True)
        self.source = self.root / "content" / "blueprints" / "camp.json"
        self.source.write_text(json.dumps({"blueprint_id": "camp", "entities": []}), encoding="utf-8")
        self.export = self.root / "exports" / "community_packages"

    def tearDown(self):
        self.temp.cleanup()

    def build(self, package_id="test_camp", metadata=None, files=None):
        return cc.create_archive(self.root, self.export, package_id,
            metadata or {"title": "Test Camp", "author": "Tester", "categories": ["blueprint"], "tags": ["camp"]},
            files or ["content/blueprints/camp.json"])

    def test_create_validate_install_and_search(self):
        built = self.build()
        report = cc.validate_archive(self.root / built["package_path"])
        self.assertTrue(report["valid"], report["errors"])
        installed = cc.install_archive(self.root, self.root / built["package_path"])
        self.assertFalse(installed["activated"])
        self.assertFalse(installed["scripts_executed"])
        self.assertEqual(len(cc.search_installed(self.root, "test camp", tags=["camp"])), 1)
        self.assertEqual(cc.get_dependencies(self.root, "test_camp")["all_satisfied"], True)

    def test_hash_tampering_is_detected(self):
        built = self.build()
        path = self.root / built["package_path"]
        tampered = self.export / "tampered.gmpackage"
        with zipfile.ZipFile(path) as src, zipfile.ZipFile(tampered, "w") as dst:
            for info in src.infolist():
                data = src.read(info.filename)
                if info.filename.endswith("camp.json"):
                    data += b" "
                dst.writestr(info.filename, data)
        report = cc.validate_archive(tampered)
        self.assertFalse(report["valid"])
        self.assertTrue(any("SHA-256 mismatch" in e for e in report["errors"]))

    def test_zip_slip_rejected(self):
        archive = self.export / "evil.gmpackage"
        self.export.mkdir(parents=True, exist_ok=True)
        manifest = {"package_format_version": 1, "package_id": "evil_pack", "version": "1.0",
            "title": "Evil", "author": "x", "files": [], "dependencies": []}
        with zipfile.ZipFile(archive, "w") as zf:
            zf.writestr(cc.MANIFEST_NAME, json.dumps(manifest))
            zf.writestr("../outside.txt", "no")
        with self.assertRaises(ValueError):
            cc.validate_archive(archive)

    def test_dependency_blocks_uninstall(self):
        self.build("base_pack")
        self.build("dependent_pack", {"title": "Dependent", "author": "Tester",
            "dependencies": [{"package_id": "base_pack", "version": "1.0.0"}]})
        for path in self.export.glob("*.gmpackage"):
            cc.install_archive(self.root, path)
        with self.assertRaisesRegex(ValueError, "required by"):
            cc.uninstall_package(self.root, "base_pack")
        cc.uninstall_package(self.root, "dependent_pack")
        cc.uninstall_package(self.root, "base_pack")


    def test_inspect_and_explicit_approval_lifecycle(self):
        built = self.build()
        archive = self.root / built["package_path"]
        cc.install_archive(self.root, archive)
        review = cc.inspect_installed_package(self.root, "test_camp")
        self.assertTrue(review["integrity_valid"])
        self.assertEqual(review["trust_status"], "untrusted")
        self.assertFalse(review["active"])
        approved = cc.set_package_trust_state(self.root, "test_camp", "approve_activate", reason="Reviewed by GM")
        self.assertTrue(approved["active"])
        self.assertEqual(approved["trust_status"], "approved")
        self.assertTrue(cc.list_installed(self.root)[0]["active"])
        disabled = cc.set_package_trust_state(self.root, "test_camp", "disable")
        self.assertFalse(disabled["active"])
        self.assertEqual(disabled["trust_status"], "approved")
        quarantined = cc.set_package_trust_state(self.root, "test_camp", "quarantine", reason="Suspicious asset")
        self.assertFalse(quarantined["active"])
        self.assertEqual(quarantined["trust_status"], "quarantined")
        self.assertFalse(quarantined["scripts_executed"])

    def test_activation_refuses_tampered_installed_payload(self):
        built = self.build()
        cc.install_archive(self.root, self.root / built["package_path"])
        installed_file = self.root / "content" / "community_packages" / "test_camp" / "1.0.0" / "content" / "blueprints" / "camp.json"
        installed_file.write_text('{"tampered":true}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "integrity check failed"):
            cc.set_package_trust_state(self.root, "test_camp", "approve_activate")

    def test_semver_dependency_constraints_are_shared_with_activation_gate(self):
        self.build("base_pack", {"title": "Base", "author": "Tester"})
        self.build("dependent_pack", {"title": "Dependent", "author": "Tester",
            "dependencies": [{"package_id": "base_pack", "version": "^1.0.0"}]})
        for path in self.export.glob("*.gmpackage"):
            cc.install_archive(self.root, path)
        report = cc.get_dependencies(self.root, "dependent_pack")
        self.assertTrue(report["all_satisfied"])
        activated = cc.set_package_trust_state(self.root, "dependent_pack", "approve_activate")
        self.assertTrue(activated["active"])

    def test_activation_requires_dependencies(self):
        self.build("dependent_pack", {"title": "Dependent", "author": "Tester",
            "dependencies": [{"package_id": "missing_pack", "version": "1.0.0"}]})
        archive = next(self.export.glob("*.gmpackage"))
        cc.install_archive(self.root, archive)
        with self.assertRaisesRegex(ValueError, "dependencies"):
            cc.set_package_trust_state(self.root, "dependent_pack", "approve_activate")

    def test_quarantined_package_can_only_be_reactivated_by_explicit_approval(self):
        built = self.build()
        cc.install_archive(self.root, self.root / built["package_path"])
        cc.set_package_trust_state(self.root, "test_camp", "quarantine")
        result = cc.set_package_trust_state(self.root, "test_camp", "approve_activate", reason="Re-reviewed")
        self.assertTrue(result["active"])
        self.assertEqual(result["trust_status"], "approved")


    def test_inspection_flags_scripts_without_executing_them(self):
        script = self.root / "content" / "blueprints" / "review_me.gd"
        script.write_text("extends Node\n", encoding="utf-8")
        built = self.build("script_pack", files=["content/blueprints/camp.json", "content/blueprints/review_me.gd"])
        cc.install_archive(self.root, self.root / built["package_path"])
        review = cc.inspect_installed_package(self.root, "script_pack")
        self.assertTrue(review["scripts_or_binaries_present"])
        self.assertTrue(any(x["script_or_binary"] for x in review["files"]))
        self.assertFalse(review["scripts_executed"])
        self.assertFalse(review["scripts_execute_on_activation"])

    def test_source_path_cannot_escape_project(self):
        outside = Path(self.temp.name) / "secret.txt"
        outside.write_text("secret")
        with self.assertRaises(ValueError):
            cc.create_archive(self.root, self.export, "leak_test", {"title": "x", "author": "x"}, ["../secret.txt"])


if __name__ == "__main__":
    unittest.main()
