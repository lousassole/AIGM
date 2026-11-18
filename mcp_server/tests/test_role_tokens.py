import subprocess
import sys
import unittest
from pathlib import Path

import ui_fixtures as fx
import role_tokens
import server

TOOL = Path(__file__).resolve().parents[1] / "tools" / "role_tokens.py"
SCREEN = {"kind": "screen", "id": "tok_screen", "version": 1, "theme": "default", "layer": 10,
          "root": {"id": "tok_screen", "type": "panel", "children": [{"id": "t", "type": "label", "props": {"text_key": "ui.close"}}]}}


class RoleTokenTests(unittest.TestCase):
    def setUp(self):
        self.p = fx.Project()
        self._root = server.ROOT
        server.ROOT = self.p.root

    def tearDown(self):
        server.ROOT = self._root
        self.p.cleanup()

    def test_without_tokens_the_role_is_a_convention(self):
        self.assertFalse(role_tokens.enforced(self.p.root))
        self.assertEqual(role_tokens.resolve(self.p.root, "art", None), "art")
        server.ui_create("screen", "tok_screen", SCREEN, role="coding")

    def test_tokens_turn_enforcement_on(self):
        coding = role_tokens.issue(self.p.root, "coding", "coder")
        art = role_tokens.issue(self.p.root, "art", "painter")
        with self.assertRaises(PermissionError):
            server.ui_create("screen", "tok_screen", SCREEN, role="coding")
        with self.assertRaises(PermissionError):
            server.ui_create("screen", "tok_screen", SCREEN, role_token="forged")
        with self.assertRaises(PermissionError):
            server.ui_create("screen", "tok_screen", SCREEN, role="coding", role_token=art)
        server.ui_create("screen", "tok_screen", SCREEN, role_token=coding)
        with self.assertRaises(PermissionError):  # art may not change layout or content fields
            server.ui_update("screen", "tok_screen", {"layer": 11}, role_token=art)

    def test_tokens_are_hashed_and_revocable(self):
        token = role_tokens.issue(self.p.root, "coding", "coder")
        raw = (self.p.root / "content/ui/role_tokens.json").read_text()
        self.assertNotIn(token, raw)
        self.assertEqual(role_tokens.revoke(self.p.root, "coder"), 1)
        self.assertFalse(role_tokens.enforced(self.p.root))
        role_tokens.issue(self.p.root, "gm", "host")
        with self.assertRaises(PermissionError):
            role_tokens.resolve(self.p.root, None, token)

    def test_gm_actions_need_a_gm_token(self):
        gm = role_tokens.issue(self.p.root, "gm", "host")
        art = role_tokens.issue(self.p.root, "art", "painter")
        server.ui_asset_register("ui.icon.tok", "icon", self.p.incoming("tok.png", fx.png()),
                                 {"type": "original", "holder": "studio"}, {"origin": "created", "creator": "tester"}, role_token=art)
        for bad in (None, art, "forged"):
            with self.assertRaises(PermissionError):
                server.ui_asset_review("ui.icon.tok", "approve", reviewed_by_gm=True, role_token=bad)
        rec = server.ui_asset_review("ui.icon.tok", "approve", reviewed_by_gm=True, role_token=gm)
        self.assertEqual(rec["status"], "approved")
        with self.assertRaises(PermissionError):
            server.ui_asset_revoke("ui.icon.tok", "test", reviewed_by_gm=True, role_token=art)
        server.ui_asset_revoke("ui.icon.tok", "test", reviewed_by_gm=True, role_token=gm)

    def test_registration_role_comes_from_the_token(self):
        coding = role_tokens.issue(self.p.root, "coding", "coder")
        rec = server.ui_asset_register("ui.icon.who", "icon", self.p.incoming("who.png", fx.png(seed=3)),
                                       {"type": "original", "holder": "studio"}, {"origin": "created", "creator": "tester"},
                                       role_token=coding)
        self.assertEqual(rec["registered_by"], "coding")

    def test_validation(self):
        with self.assertRaises(ValueError):
            role_tokens.issue(self.p.root, "admin", "x")
        with self.assertRaises(ValueError):
            role_tokens.issue(self.p.root, "art", "../bad")
        role_tokens.issue(self.p.root, "art", "dup")
        with self.assertRaises(ValueError):
            role_tokens.issue(self.p.root, "art", "dup")

    def test_cli(self):
        run = lambda *a: subprocess.run([sys.executable, str(TOOL), "--project", str(self.p.root), *a],
                                        capture_output=True, text=True)
        out = run("issue", "gm", "host")
        self.assertEqual(out.returncode, 0, out.stderr)
        token = out.stdout.strip().splitlines()[-1]
        self.assertEqual(role_tokens.resolve(self.p.root, None, token), "gm")
        listing = run("list")
        self.assertIn("host\tgm", listing.stdout)
        self.assertIn("enforced", listing.stdout)
        self.assertEqual(run("revoke", "host").returncode, 0)
        self.assertEqual(run("revoke", "host").returncode, 1)


if __name__ == "__main__":
    unittest.main()
