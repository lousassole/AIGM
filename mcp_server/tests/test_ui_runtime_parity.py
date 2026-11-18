"""Every primitive in primitives.json needs a Godot builder, and the reverse."""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "godot_project"


def _registrars() -> str:
    """Runtime files allowed to register UI actions and providers."""
    names = ("gm_ui_manager.gd", "gm_lore_manager.gd", "gm_canon_manager.gd", "gm_agent_link.gd", "gm_appearance.gd", "gm_region_manager.gd", "gm_quests.gd", "gm_clock.gd", "gm_gear.gd", "gm_spellbook.gd", "gm_rest_ui.gd", "gm_crafting_ui.gd", "gm_work.gd", "gm_needs.gd", "gm_build.gd", "gm_menu.gd", "gm_tuning_service.gd")
    return "\n".join((ROOT / "addons/game_master/runtime" / n).read_text() for n in names)


class RuntimeParityTests(unittest.TestCase):
    def test_builders_match_primitives(self):
        primitives = set(json.loads((ROOT / "content/ui/primitives.json").read_text())["primitives"])
        source = (ROOT / "addons/game_master/runtime/gm_ui_manager.gd").read_text()
        builders = set(re.findall(r"^func _build_([a-z_]+)\(", source, re.M)) - {"node"}
        self.assertEqual(primitives, builders)

    def test_catalog_actions_have_runtime_handlers(self):
        catalog = json.loads((ROOT / "content/ui/catalog.json").read_text())
        source = _registrars()
        handlers = set(re.findall(r'register_action\("([a-z_]+)"', source))
        self.assertEqual(set(catalog["actions"]), handlers)

    def test_every_provider_has_a_source(self):
        catalog = json.loads((ROOT / "content/ui/catalog.json").read_text())
        source = _registrars()
        for path, info in catalog["providers"].items():
            if info["source"] == "builtin":
                self.assertIn(f'register_getter("{path}"', source, path)

    def test_autoload_registered(self):
        self.assertIn('GMUI="*res://addons/game_master/runtime/gm_ui_manager.gd"', (ROOT / "project.godot").read_text())

    def test_lore_autoload_registered(self):
        self.assertIn('GMLore="*res://addons/game_master/runtime/gm_lore_manager.gd"', (ROOT / "project.godot").read_text())
