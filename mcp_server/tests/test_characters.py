import json
import math
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import agent_framework as af
import agent_runtime as rt
import casting
import characters as ch
import dice
import tuning

PROJECT = Path(__file__).resolve().parents[2] / "godot_project"


class DiceTests(unittest.TestCase):
    def test_expressions(self):
        r = dice.rng_for(7, "t")
        four = dice.roll("4d6dl1", r)
        self.assertEqual(len(four["terms"][0]["dice"]), 4)
        self.assertEqual(sorted(four["terms"][0]["dice"])[1:], sorted(four["terms"][0]["kept"]))
        self.assertTrue(3 <= four["total"] <= 18)
        self.assertEqual(dice.roll("1d20+3", dice.rng_for(1, "a"))["total"], dice.roll("1d20+3", dice.rng_for(1, "a"))["total"])
        self.assertEqual(dice.roll("5", r)["total"], 5)
        self.assertTrue(dice.roll("2d6kh1-1", r)["total"] <= 5)
        for bad in ("d6", "0d6", "1d1", "200d6", "4d6dl4", "1d20+x", ""):
            self.assertTrue(dice.validate_dice(bad), bad)
        boom = [dice.roll("1d2!", dice.rng_for(s, "x")) for s in range(40)]
        self.assertTrue(any(len(b["terms"][0]["dice"]) > 1 for b in boom))
        self.assertTrue(all(len(b["terms"][0]["dice"]) <= 11 for b in boom))

    def test_formulas_are_safe_and_forgiving(self):
        self.assertEqual(dice.evaluate("floor((x-10)/2)", {"x": 15}), 2)
        self.assertEqual(dice.evaluate("max(a, b) + c", {"a": float("nan"), "b": 3}), 3)
        self.assertEqual(dice.evaluate("10 / z", {}), 0)
        self.assertEqual(dice.evaluate("clamp(x, 1, 5)", {"x": 9}), 5)
        for bad in ("__import__('os')", "x.real", "[1][0]", "lambda: 1", "2**99", "open('f')", "a if b else c"):
            with self.assertRaises(dice.DiceError, msg=bad):
                dice.evaluate(bad, {})

    def test_checks(self):
        sheet = {"attributes": {"DEX": 14}, "skills": {"stealth": 2}}
        rule = {"style": "total", "dice": "1d20", "attribute_mod": "floor((x-10)/2)", "skill_mod": "s*2", "critical": {"success_at": 20, "failure_at": 1}}
        results = [dice.check(sheet, rule, {"attribute": "DEX", "skill": "stealth", "dc": 15}, dice.rng_for(s, "c")) for s in range(200)]
        for res in results:
            natural = res["rolls"][0]
            self.assertEqual(res["score"], natural + 2 + 4)
            self.assertEqual(res["success"], natural == 20 or (natural != 1 and res["score"] >= 15))
        pool = {"style": "pool", "sides": 10, "success_at": 6, "double_at": 10}
        res = dice.check({"attributes": {"wits": 3}, "skills": {"awareness": 2}}, pool, {"attribute": "wits", "skill": "awareness", "difficulty": 2}, dice.rng_for(1, "p"))
        self.assertEqual(len(res["rolls"]), 5)
        self.assertEqual(res["score"], sum(2 if d == 10 else 1 for d in res["rolls"] if d >= 6))
        with self.assertRaises(dice.DiceError):
            dice.check(sheet, rule, {"attribute": "LUCK"}, dice.rng_for(1, "x"))
        duel = dice.opposed(sheet, {"attribute": "DEX"}, sheet, {"attribute": "DEX"}, rule, dice.rng_for(3, "o"))
        self.assertEqual(duel["winner"], "a" if duel["a"]["score"] > duel["b"]["score"] else "b")


