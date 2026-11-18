import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import casting
import characters as ch

PROJECT = Path(__file__).resolve().parents[2] / "godot_project"


class CastingSheetTests(unittest.TestCase):
    """Every NPC an agent plays has a character sheet."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        for sub in ("roles", "blueprints", "characters", "appearance", "schedules", "rules"):
            shutil.copytree(PROJECT / "content" / sub, self.root / "content" / sub, ignore=shutil.ignore_patterns("npcs", "looks", "inbox"))

    def tearDown(self):
        self.tmp.cleanup()

    def _sent(self, queued):
        return json.loads((self.root / "content" / "agent_bridge" / "outbox" / f"{queued}.json").read_text())["commands"]

    def test_casting_from_a_role_makes_a_character(self):
        out = casting.cast(self.root, "camp_guard", "camp_guard_1")
        self.assertTrue(out["sheet_created"])
        sheet = ch.load_living(self.root, out["agent_id"])
        self.assertEqual((sheet["system_id"], sheet["template_id"]), ("heroic_fantasy", "fantasy_raider"))
        self.assertIn("attempt", out["capabilities"])
        self.assertIn("advance", out["capabilities"])
        sent = self._sent(out["queued"])
        self.assertEqual(sent[0]["kind"], "gm_sheet")  # the avatar already exists: it takes on the character
        self.assertEqual(set(sent[0]["components"]) >= {"sheet", "effects"}, True)
        self.assertEqual(sent[0]["name"], sheet["name"])
        again = casting.cast(self.root, "camp_guard", "camp_guard_1")  # the same agent keeps its character
        self.assertFalse(again["sheet_created"])
        self.assertEqual(ch.load_living(self.root, out["agent_id"])["attributes"], sheet["attributes"])

    def test_a_spawned_avatar_carries_the_sheet_and_the_name(self):
        out = casting.cast(self.root, "camp_guard", "camp_guard_2", name="Orsk", position=[10, 20], spawn=True)
        spawn = self._sent(out["queued"])[0]
        self.assertEqual((spawn["kind"], spawn["name"]), ("gm_spawn", "Orsk"))
        self.assertIn("sheet", spawn["components"])
        self.assertEqual(ch.load_living(self.root, out["agent_id"])["name"], "Orsk")

    def test_a_role_without_a_template_is_refused(self):
        role = json.loads((self.root / "content" / "roles" / "camp_guard.json").read_text())
        role.pop("template_id")
        (self.root / "content" / "roles" / "bare.json").write_text(json.dumps({**role, "role_id": "bare"}))
        with self.assertRaises(casting.CastingError) as refused:
            casting.cast(self.root, "bare", "x1")
        self.assertIn("needs a character sheet", str(refused.exception))
        self.assertFalse((self.root / "content" / "agents" / "assignments").exists() and
                         any((self.root / "content" / "agents" / "assignments").iterdir()))

    def test_a_restyle_in_the_game_reaches_the_living_sheet(self):
        out = casting.cast(self.root, "camp_guard", "camp_guard_4")
        before = ch.brief(ch.load_living(self.root, out["agent_id"]))
        spec = {"parts": {"body": "body_broad"}, "colors": {"primary": "#7f1d1d"}, "morphs": {}}
        ch.write_body(self.root, out["agent_id"], {"appearance": {"spec": spec, "text": "broad build, wears a red coat"}})
        eff = ch.effective(ch.load_living(self.root, out["agent_id"]))
        self.assertEqual((eff["appearance"], eff["appearance_text"]), (spec, "broad build, wears a red coat"))
        after = ch.brief(ch.load_living(self.root, out["agent_id"]))
        self.assertIn("Looks: broad build, wears a red coat", after)
        self.assertNotEqual(before, after)

    def test_casting_uses_the_template_routine(self):
        out = casting.cast(self.root, "camp_guard", "camp_guard_5")
        sent = self._sent(out["queued"])
        self.assertEqual([c for c in sent if c["kind"] == "gm_schedule"][0]["schedule"]["routine"], "raider")
        given = casting.cast(self.root, "camp_guard", "camp_guard_6", schedule={"routine": "guard"})
        self.assertEqual([c for c in self._sent(given["queued"]) if c["kind"] == "gm_schedule"][0]["schedule"]["routine"], "guard")
        t = ch.get_template(self.root, "fantasy_raider")
        self.assertIn("schedule: unknown routine", " ".join(ch.validate_template(self.root, {**t, "schedule": {"routine": "pirate"}})))
        self.assertIn("schedule must be", " ".join(ch.validate_template(self.root, {**t, "schedule": {"routine": "raider", "when": 1}})))

    def test_direct_assignment_needs_a_sheet(self):
        import server
        old_root = server.ROOT
        server.ROOT = self.root
        try:
            with self.assertRaises(ValueError):
                server.agent_assign("nobody", "x1")
            out = casting.cast(self.root, "camp_guard", "camp_guard_3")
            casting.uncast(self.root, "camp_guard_3")
            self.assertEqual(server.agent_assign(out["agent_id"], "camp_guard_3", "autonomous")["assignment"]["entity_id"], "camp_guard_3")
        finally:
            server.ROOT = old_root


if __name__ == "__main__":
    unittest.main()
