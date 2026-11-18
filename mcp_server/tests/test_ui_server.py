"""Server wiring against the real MCP SDK. Runs in a subprocess because other tests stub `mcp`."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parents[1]

SCRIPT = r'''
import asyncio, json, sys
sys.path.insert(0, sys.argv[1])
import server
tools = {t.name: t for t in asyncio.run(server.mcp.list_tools())}
out = {"names": sorted(tools), "review": tools["ui_asset_review"].description, "revoke": tools["ui_asset_revoke"].description}
asyncio.run(server.mcp.call_tool("ui_compile_all", {}))
try:
    asyncio.run(server.mcp.call_tool("ui_update", {"kind": "theme", "doc_id": "default", "patch": {"media_policy": None}, "role": "art"}))
    out["art_denied"] = False
except Exception:
    out["art_denied"] = True
print("RESULT" + json.dumps(out))
'''

EXPECTED = {"ui_catalog", "ui_list", "ui_get", "ui_create", "ui_update", "ui_validate", "ui_compile",
            "ui_compile_all", "ui_asset_register", "ui_asset_get", "ui_asset_list", "ui_asset_review",
            "ui_asset_revoke", "ui_asset_verify",
            "input_get_actions", "input_validate_actions", "input_update_actions", "input_generate_steam_manifest"}


class ServerWiringTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        proj = cls.tmp / "godot_project"
        shutil.copytree(SERVER_DIR.parent / "godot_project", proj, ignore=shutil.ignore_patterns(".godot"))
        env = {**os.environ, "GODOT_GAME_MASTER_PROJECT": str(proj)}
        run = subprocess.run([sys.executable, "-I", "-c", SCRIPT, str(SERVER_DIR)], env=env, capture_output=True, text=True, timeout=60)
        if run.returncode:
            raise AssertionError(run.stderr[-2000:])
        cls.out = json.loads(run.stdout.rsplit("RESULT", 1)[1])

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_all_ui_tools_register(self):
        self.assertTrue(EXPECTED <= set(self.out["names"]), EXPECTED - set(self.out["names"]))

    def test_review_tools_warn_about_gm_and_confirmation(self):
        for key in ("review", "revoke"):
            self.assertIn("GM ONLY", self.out[key])
            self.assertIn("human", self.out[key])

    def test_role_scoping_holds_through_the_sdk(self):
        self.assertTrue(self.out["art_denied"])


if __name__ == "__main__":
    unittest.main()
