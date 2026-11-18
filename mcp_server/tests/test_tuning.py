import json
import re
import shutil
import sys
import tempfile
import tokenize
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import tuning

REPO = Path(__file__).resolve().parents[2]
PROJECT = REPO / "godot_project"
RUNTIME = PROJECT / "addons" / "game_master" / "runtime"
BASELINE = PROJECT / "tests" / "fixtures" / "literal_baseline.json"
_ACCESS = re.compile(r'GMTuning\.(?:number|integer|flag|text|color|pair|ints|strings|value|definition)\("([a-z0-9_.]+)"\)')
_PY = re.compile(r'(?:tuning\.current\(|\bt_?\[|tune\(\)\[)["\']([a-z0-9_]+\.[a-z0-9_.]+)["\']')
_SELF = re.compile(r'(?<![\w.])(?:number|integer|flag|text|color|pair|ints|strings)\("([a-z0-9_.]+)"\)')  # inside GMTuning
_LAYOUT = re.compile(r'\bLi?\("([a-z0-9_]+)"\)')
# Keys read through a pattern: agents.hearing_<volume>, clock.<phase>_hour.
_FAMILIES = ("agents.hearing_", "clock.morning_hour", "clock.afternoon_hour", "clock.evening_hour", "clock.night_hour")


def literal_counts() -> dict:
    """Numeric literals per Godot runtime script and per MCP server module, outside comments and strings,
    leaving out 0, 1, 2, and 0.5. Server modules are keyed "mcp_server/<module>.py"."""
    out = {}
    for f in sorted((REPO / "mcp_server").glob("*.py")):
        with f.open("rb") as src:
            out[f"mcp_server/{f.name}"] = sum(1 for tok in tokenize.tokenize(src.readline) if tok.type == tokenize.NUMBER
                                              and tok.string not in ("0", "1", "2", "0.0", "1.0", "2.0", "0.5"))
    for f in sorted(RUNTIME.glob("*.gd")):
        n = 0
        for line in f.read_text().splitlines():
            code = re.sub(r'"(?:[^"\\]|\\.)*"', '""', line.split("#")[0] if not line.strip().startswith("##") else "")
            for m in re.finditer(r'(?<![\w.])-?\d+(?:\.\d+)?(?:e\d+)?(?![\w.])', code):
                if m.group(0).lstrip("-") not in ("0", "1", "2", "0.0", "1.0", "2.0", "0.5"):
                    n += 1
        out[f.name] = n
    return out


class TuningTests(unittest.TestCase):
    def test_the_registry_is_valid(self):
        self.assertEqual(tuning.validate_defaults(PROJECT), [])
        reg = tuning.registry(PROJECT)
        self.assertEqual(reg["components.movement.speed"]["value"], 5.0)  # component defaults come from schemas
        self.assertEqual(reg["components.perception.detection_range"]["min"], 0)  # both schema styles

    def test_code_and_registry_agree(self):
        reg = tuning.registry(PROJECT)
        used = set()
        for f in list(PROJECT.rglob("*.gd")):
            text = f.read_text()
            used |= set(_ACCESS.findall(text))
            if f.name == "gm_tuning.gd":
                used |= set(_SELF.findall(text))
            if f.name == "gm_region_generator.gd":
                used |= {f"worldgen.{k}" for k in _LAYOUT.findall(text)}
        for f in (REPO / "mcp_server").glob("*.py"):
            used |= set(_PY.findall(f.read_text()))
        unknown = sorted(k for k in used if k not in reg)
        self.assertEqual(unknown, [], "keys the code reads but the registry lacks")
        defaults = json.loads(tuning.defaults_path(PROJECT).read_text())["values"]
        unused = sorted(k for k in defaults if k not in used and not k.startswith(_FAMILIES))
        self.assertEqual(unused, [], "registry keys no code reads")

    def test_no_new_magic_numbers(self):
        # Gameplay values belong in the registry (docs/TUNING.md). After moving one out, lower the baseline
        # with: python -c "import tests.test_tuning as t, json; ..." (see docs/TUNING.md, Adding a value).
        baseline = json.loads(BASELINE.read_text())
        grown = {f: (n, baseline.get(f, 0)) for f, n in literal_counts().items() if n > baseline.get(f, 0)}
        self.assertEqual(grown, {}, "numeric literals added to runtime scripts or server modules: move them into content/tuning/defaults.json")

    def test_campaign_overrides(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        shutil.copytree(PROJECT / "content" / "tuning", root / "content" / "tuning")
        shutil.copytree(PROJECT / "component_schemas", root / "component_schemas")
        with self.assertRaises(PermissionError):
            tuning.set_value(root, "agents.sight_range", 300.0, "agent")
        with self.assertRaises(tuning.TuningError):
            tuning.set_value(root, "agents.sight_range", "far", "gm")
        with self.assertRaises(tuning.TuningError):
            tuning.set_value(root, "agents.sight_range", 1e9, "gm")  # past its limit
        with self.assertRaises(tuning.TuningError):
            tuning.set_value(root, "agents.no_such_thing", 1, "gm")
        out = tuning.set_value(root, "agents.sight_range", 400.0, "gm")
        self.assertEqual((out["campaign"], tuning.value(root, "agents.sight_range")), ("default", 400.0))
        tuning.set_value(root, "components.movement.speed", 9.0, "gm")
        tuning.set_value(root, "inventory.auto_angles", [0, 45], "gm")
        listed = {e["key"]: e for e in tuning.list_values(root, "agents.sight")}
        self.assertTrue(listed["agents.sight_range"]["overridden"] and listed["agents.sight_range"]["default"] == 260.0)
        tuning.set_value(root, "agents.sight_range", 500.0, "gm", campaign="ashfall")
        self.assertEqual(tuning.value(root, "agents.sight_range", "ashfall"), 500.0)
        self.assertEqual(tuning.value(root, "agents.sight_range"), 400.0)  # campaigns keep their own values
        tuning.reset(root, "agents.sight_range", "gm")
        self.assertEqual(tuning.value(root, "agents.sight_range"), 260.0)
        self.assertEqual(tuning.value(root, "components.movement.speed"), 9.0)

    def test_server_values_follow_the_project(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        shutil.copytree(PROJECT / "content" / "tuning", root / "content" / "tuning")
        tuning.set_value(root, "agents.max_say", 99, "gm")
        tuning.set_root(root)
        try:
            self.assertEqual(tuning.current("agents.max_say"), 99)
        finally:
            tuning.set_root(PROJECT)
        self.assertEqual(tuning.current("agents.max_say"), 280)


if __name__ == "__main__":
    unittest.main()
