"""Runs the standalone component schema script, which reads sys.argv and cannot be collected by pytest directly."""
import subprocess
import sys
import unittest
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parents[1]


class ComponentSchemaScriptTest(unittest.TestCase):
    def test_script_passes(self):
        result = subprocess.run([sys.executable, "test_component_schemas.py", "server.py"],
                                cwd=SERVER_DIR, capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("component schema tests passed", result.stdout)
