import json
import tempfile
import unittest
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import creative_services as creative


class CreativeServicesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.provider = creative.register_provider(self.root, "art_vendor", "Art Vendor",
            ["image.generate", "image.edit", "image.concept"], models=["illustrator-v2"],
            secret_env_vars=["ART_VENDOR_API_KEY"])["provider"]

    def tearDown(self):
        self.tmp.cleanup()

    def make_job(self, capability="image.generate", **kwargs):
        return creative.create_job(self.root, "art_vendor", capability,
            "A painted fantasy fortress at dusk", model_id="illustrator-v2", **kwargs)["job"]

    def test_capability_catalog_lists_adapter(self):
        result = creative.list_capabilities()
        self.assertIn("audio.music", result["capabilities"])
        self.assertIn("manual_handoff", result["adapter_ids"])

    def test_provider_registration_never_stores_secret_values(self):
        raw = (self.root / "content/creative_services/providers.json").read_text()
        self.assertNotIn("API_KEY_VALUE", raw)
        self.assertIn("ART_VENDOR_API_KEY", raw)
        self.assertFalse(self.provider["credential_values_stored"])

    def test_provider_rejects_unknown_adapter(self):
        with self.assertRaises(ValueError):
            creative.register_provider(self.root, "bad", "Bad", ["image.generate"], adapter_id="arbitrary_code")

    def test_provider_rejects_unknown_capability(self):
        with self.assertRaises(ValueError):
            creative.register_provider(self.root, "bad", "Bad", ["image.magic"])

    def test_provider_settings_reject_secret_field_names(self):
        with self.assertRaises(ValueError):
            creative.register_provider(self.root, "bad", "Bad", ["image.generate"],
                                       settings={"api_key": "do-not-store"})

    def test_job_context_rejects_secret_field_names(self):
        with self.assertRaises(ValueError):
            creative.create_job(self.root, "art_vendor", "image.generate", "test",
                                context={"authorization_token": "do-not-store"})

    def test_provider_listing_filters_capability(self):
        self.assertEqual(creative.list_providers(self.root, "image.edit")["count"], 1)
        self.assertEqual(creative.list_providers(self.root, "audio.music")["count"], 0)

    def test_job_creation_is_queued_and_persistent(self):
        job = self.make_job()
        self.assertEqual(job["status"], "queued")
        self.assertEqual(creative.get_job(self.root, job["job_id"])["job_id"], job["job_id"])

    def test_job_rejects_provider_without_capability(self):
        with self.assertRaises(ValueError):
            self.make_job("audio.music")

    def test_job_rejects_unlisted_model(self):
        with self.assertRaises(ValueError):
            creative.create_job(self.root, "art_vendor", "image.generate", "test", model_id="unknown")

    def test_job_rejects_invalid_output_format(self):
        with self.assertRaises(ValueError):
            self.make_job(output_formats=["wav"])

    def test_manual_adapter_produces_handoff_without_network(self):
        job = self.make_job()
        result = creative.submit_job(self.root, job["job_id"])
        self.assertEqual(result["job"]["status"], "awaiting_external_provider")
        self.assertFalse(result["provider_api_call_made"])
        self.assertIn("delivery_instruction", result["job"]["handoff"])

    def test_submit_only_accepts_queued_jobs(self):
        job = self.make_job()
        creative.submit_job(self.root, job["job_id"])
        with self.assertRaises(ValueError):
            creative.submit_job(self.root, job["job_id"])

    def test_complete_job_accepts_only_files_from_incoming(self):
        job = self.make_job(); creative.submit_job(self.root, job["job_id"])
        incoming = self.root / "generated_resources/creative_services/incoming"
        incoming.mkdir(parents=True)
        (incoming / "concept.png").write_bytes(b"PNG-data")
        result = creative.complete_job(self.root, job["job_id"], ["concept.png"])
        self.assertEqual(result["job"]["status"], "awaiting_review")
        self.assertTrue(result["gm_approval_required"])
        self.assertFalse(result["assets_imported"])

    def test_complete_job_rejects_path_traversal(self):
        job = self.make_job(); creative.submit_job(self.root, job["job_id"])
        with self.assertRaises(ValueError):
            creative.complete_job(self.root, job["job_id"], ["../../outside.png"])

    def test_complete_job_rejects_wrong_media_extension(self):
        job = self.make_job(); creative.submit_job(self.root, job["job_id"])
        incoming = self.root / "generated_resources/creative_services/incoming"
        incoming.mkdir(parents=True); (incoming / "wrong.wav").write_bytes(b"audio")
        with self.assertRaises(ValueError):
            creative.complete_job(self.root, job["job_id"], ["wrong.wav"])

    def test_complete_job_rejects_symlink_artifact(self):
        job = self.make_job(); creative.submit_job(self.root, job["job_id"])
        incoming = self.root / "generated_resources/creative_services/incoming"
        incoming.mkdir(parents=True)
        outside = self.root / "outside.png"; outside.write_bytes(b"PNG")
        try:
            (incoming / "linked.png").symlink_to(outside)
        except (OSError, NotImplementedError):
            self.skipTest("Symlinks are unavailable")
        with self.assertRaises(ValueError):
            creative.complete_job(self.root, job["job_id"], ["linked.png"])

    def test_approval_imports_file_and_writes_provenance(self):
        job = self.make_job(); creative.submit_job(self.root, job["job_id"])
        incoming = self.root / "generated_resources/creative_services/incoming"
        incoming.mkdir(parents=True); (incoming / "concept.png").write_bytes(b"PNG-data")
        creative.complete_job(self.root, job["job_id"], ["concept.png"])
        result = creative.review_job(self.root, job["job_id"], "approve", "Looks good")
        self.assertEqual(result["job"]["status"], "approved")
        self.assertFalse(result["runtime_activation_performed"])
        artifact = result["job"]["artifacts"][0]
        imported = self.root / artifact["approved_path"]
        self.assertTrue(imported.exists())
        provenance = json.loads((self.root / artifact["provenance_path"]).read_text())
        self.assertEqual(provenance["provider_id"], "art_vendor")
        self.assertEqual(provenance["license_status"], "not_verified")

    def test_rejection_does_not_import(self):
        job = self.make_job(); creative.submit_job(self.root, job["job_id"])
        incoming = self.root / "generated_resources/creative_services/incoming"
        incoming.mkdir(parents=True); (incoming / "concept.png").write_bytes(b"PNG-data")
        creative.complete_job(self.root, job["job_id"], ["concept.png"])
        result = creative.review_job(self.root, job["job_id"], "reject", "Wrong style")
        self.assertEqual(result["job"]["status"], "rejected")
        self.assertFalse((self.root / "assets/images").exists())

    def test_cancelled_job_is_terminal(self):
        job = self.make_job()
        self.assertEqual(creative.cancel_job(self.root, job["job_id"])["job"]["status"], "cancelled")
        with self.assertRaises(ValueError):
            creative.cancel_job(self.root, job["job_id"])

    def test_list_jobs_filters_and_bounds(self):
        job = self.make_job()
        creative.submit_job(self.root, job["job_id"])
        self.assertEqual(creative.list_jobs(self.root, "awaiting_external_provider")["count"], 1)
        self.assertLessEqual(creative.list_jobs(self.root, limit=999)["limit"], 200)


if __name__ == "__main__":
    unittest.main()
