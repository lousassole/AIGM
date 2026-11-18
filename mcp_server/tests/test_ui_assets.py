"""Asset governance: nothing reaches a screen unless it is an approved, intact, static, licensed file."""
import hashlib
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ui_fixtures import Project, apng, assets, gif, jpeg, png, webp_animated, webp_lossless  # noqa: E402


class SniffTests(unittest.TestCase):
    def test_accepts_static_formats_and_reads_dimensions(self):
        self.assertEqual(assets.sniff(png(20, 10))["width"], 20)
        self.assertEqual(assets.sniff(webp_lossless(32, 16))["height"], 16)
        self.assertEqual(assets.sniff(jpeg(40, 30))["width"], 40)

    def test_rejects_gif_apng_animated_webp_and_polyglots(self):
        for label, data in (("gif", gif()), ("apng", apng()), ("webp", webp_animated()),
                            ("trailing", png(trailing=b"GIF89a....")), ("junk", b"MZ\x90\x00"), ("empty", b"")):
            with self.assertRaises(ValueError, msg=label):
                assets.sniff(data)


class RegistrationTests(unittest.TestCase):
    def setUp(self):
        self.p = Project()

    def tearDown(self):
        self.p.cleanup()

    def test_register_starts_pending_and_pins_hash(self):
        record = self.p.register()
        self.assertEqual(record["status"], "pending")
        self.assertEqual(record["sha256"], hashlib.sha256(png()).hexdigest())

    def test_gif_is_rejected_even_when_renamed_to_png(self):
        for name in ("shrek.gif", "shrek.png"):
            with self.assertRaises(assets.AssetError, msg=name):
                self.p.register(name=name, data=gif())
        self.assertEqual(assets.list_assets(self.p.root, "pending")["count"], 0)

    def test_apng_and_animated_webp_rejected(self):
        with self.assertRaises(assets.AssetError):
            self.p.register(name="a.png", data=apng())
        with self.assertRaises(assets.AssetError):
            self.p.register(asset_id="ui.icon.w", name="w.webp", data=webp_animated())

    def test_extension_must_match_detected_format(self):
        with self.assertRaises(assets.AssetError):
            self.p.register(name="photo.jpg", data=png())

    def test_kind_limits(self):
        with self.assertRaises(assets.AssetError):
            self.p.register(data=png(300, 300))  # icon max 256
        with self.assertRaises(assets.AssetError):
            self.p.register(asset_id="ui.icon.j", name="j.jpg", data=jpeg())  # jpg not allowed for icons
        self.p.register(asset_id="ui.image.j", kind="image", name="j.jpg", data=jpeg(300, 300))

    def test_ids_must_not_look_like_files(self):
        for bad in ("ui.icon.png", "shrek", "UI.icon.x", "../x.y", "ui..x"):
            with self.assertRaises(ValueError, msg=bad):
                self.p.register(asset_id=bad)

    def test_source_must_stay_inside_incoming(self):
        outside = self.p.root / "secret.png"
        outside.write_bytes(png())
        for bad in ("../../secret.png", str(outside), "missing.png"):
            with self.assertRaises((ValueError, FileNotFoundError), msg=bad):
                assets.register_asset(self.p.root, "ui.icon.x", "icon", bad, {"type": "original", "holder": "h"},
                                      {"origin": "created", "creator": "c"})

    @unittest.skipUnless(hasattr(os, "symlink"), "symlinks unavailable")
    def test_symlinks_refused(self):
        target = self.p.root / "real.png"
        target.write_bytes(png())
        link = self.p.root / "generated_resources" / "creative_services" / "incoming" / "link.png"
        link.symlink_to(target)
        with self.assertRaises(ValueError):
            assets.register_asset(self.p.root, "ui.icon.x", "icon", "link.png", {"type": "original", "holder": "h"},
                                  {"origin": "created", "creator": "c"})

    def test_license_and_provenance_are_required(self):
        with self.assertRaises(ValueError):
            self.p.register(license={"type": "original", "holder": ""})
        with self.assertRaises(ValueError):
            self.p.register(license={"type": "stolen", "holder": "x"})
        with self.assertRaises(ValueError):
            self.p.register(provenance={"origin": "found", "creator": "x"})
        with self.assertRaises(ValueError):
            self.p.register(role="intern")

    def test_duplicate_id_refused(self):
        self.p.register()
        with self.assertRaises(FileExistsError):
            self.p.register(name="again.png")


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.p = Project()

    def tearDown(self):
        self.p.cleanup()

    def test_approval_needs_explicit_gm_flag(self):
        self.p.register()
        with self.assertRaises(PermissionError):
            assets.review_asset(self.p.root, "ui.icon.test", "approve")
        with self.assertRaises(PermissionError):
            assets.review_asset(self.p.root, "ui.icon.test", "approve", reviewed_by_gm=False)
        self.assertEqual(self.p.approve()["status"], "approved")

    def test_unknown_license_cannot_be_approved(self):
        self.p.register(license={"type": "unknown", "holder": "someone"})
        with self.assertRaises(ValueError):
            self.p.approve()

    def test_imported_assets_need_rights_confirmation(self):
        self.p.register(provenance={"origin": "imported", "creator": "web"})
        with self.assertRaises(PermissionError):
            self.p.approve()
        self.assertEqual(self.p.approve(rights_confirmed=True)["status"], "approved")

    def test_reject_deletes_file_and_denylists_bytes_under_any_id(self):
        record = self.p.register()
        assets.review_asset(self.p.root, "ui.icon.test", "reject", "off style", reviewed_by_gm=True)
        self.assertFalse((self.p.root / record["file"]).exists())
        with self.assertRaises(assets.AssetError):
            self.p.register(asset_id="ui.icon.second", name="second.png")  # same bytes, new ID

    def test_swapped_file_is_quarantined_and_unusable(self):
        record = self.p.register()
        self.p.approve()
        (self.p.root / record["file"]).write_bytes(png(seed=9))  # swap after approval
        self.assertFalse(assets.verify_asset(self.p.root, "ui.icon.test")["ok"])
        self.assertEqual(assets.get_asset(self.p.root, "ui.icon.test")["status"], "quarantined")
        with self.assertRaises(assets.AssetError):
            assets.resolve_asset(self.p.root, "ui.icon.test")

    def test_file_changed_before_approval_is_refused(self):
        record = self.p.register()
        (self.p.root / record["file"]).write_bytes(gif())
        with self.assertRaises(assets.AssetError):
            self.p.approve()

    def test_revoke_withdraws_and_denylists(self):
        record = self.p.register()
        self.p.approve()
        with self.assertRaises(PermissionError):
            assets.revoke_asset(self.p.root, "ui.icon.test", "no")
        assets.revoke_asset(self.p.root, "ui.icon.test", "rights issue", reviewed_by_gm=True)
        self.assertFalse((self.p.root / record["file"]).exists())
        with self.assertRaises(assets.AssetError):
            assets.resolve_asset(self.p.root, "ui.icon.test")
        with self.assertRaises(assets.AssetError):
            self.p.register(asset_id="ui.icon.again", name="again.png")

    def test_resolve_enforces_status_and_kind(self):
        self.p.register()
        with self.assertRaises(assets.AssetError):
            assets.resolve_asset(self.p.root, "ui.icon.test")  # pending
        self.p.approve()
        self.assertEqual(assets.resolve_asset(self.p.root, "ui.icon.test", ["icon"])["kind"], "icon")
        with self.assertRaises(assets.AssetError):
            assets.resolve_asset(self.p.root, "ui.icon.test", ["panel_skin"])
        with self.assertRaises(assets.AssetError):
            assets.resolve_asset(self.p.root, "ui.icon.missing")

    def test_bundled_starter_asset_verifies(self):
        self.assertTrue(assets.verify_asset(self.p.root, "ui.icon.save")["ok"])
        self.assertEqual(assets.verify_all(self.p.root)["failures"], [])


if __name__ == "__main__":
    unittest.main()