class GenerationTests(unittest.TestCase):
    ORDER = ["STR", "DEX", "CON"]
    LIMITS = {k: (3, 20) for k in ORDER}

    def test_leftover_pool_goes_to_the_first_unassigned_stat_up_to_the_cap(self):
        vals, log = ch.redistribute({"STR": 16, "DEX": 12, "CON": 10}, self.ORDER, {"pool": 5, "cap": 18}, self.LIMITS)
        self.assertEqual(vals, {"STR": 18, "DEX": 15, "CON": 10})
        self.assertEqual(log["auto"], {"STR": 2, "DEX": 3})
        vals, log = ch.redistribute({"STR": 16, "DEX": 12, "CON": 10}, self.ORDER, {"pool": 5, "cap": 18, "assign": {"STR": 1}}, self.LIMITS)
        self.assertEqual(vals, {"STR": 17, "DEX": 16, "CON": 10})
        vals, log = ch.redistribute({"STR": 18, "DEX": 18, "CON": 18}, self.ORDER, {"pool": 4, "cap": 18}, self.LIMITS)
        self.assertEqual(log["unspent"], 4)

    def test_nan_counts_as_zero_and_transfers_respect_the_floor(self):
        vals, _ = ch.redistribute({"STR": float("nan"), "DEX": None, "CON": "x"}, self.ORDER, {"pool": 2, "cap": 18}, self.LIMITS)
        self.assertEqual(vals, {"STR": 2, "DEX": 0, "CON": 0})
        vals, log = ch.redistribute({"STR": 8, "DEX": 12, "CON": 10}, self.ORDER, {"transfers": [["STR", "DEX", 9]], "floor": 3, "cap": 18}, self.LIMITS)
        self.assertEqual(vals["STR"], 3)
        self.assertEqual(vals["DEX"], 17)
        self.assertEqual(log["transfers"], [["STR", "DEX", 5.0]])

    def test_methods(self):
        system = ch.get_system(PROJECT, "heroic_fantasy")
        attrs, log = ch.generate_attributes(system, {"method": "dice", "dice": "4d6dl1", "pool": 0}, [], dice.rng_for(1, "g"))
        self.assertTrue(all(3 <= v <= 18 for v in attrs.values()))
        self.assertEqual(set(log["rolls"]), set(attrs))
        attrs, _ = ch.generate_attributes(system, {"method": "manual", "attributes": {"STR": 25, "DEX": float("nan")}}, [], dice.rng_for(1, "g"))
        self.assertEqual(attrs["STR"], 20)
        self.assertEqual(attrs["DEX"], 3)
        noct = ch.get_system(PROJECT, "gothic_nocturne")
        attrs, _ = ch.generate_attributes(noct, noct["generation"], ["strength", "stamina"], dice.rng_for(1, "g"))
        self.assertEqual(sorted(attrs.values(), reverse=True), [4, 3, 3, 3, 2, 2, 2, 2, 1])
        self.assertEqual(attrs["strength"], 4)
        street = ch.get_system(PROJECT, "neon_street")
        attrs, _ = ch.generate_attributes(street, street["generation"], ["REF"], dice.rng_for(1, "g"))
        self.assertEqual(sum(attrs.values()), 20 + 42)
        self.assertTrue(all(2 <= v <= 8 for v in attrs.values()))


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        for sub in ("characters", "blueprints", "roles", "lore", "schedules", "rules"):
            shutil.copytree(PROJECT / "content" / sub, self.root / "content" / sub)
        shutil.copytree(PROJECT / "content" / "ui" / "assets", self.root / "content" / "ui" / "assets")  # item art records
        shutil.copytree(PROJECT / "assets" / "ui", self.root / "assets" / "ui")
        shutil.copytree(PROJECT / "component_schemas", self.root / "component_schemas")

    def tearDown(self):
        self.tmp.cleanup()

    def test_bundled_content_is_valid(self):
        for s in ch.list_systems(self.root):
            self.assertEqual(ch.validate_system(self.root, ch.get_system(self.root, s["system_id"])), [], s["system_id"])
        for t in ch.list_templates(self.root):
            self.assertEqual(ch.validate_template(self.root, ch.get_template(self.root, t["template_id"])), [], t["template_id"])
            self.assertEqual(t["status"], "submitted")

    def test_system_validation(self):
        bad = ch.get_system(self.root, "heroic_fantasy")
        bad["derived"]["oops"] = "MANA * 2"
        bad["components"]["movement.wings"] = "1"
        bad["components"]["health.max_health"] = "__import__('os')"
        bad["generation"] = {"method": "dice", "dice": "4d6dl9"}
        text = " ".join(ch.validate_system(self.root, bad))
        for part in ("unknown names ['MANA']", "movement.wings", "may call only", "drops too many"):
            self.assertIn(part, text)
        with self.assertRaises(PermissionError):
            ch.save_system(self.root, ch.get_system(self.root, "heroic_fantasy"), "agent", overwrite=True)

    def test_review_approve_generate_pool(self):
        with self.assertRaises(ch.CharacterError):
            ch.generate(self.root, "fantasy_town_guard", 2, campaign="camp_a", role="director")
        review = ch.review_template(self.root, "fantasy_town_guard", samples=4)
        self.assertEqual(review["problems"], [])
        self.assertEqual(len(review["samples"]), 4)
        self.assertIn("You are", review["samples"][0]["brief"])
        with self.assertRaises(PermissionError):
            ch.decide(self.root, "templates", "fantasy_town_guard", "approve", "director", "camp_a")
        ch.decide(self.root, "templates", "fantasy_town_guard", "approve", "gm", "camp_a")
        made = ch.generate(self.root, "fantasy_town_guard", 3, seed=10, campaign="camp_a", role="director")["characters"]
        self.assertEqual(len(made), 3)
        self.assertEqual(len({m["name"] for m in made}), 3)
        self.assertEqual(ch.pool(self.root, "camp_a"), [])
        self.assertEqual(len(ch.pool(self.root, "camp_a", include_drafts=True)), 3)
        npc_id = made[0]["npc_id"]
        ch.decide(self.root, "npcs", npc_id, "approve", "gm", "camp_a")
        self.assertEqual([n["npc_id"] for n in ch.pool(self.root, "camp_a")], [npc_id])
        self.assertEqual(ch.pool(self.root, "camp_b"), [])
        with self.assertRaises(ch.CharacterError):
            ch.decide(self.root, "npcs", made[1]["npc_id"], "approve", "gm", "camp_b")  # template not approved there
        ch.decide(self.root, "templates", "fantasy_town_guard", "promote", "gm")
        ch.decide(self.root, "npcs", made[1]["npc_id"], "promote", "gm")
        self.assertEqual([n["npc_id"] for n in ch.pool(self.root, "camp_b")], [made[1]["npc_id"]])
        self.assertEqual(len(ch.pool(self.root, "camp_a", faction="town_watch")), 2)
        # Editing a template returns it to draft; its approvals stop counting.
        t = ch.get_template(self.root, "fantasy_town_guard")
        t["level"] = [2, 4]
        ch.save_template(self.root, t, "agent", overwrite=True)
        self.assertFalse(ch.approved_for(ch.get_template(self.root, "fantasy_town_guard"), "camp_a"))
        with self.assertRaises(ch.CharacterError):
            ch.generate(self.root, "fantasy_town_guard", 1, seed=50, campaign="camp_a", role="agent")
        ch.decide(self.root, "npcs", npc_id, "quarantine", "gm")
        self.assertEqual([n["npc_id"] for n in ch.pool(self.root, "camp_a")], [made[1]["npc_id"]])  # the global one stays
        with self.assertRaises(ch.CharacterError):
            ch.submit(self.root, "npcs", npc_id, "agent")

    def test_generation_is_reproducible_and_overridable(self):
        t = ch.get_template(self.root, "street_fixer")
        a, b = ch.generate_npc(self.root, t, 5), ch.generate_npc(self.root, t, 5)
        self.assertEqual(a, b)
        self.assertNotEqual(a, ch.generate_npc(self.root, t, 6))
        heroic = ch.get_template(self.root, "fantasy_town_guard")
        rolled = ch.generate_npc(self.root, heroic, 5, {"method": "dice", "dice": "3d6", "pool": 6, "cap": 18, "assign": {"WIS": 3}})
        self.assertEqual(rolled["generation_log"]["redistribution"]["assigned"]["WIS"] <= 3, True)
        self.assertIn("3d6=", rolled["generation_log"]["rolls"]["STR"])
        self.assertEqual(rolled["components"]["movement"]["speed"], 70 + rolled["attributes"]["DEX"] * 2)
        d = rolled["detail"]
        self.assertEqual(len(d["facets"]), len(ch.tables(self.root)["facets"]))
        self.assertTrue(60 <= d["facets"]["dutifulness"] <= 95)
        self.assertTrue(all(-50 <= v <= 50 for v in d["values"].values()))
        self.assertTrue(rolled["persona"]["personality"])

    def _cast(self):
        ch.decide(self.root, "templates", "fantasy_town_guard", "approve", "gm", "camp_a")
        npc_id = ch.generate(self.root, "fantasy_town_guard", 1, seed=3, campaign="camp_a", role="gm")["characters"][0]["npc_id"]
        with self.assertRaises(casting.CastingError):
            casting.cast_npc(self.root, npc_id, "town_guard_1", "camp_a")
        ch.decide(self.root, "npcs", npc_id, "approve", "gm", "camp_a")
        out = casting.cast_npc(self.root, npc_id, "town_guard_1", "camp_a", position=[100, 200], spawn=True)
        return npc_id, out

    def test_cast_from_pool(self):
        npc_id, out = self._cast()
        self.assertIn("attempt", out["capabilities"])
        self.assertIn("move", out["capabilities"])
        profile = af.get_profile(self.root, npc_id)
        self.assertEqual(profile["npc_id"], npc_id)
        sheet = ch.load_living(self.root, npc_id)
        self.assertEqual(sheet["journal"]["opinion"], {})
        cmds = json.loads(next((rt.bridge(self.root) / "outbox").glob("cmd_*.json")).read_text())["commands"]
        spawn = next(c for c in cmds if c["kind"] == "gm_spawn")
        self.assertEqual(spawn["components"]["sheet"]["attributes"], sheet["attributes"])
        self.assertIn("checks", spawn["components"]["sheet"])
        self.assertEqual(spawn["components"]["health"]["max_health"], sheet["components"]["health"]["max_health"])
        self.assertEqual(spawn["name"], sheet["name"])

    def test_living_sheet_files_and_who_may_write_them(self):
        npc_id, _ = self._cast()
        d = ch.living_dir(self.root, npc_id)
        canon_before = (d / "sheet.json").read_text()
        # The agent side only appends to its journal, within limits.
        ok, why = ch.append_notes(self.root, npc_id, [
            {"kind": "opinion", "about": "the stranger", "text": "Paid me back fairly.", "score_change": 50},
            {"kind": "memory", "text": "Saw the barn burn.", "importance": 9},
            {"kind": "event", "text": "third note this turn"}], turn=1)
        self.assertEqual(len(ok), 2)
        self.assertIn("at most 2", why[0])
        ch.append_notes(self.root, npc_id, [{"kind": "event", "text": "a"}, {"kind": "goal", "text": "b"}], turn=2)
        ch.append_notes(self.root, npc_id, [{"kind": "opinion", "about": "the stranger", "text": "Lied to me.", "score_change": -15},
                                           {"kind": "change_of_heart", "text": "I trust the watch less now."}], turn=3)
        ok, why = ch.append_notes(self.root, npc_id, [{"kind": "event", "text": "d"}], turn=4)
        self.assertEqual(ok, [])
        self.assertIn("per 20 turns", why[0])
        self.assertEqual(len(ch.append_notes(self.root, npc_id, [{"kind": "event", "text": "later"}], turn=30)[0]), 1)
        ok, why = ch.append_notes(self.root, npc_id, [{"kind": "attributes", "text": "STR 20"}, {"kind": "opinion", "text": "no subject"}], turn=31)
        self.assertEqual((ok, len(why)), ([], 2))
        self.assertEqual((d / "sheet.json").read_text(), canon_before)  # notes never touch canon
        journal = ch.read_log(self.root, npc_id, "journal")
        self.assertEqual([e["seq"] for e in journal], list(range(1, 8)))
        self.assertTrue(all(e["by"] == "agent" for e in journal))
        sheet = ch.load_living(self.root, npc_id)
        self.assertEqual(sheet["journal"]["opinion"]["the stranger"], {"score": 5, "note": "Lied to me.", "turn": 3})
        self.assertEqual(sheet["journal"]["memory"][0]["importance"], 5)
        # Appending never rewrites earlier lines.
        first_entries = json.loads((d / "journal.json").read_text())["entries"][:3]
        ch.append_log(self.root, npc_id, "monologue", {"text": "Something is off tonight.", "turn": 31})
        ch.append_log(self.root, npc_id, "activity", {"kind": "action", "text": "move to the gate (accepted)", "turn": 31})
        self.assertEqual(json.loads((d / "journal.json").read_text())["entries"][:3], first_entries)
        with self.assertRaises(ch.CharacterError):
            ch.append_log(self.root, npc_id, "sheet", {"text": "x"})
        # The GM and the Director curate; agents and other roles cannot.
        for role in ("agent", "art", "coding"):
            with self.assertRaises(PermissionError):
                ch.override(self.root, npc_id, "attributes.STR", 3, "curse", role)
            with self.assertRaises(PermissionError):
                ch.edit_log(self.root, npc_id, "journal", 1, role)
            with self.assertRaises(PermissionError):
                ch.significant_memory(self.root, npc_id, role, "I am secretly the king.")
        ch.override(self.root, npc_id, "attributes.STR", 6, "withering curse", "gm")
        ch.override(self.root, npc_id, "facts", "Cannot cross running water.", "lore", "director")
        with self.assertRaises(ch.CharacterError):
            ch.override(self.root, npc_id, "journal.memory", "x", "", "gm")
        ch.significant_memory(self.root, npc_id, "director", "Swore an oath to the old captain.", 5)
        ch.significant_memory(self.root, npc_id, "gm", promote_seq=2)
        self.assertEqual([m["text"] for m in ch.load_canon(self.root, npc_id)["memories"]], ["Swore an oath to the old captain.", "Saw the barn burn."])
        edited = ch.edit_log(self.root, npc_id, "journal", 3, "gm", reason="never happened")
        self.assertEqual(edited["action"], "removed")
        ch.edit_log(self.root, npc_id, "journal", 4, "director", text="Wants to see the far coast.")
        journal = ch.read_log(self.root, npc_id, "journal")
        self.assertNotIn(3, [e["seq"] for e in journal])
        self.assertEqual(next(e for e in journal if e["seq"] == 4)["text"], "Wants to see the far coast.")
        self.assertEqual([(e["by"], e["action"], e["target"]) for e in journal if e.get("kind") == "edit"], [("gm", "removed", 3), ("director", "amended", 4)])
        # body.json mirrors the game; the brief shows every layer.
        base = ch.load_canon(self.root, npc_id)["attributes"]
        ch.write_body(self.root, npc_id, {"health": 20, "max_health": 65, "effects": [{"id": "bleed", "name": "Bleeding", "kind": "debuff", "remaining": 8}],
                                         "sheet": {"attributes": {**base, "DEX": base["DEX"] - 2}, "trackers": {"luck": 0}}})
        self.assertEqual((d / "sheet.json").read_text().count('"luck"'), canon_before.count('"luck"'))
        sheet = ch.load_living(self.root, npc_id)
        eff = ch.effective(sheet)
        self.assertEqual((eff["attributes"]["STR"], eff["attributes"]["DEX"], eff["trackers"]["luck"]["value"]), (6, base["DEX"] - 2, 0))
        text = ch.brief(sheet)
        for part in ("health 20/65", "Bleeding (debuff, 8s left)", "Cannot cross running water", "attributes.STR = 6", "luck 0",
                     "the stranger +5", "I trust the watch less now", "Significant memories (these happened): Swore an oath",
                     "Wants to see the far coast", "Something is off tonight", "move to the gate", f"(normally {base['DEX']})"):
            self.assertIn(part, text)
        self.assertNotIn("third note", text)
        self.assertLessEqual(len(text), 4200)
        res = ch.check(self.root, sheet, {"attribute": "STR", "skill": "athletics", "dc": 10}, 1, "lift")
        self.assertIn("STR+athletics", res["text"])
        self.assertEqual(sorted(p.name for p in d.iterdir()), ["activity.json", "body.json", "journal.json", "monologue.json", "sheet.json"])

    def test_logs_rotate_without_losing_history(self):
        npc_id, _ = self._cast()
        real = tuning.current
        tuning.current = lambda key: 10 if key == "characters.log_rotate_lines" else real(key)  # a short log, for the test
        try:
            for i in range(25):
                ch.append_log(self.root, npc_id, "activity", {"text": f"step {i}", "turn": i})
        finally:
            tuning.current = real
        d = ch.living_dir(self.root, npc_id)
        live = json.loads((d / "activity.json").read_text())["entries"]
        archived = json.loads((d / "activity.archive.json").read_text())["entries"]
        self.assertEqual([e["seq"] for e in archived + live], list(range(1, 26)))
        self.assertLessEqual(len(live), 11)

    def test_agent_plays_from_the_sheet_and_writes_to_it(self):
        npc_id, _ = self._cast()
        seen = {}

        def chat(messages):
            seen["system"] = messages[0]["content"]
            seen["user"] = json.loads(messages[1]["content"])
            return json.dumps({"inner": {"mood": "curt", "thought": "He does not look like trouble."}, "say": "", "vocalize": "grunt", "actions": [{"action": "attempt", "args": {"attribute": "WIS", "skill": "perception", "dc": 12}}],
                               "sheet": [{"kind": "opinion", "about": "the player", "text": "Rude, but honest.", "score_change": -5}]})
        p = rt.bridge(self.root) / "inbox" / "batch_1.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"format": 1, "entities": {"town_guard_1": {"observations": [{"event": "player.addressed", "payload": {"text": "Hey you."}, "tick": 1}],
            "state": {"health": 40, "max_health": 65, "gm_control": False, "effects": [{"id": "drunk", "name": "Drunk", "kind": "debuff", "remaining": 30}],
                      "sheet": {"attributes": ch.load_living(self.root, npc_id)["attributes"], "trackers": {}}}}}}))
        out = rt.think(self.root, lambda profile: (chat, "fake"))["entities"]["town_guard_1"]
        self.assertTrue(out["reasoned"])
        self.assertIn("Your character, in full", seen["system"])
        self.assertIn("Drunk (debuff, 30s left)", seen["system"])
        self.assertIn("attempt", seen["system"])
        self.assertIn('"sheet"', seen["system"])
        self.assertNotIn("sheet", seen["user"]["your_state"])
        self.assertEqual(out["sheet_notes"][0]["about"], "the player")
        self.assertEqual(out["results"][0]["status"], "accepted")
        self.assertEqual(ch.load_living(self.root, npc_id)["journal"]["opinion"]["the player"]["score"], -5)
        d = ch.living_dir(self.root, npc_id)
        self.assertEqual(json.loads((d / "body.json").read_text())["effects"][0]["name"], "Drunk")
        self.assertEqual(ch.read_log(self.root, npc_id, "monologue")[0]["text"], "He does not look like trouble.")
        activity = [e["text"] for e in ch.read_log(self.root, npc_id, "activity")]
        self.assertTrue(any(t.startswith("attempt ") and t.endswith("(accepted)") for t in activity))
        self.assertIn("grunt", activity[0])
        self.assertEqual(ch.load_canon(self.root, npc_id)["memories"], [])


if __name__ == "__main__":
    unittest.main()
