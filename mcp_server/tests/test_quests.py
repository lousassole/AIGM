import copy
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import agent_framework as af
import quests

PROJECT = Path(__file__).resolve().parents[2] / "godot_project"


class QuestToolTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        for sub in ("quests", "schedules"):
            shutil.copytree(PROJECT / "content" / sub, self.root / "content" / sub)
        self.templates = quests.get_templates(self.root)
        self.routines = quests.get_routines(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_bundled_content_is_valid(self):
        self.assertEqual(quests.validate_templates(quests.get_templates(PROJECT)), [])
        self.assertEqual(quests.validate_routines(quests.get_routines(PROJECT)), [])

    def test_template_problems(self):
        def broken(change):
            t = copy.deepcopy(self.templates)
            change(t)
            return " ".join(quests.validate_templates(t))
        self.assertIn("target must be", broken(lambda t: t["kinds"]["delve"].update(target="moon")))
        self.assertIn("unknown placeholder $hero", broken(lambda t: t["kinds"]["delve"].update(title="Help $hero")))
        self.assertIn("talk needs the settlement", broken(lambda t: t["kinds"]["clear_camp"]["objectives"].append({"type": "talk", "text": "Chat"})))
        self.assertIn("reach_bottom needs", broken(lambda t: t["kinds"]["deliver"]["objectives"].__setitem__(0, {"type": "reach_bottom", "text": "Go"})))
        self.assertIn("type must be", broken(lambda t: t["kinds"]["delve"]["objectives"].__setitem__(0, {"type": "dance", "text": "Go"})))
        self.assertIn("take must name", broken(lambda t: t["kinds"]["deliver"].update(take="parcel")))
        self.assertIn("reward.items", broken(lambda t: t["kinds"]["delve"]["reward"]["items"].append({"id": "Bad Id"})))
        self.assertIn("hours", broken(lambda t: t["kinds"]["delve"].update(hours=-1)))
        self.assertIn("search_radius", broken(lambda t: t.update(search_radius=20)))
        self.assertEqual(quests.validate_templates({"kinds": {}}), ["templates need a non-empty kinds object"])

    def test_routine_problems(self):
        def broken(change):
            r = copy.deepcopy(self.routines)
            change(r)
            return " ".join(quests.validate_routines(r))
        self.assertIn("480 minutes of the day have no block", broken(lambda r: r["routines"]["resident"].pop(0)))  # a hole at night
        self.assertIn("time like 06:30", broken(lambda r: r["routines"]["guard"][0].update(to="6am")))
        self.assertIn("at must be", broken(lambda r: r["routines"]["guard"][0].update(at="moon")))
        self.assertIn("duplicate id", broken(lambda r: r["events"].append(dict(r["events"][0]))))
        self.assertIn("every_days", broken(lambda r: r["events"][0].update(every_days=0)))
        self.assertIn("mandatory", broken(lambda r: r["events"][0].update(mandatory="yes")))
        whole_day = {"routines": {"hermit": [{"from": "00:00", "to": "00:00", "at": "home", "doing": "keeping to himself"}]}}
        self.assertEqual(quests.validate_routines(whole_day), [])  # one block can cover the whole day

    def test_saving_is_gated_and_validated(self):
        with self.assertRaises(PermissionError):
            quests.save_templates(self.root, self.templates, "agent")
        with self.assertRaises(quests.QuestError):
            quests.save_routines(self.root, {"routines": {}, "events": "x"}, "gm")
        self.templates["kinds"]["delve"]["title"] = "Into $target"
        self.assertTrue(quests.save_templates(self.root, self.templates, "coding")["saved"])
        self.assertEqual(quests.get_templates(self.root)["kinds"]["delve"]["title"], "Into $target")
        self.assertTrue(quests.save_routines(self.root, self.routines, "gm")["saved"])

    def test_commands_reach_the_bridge(self):
        with self.assertRaises(PermissionError):
            quests.offer(self.root, "res_0_0_1", "", "agent")
        with self.assertRaises(quests.QuestError):
            quests.offer(self.root, "res_0_0_1", "conquer", "gm")
        with self.assertRaises(quests.QuestError):
            quests.offer(self.root, "../x", "", "gm")
        out = quests.offer(self.root, "res_0_0_1", "deliver", "director")
        sent = json.loads((self.root / "content" / "agent_bridge" / "outbox" / f"{out['queued']}.json").read_text())
        self.assertEqual(sent["commands"], [{"kind": "gm_quest", "entity_id": "res_0_0_1", "quest_kind": "deliver"}])
        with self.assertRaises(PermissionError):
            quests.clock(self.root, "director", "pause")
        with self.assertRaises(quests.QuestError):
            quests.clock(self.root, "gm", "set", day=1, hour=25)
        with self.assertRaises(quests.QuestError):
            quests.clock(self.root, "gm", "rewind")
        self.assertEqual(quests.clock(self.root, "gm", "set", day=3, hour=6, minute=15)["command"],
                         {"kind": "gm_clock", "entity_id": "world", "op": "set", "day": 3, "hour": 6, "minute": 15})
        self.assertEqual(quests.clock(self.root, "gm", "rate", minutes_per_second=10)["command"]["minutes_per_second"], 10)

    def test_live_quests(self):
        self.assertFalse(quests.live_quests(self.root)["reported"])
        bridge = self.root / "content" / "agent_bridge"
        bridge.mkdir(parents=True)
        (bridge / "quests.json").write_text(json.dumps({"format": 1, "quests": [{"id": "q_1", "state": "active"}, {"id": "q_2", "state": "done"}]}))
        self.assertEqual([q["id"] for q in quests.live_quests(self.root, "active")["quests"]], ["q_1"])

    def test_any_entity_can_get_a_schedule(self):
        own = [{"from": "00:00", "to": "12:00", "at": "post", "doing": "keeping watch"},
               {"from": "12:00", "to": "00:00", "at": "home", "doing": "resting"}]
        self.assertEqual(quests.validate_schedule(self.root, "guard", {"post": [100, 200]}, None), [])
        self.assertEqual(quests.validate_schedule(self.root, "", {"post": [[0, 0], [64, 0]], "home": [0, 0, 64, 64]}, own), [])
        self.assertEqual(quests.validate_schedule(self.root, "", {"inn": "bld_0_0_3"}, None)[0][:15], "unknown routine")
        self.assertIn("no block", " ".join(quests.validate_schedule(self.root, "", {"post": [0, 0]}, own[:1])))
        self.assertIn("neither a known place", " ".join(quests.validate_schedule(self.root, "", None, own)))
        self.assertIn("place 'post'", " ".join(quests.validate_schedule(self.root, "guard", {"post": "the old tree"}, None)))
        self.assertIn("place 'post'", " ".join(quests.validate_schedule(self.root, "guard", {"post": [1, 2, 3]}, None)))
        with self.assertRaises(PermissionError):
            quests.assign_schedule(self.root, "agent", "raider_7", "guard")
        with self.assertRaises(quests.QuestError):
            quests.assign_schedule(self.root, "gm", "../x", "guard")
        out = quests.assign_schedule(self.root, "director", "raider_7", "", {"post": [100, 200]}, own)
        self.assertEqual(out["command"]["schedule"], {"routine": "own", "places": {"post": [100, 200]}, "blocks": own})
        self.assertEqual(quests.assign_schedule(self.root, "gm", "raider_7", clear=True)["command"],
                         {"kind": "gm_schedule", "entity_id": "raider_7", "op": "clear"})

    def test_casting_carries_a_schedule(self):
        import casting
        for sub in ("roles", "blueprints", "characters", "appearance"):
            shutil.copytree(PROJECT / "content" / sub, self.root / "content" / sub)
        with self.assertRaises(casting.CastingError):  # checked before anything is written
            casting.cast(self.root, "camp_guard", "gate_guard_9", schedule={"routine": "astronaut"})
        self.assertFalse(af._profile_path(self.root, "camp_guard_gate_guard_9").exists())
        out = casting.cast(self.root, "camp_guard", "gate_guard_9", position=[300, 200], spawn=True,
                           schedule={"routine": "guard", "places": {"home": [300, 200]}})
        sent = json.loads((self.root / "content" / "agent_bridge" / "outbox" / f"{out['queued']}.json").read_text())["commands"]
        self.assertEqual([c["kind"] for c in sent], ["gm_spawn", "refresh_assignments", "gm_schedule"])
        self.assertEqual(sent[-1]["schedule"]["places"], {"home": [300, 200]})

    def test_agents_can_schedule_and_offer(self):
        self.assertIn("schedule", af.COMPONENT_CAPABILITIES["movement"])
        self.assertIn("offer_quest", af.COMPONENT_CAPABILITIES["dialogue"])


if __name__ == "__main__":
    unittest.main()
