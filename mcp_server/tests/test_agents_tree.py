"""The AGENTS.md tree must match the repository."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class AgentsTreeTests(unittest.TestCase):
    def test_every_indexed_file_exists(self):
        index = (ROOT / "AGENTS.md").read_text()
        paths = re.findall(r"`([^`]+AGENTS\.md)`", index)
        self.assertGreaterEqual(len(paths), 5)
        for p in paths:
            if p == "AGENTS.md":
                continue
            self.assertTrue((ROOT / p).exists(), p)

    def test_every_agents_file_is_indexed(self):
        index = (ROOT / "AGENTS.md").read_text()
        for f in ROOT.rglob("AGENTS.md"):
            rel = f.relative_to(ROOT).as_posix()
            if ".godot" in rel or rel == "AGENTS.md":
                continue
            self.assertIn(f"`{rel}`", index, rel)

    def test_module_table_lists_real_modules(self):
        text = (ROOT / "mcp_server" / "AGENTS.md").read_text()
        for name in re.findall(r"`([a-z_]+\.py)`", text):
            self.assertTrue((ROOT / "mcp_server" / name).exists(), name)

    def test_doc_table_lists_real_docs(self):
        text = (ROOT / "docs" / "AGENTS.md").read_text()
        for name in re.findall(r"`([A-Z_]+\.md)`", text):
            self.assertTrue((ROOT / "docs" / name).exists() or (ROOT / name).exists(), name)

    def test_autoload_list_matches_project(self):
        project = (ROOT / "godot_project" / "project.godot").read_text()
        names = re.findall(r"^(GM[A-Za-z]+)=", project, re.M)
        text = (ROOT / "godot_project" / "AGENTS.md").read_text()
        listed = re.findall(r"`(GM[A-Za-z]+)`", text.split("## Autoloads")[1].split("##")[0])
        self.assertEqual(names, listed)


if __name__ == "__main__":
    unittest.main()
