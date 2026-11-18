import json
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import agent_framework as af
import lore_api as api
import lore_sim as sim
import lore_text as txt

TABLES_SRC = Path(__file__).resolve().parents[2] / "godot_project" / "content" / "lore"
TABLES = json.loads((TABLES_SRC / "tables.json").read_text())


class SimTests(unittest.TestCase):
    def test_invariants_hold_across_seeds(self):
        for seed in range(60):
            h = sim.new_world(seed, {"years": 200}, TABLES)
            self.assertEqual(sim.validate_history(h), [], f"seed {seed}")

    def test_extreme_parameters_stay_coherent(self):
        for params in ({"violence": 3.0, "hardship": 3.0, "mythic": 1.0, "civ_count": 12},
                       {"violence": 0.0, "hardship": 0.0, "mythic": 0.0, "civ_count": 2},
                       {"years": 0}, {"years": 600, "civ_count": 8}):
            for seed in (1, 2, 3):
                h = sim.new_world(seed, params, TABLES)
                self.assertEqual(sim.validate_history(h), [], f"{params} seed {seed}")

    def test_same_seed_gives_same_world(self):
        a = sim.new_world(11, {"years": 150}, TABLES)
        b = sim.new_world(11, {"years": 150}, TABLES)
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))
        self.assertNotEqual(json.dumps(a, sort_keys=True), json.dumps(sim.new_world(12, {"years": 150}, TABLES), sort_keys=True))

    def test_advance_equals_one_long_run(self):
        a = sim.new_world(5, {"years": 100}, TABLES)
        sim.advance(a, 60, TABLES)
        b = sim.new_world(5, {"years": 160}, TABLES)
        a["params"]["years"] = b["params"]["years"]
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))

    def test_state_survives_json_round_trip(self):
        a = sim.new_world(9, {"years": 100}, TABLES)
        b = json.loads(json.dumps(a))
        sim.advance(a, 40, TABLES)
        sim.advance(b, 40, TABLES)
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))

    def test_worlds_have_history(self):
        events, wars, survivors = [], [], []
        for seed in range(30):
            h = sim.new_world(seed, {"years": 200}, TABLES)
            events.append(len(h["events"]))
            wars.append(len(h["wars"]))
            survivors.append(len(sim.active_civs(h)))
        self.assertGreater(min(events), 100)
        self.assertGreater(sum(wars), 30)
        self.assertGreaterEqual(sorted(survivors)[len(survivors) // 2], 2)
        self.assertGreater(max(survivors), 3)

    def test_names_are_unique(self):
        h = sim.new_world(4, {"years": 200}, TABLES)
        names = [f["name"] for f in h["figures"].values()] + [s["name"] for s in h["sites"].values()] + [c["name"] for c in h["civs"].values()]
        self.assertEqual(len(names), len(set(n.lower() for n in names)))

    def test_race_restriction(self):
        h = sim.new_world(3, {"years": 50, "races": ["dwarf"], "civ_count": 3}, TABLES)
        self.assertEqual({c["race"] for c in h["civs"].values()}, {"dwarf"})


class TextTests(unittest.TestCase):
    def setUp(self):
        self.h = sim.new_world(7, {"years": 200}, TABLES)

    def test_every_event_is_grounded(self):
        for seed in range(15):
            h = sim.new_world(seed, {"years": 200}, TABLES)
            for e in h["events"]:
                line = txt.describe(h, e)
                self.assertEqual(txt.check_narration(h, TABLES, line), [], line)
                self.assertNotIn("unknown", line)

    def test_check_rejects_invented_names_and_future_years(self):
        self.assertTrue(txt.check_narration(self.h, TABLES, "The hero Zxqwv rode out."))
        self.assertTrue(txt.check_narration(self.h, TABLES, f"In year {self.h['year'] + 5} all was lost."))
        self.assertEqual(txt.check_narration(self.h, TABLES, "A cold wind blew over the hills."), [])

    def test_narration_set_accepts_good_and_rejects_bad(self):
        e = next(x for x in self.h["events"] if x["type"] == "war_declared")
        good = f"{txt.civ_ref(self.h, e['civs'][0])} marched against its neighbor."
        out = txt.narration_set(self.h, TABLES, {e["id"]: good, "ev_99999": "x", self.h["events"][0]["id"]: "Gorbulax burned it."})
        self.assertEqual(out["accepted"], [e["id"]])
        self.assertIn("ev_99999", out["rejected"])
        self.assertIn(good, txt.line(self.h, e))
        self.assertEqual(sim.validate_history(self.h), [])

    def test_rewrite_may_not_name_entities_outside_the_event(self):
        e = next(x for x in self.h["events"] if x["type"] == "war_declared")
        own = txt.civ_ref(self.h, e["civs"][0])
        stranger = next(f for f in self.h["figures"].values() if f["id"] not in e["figures"])
        self.assertEqual(txt.check_event_narration(self.h, TABLES, e, f"{own} sharpened its spears."), [])
        bad = txt.check_event_narration(self.h, TABLES, e, f"{own} marched, and {stranger['name']} led the charge.")
        self.assertTrue(any("outside this event" in p for p in bad), bad)

    def test_rewrite_may_not_invent_numbers_or_years(self):
        e = next(x for x in self.h["events"] if x["type"] == "plague")
        deaths = str(e["data"]["deaths"])
        own = txt.civ_ref(self.h, e["civs"][0])
        self.assertEqual(txt.check_event_narration(self.h, TABLES, e, f"Plague took {deaths} souls in {own}."), [])
        self.assertTrue(txt.check_event_narration(self.h, TABLES, e, f"Plague took 99999 souls in {own}."))
        other_year = e["year"] - 1 if e["year"] > 1 else e["year"] + 1
        if other_year <= self.h["year"]:
            self.assertTrue(txt.check_event_narration(self.h, TABLES, e, f"In year {other_year} plague came to {own}."))

    def _event(self, etype):
        for seed in range(30):
            h = sim.new_world(seed, {"years": 200, "mythic": 1.0, "violence": 2.0}, TABLES)
            for e in h["events"]:
                if e["type"] == etype and txt.outcome_sides(h, e):
                    return h, e
        self.skipTest(f"no {etype}")

    def test_outcome_flip_is_rejected_for_battles(self):
        h, e = self._event("battle")
        win, lose = (n[0] for n in txt.outcome_sides(h, e))
        ok = [f"{win} won the day.", f"{lose} was routed by {win}.", f"{lose} fled before {win}.", f"{win} routed {lose}."]
        bad = [f"{lose} won the day.", f"{win} fled the field.", f"{lose} routed {win}.", f"{win} was crushed by {lose}."]
        for text in ok:
            self.assertEqual(txt.check_outcome(h, e, text), [], text)
        for text in bad:
            self.assertTrue(txt.check_outcome(h, e, text), text)

    def test_outcome_check_covers_conquest_beasts_and_murder(self):
        for etype in ("site_conquered", "beast_slain", "assassination"):
            h, e = self._event(etype)
            win, lose = (n[0] for n in txt.outcome_sides(h, e))
            self.assertEqual(txt.check_outcome(h, e, f"{win} triumphed over {lose}."), [], etype)
            self.assertTrue(txt.check_outcome(h, e, f"{lose} triumphed over {win}."), etype)

    def test_events_without_a_result_skip_the_outcome_check(self):
        e = next(x for x in self.h["events"] if x["type"] == "famine")
        self.assertIsNone(txt.outcome_sides(self.h, e))

    def test_titles_are_not_entities(self):
        e = next(x for x in self.h["events"] if x["type"] == "battle")
        own = txt.civ_ref(self.h, e["civs"][0])
        self.assertEqual(txt.check_event_narration(self.h, TABLES, e, f"The King of {own} watched the field burn."), [])

    def test_every_template_passes_its_own_event_check(self):
        for seed in range(10):
            h = sim.new_world(seed, {"years": 200, "mythic": 1.0}, TABLES)
            for e in h["events"]:
                self.assertEqual(txt.check_event_narration(h, TABLES, e, txt.describe(h, e)), [], txt.describe(h, e))

    def test_narration_request_skips_done_events(self):
        first = txt.narration_request(self.h, 3, 5)
        txt.narration_set(self.h, TABLES, {first[0]["event_id"]: "A grim day came."})
        again = txt.narration_request(self.h, 3, 5)
        self.assertNotIn(first[0]["event_id"], [r["event_id"] for r in again])

    def test_books_respect_knowledge_cutoff(self):
        cutoff = 80
        for b in txt.make_books(self.h, cutoff):
            for page in b["pages"]:
                for m in __import__("re").finditer(r"Year (\d+):", page):
                    self.assertLessEqual(int(m.group(1)), cutoff, b["id"])
        ids = {b["id"] for b in txt.make_books(self.h, cutoff)}
        self.assertIn("gazetteer", ids)

    def test_pagination_keeps_every_line(self):
        lines = [f"Year {i}: something happened to somebody." for i in range(100)]
        joined = "\n".join(txt.pages(lines, 300))
        self.assertEqual(joined.split("\n"), lines)


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "proj"
        (self.root / "content").mkdir(parents=True)
        shutil.copytree(TABLES_SRC, self.root / "content" / "lore", ignore=shutil.ignore_patterns("worlds", "active.json", "director_brief.json"))
        api.generate(self.root, 5, {"years": 160})
        self.h = api.load(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_save_load_and_advance(self):
        self.assertEqual(self.h["year"], 160)
        api.advance(self.root, 10)
        self.assertEqual(api.load(self.root)["year"], 170)

    def test_worldmap_is_written_for_region_generation(self):
        path = api.world_dir(self.root, self.h["world_id"]) / "worldmap.json"
        wm = json.loads(path.read_text())
        self.assertEqual(wm["world_id"], self.h["world_id"])
        self.assertEqual(len(wm["sites"]), len(self.h["sites"]))
        for site in wm["sites"]:
            self.assertTrue(0 <= site["x"] <= wm["map_size"] and 0 <= site["y"] <= wm["map_size"])
            self.assertEqual(site["civ_name"], self.h["civs"][site["civ"]]["name"] if site["civ"] else "")
        for cid, civ in wm["civs"].items():
            for enemy in civ["at_war_with"]:
                self.assertIn(cid, wm["civs"][enemy]["at_war_with"])
        for b in wm["beasts"]:
            self.assertEqual(b["alive"], self.h["beasts"][b["id"]]["slain"] is None)
            self.assertEqual(len(b["lair"]), 2)
        self.assertEqual(api.worldmap(self.h), wm)

    def test_world_id_cannot_escape(self):
        with self.assertRaises(api.LoreError):
            api.world_dir(self.root, "../evil")

    def test_query_filters(self):
        civ = sorted(self.h["civs"])[0]
        evs = api.query(self.h, "events", civ=civ, min_importance=3, limit=500)
        self.assertTrue(evs and all(civ in e["civs"] and e["importance"] >= 3 for e in evs))
        self.assertTrue(all(f["death"] is None for f in api.query(self.h, "figures", alive_only=True, limit=500)))
        with self.assertRaises(api.LoreError):
            api.query(self.h, "bogus")

    def test_quest_hooks_reference_real_entities(self):
        hooks = api.quest_hooks(self.h, 50)
        self.assertTrue(hooks)
        for k in hooks:
            for s in k["sites"]:
                self.assertIn(s, self.h["sites"])
            for f in k["figures"]:
                self.assertIn(f, self.h["figures"])

    def test_memory_scope(self):
        fig = max(self.h["figures"].values(), key=lambda f: f["renown"])
        mem = api.agent_memory_items(self.h, fig["id"], 100)
        end = fig["death"] if fig["death"] is not None else self.h["year"]
        self.assertTrue(mem)
        for m in mem:
            self.assertGreaterEqual(m["year"], fig["birth"])
            self.assertLessEqual(m["year"], end)
        witnessed = {m["event"] for m in mem if m["mode"] == "witnessed"}
        for e in self.h["events"]:
            if fig["id"] in e["figures"] and fig["birth"] <= e["year"] <= end and e["importance"] >= 1:
                pass
        for eid in witnessed:
            ev = next(e for e in self.h["events"] if e["id"] == eid)
            self.assertIn(fig["id"], ev["figures"])

    def test_seed_agent_memory_and_policy(self):
        fig = next(f for f in self.h["figures"].values() if f["legendary"])
        af.create_profile(self.root, "sage", {"goals": ["remember"]})
        out = api.seed_agent_memories(self.root, self.h, "sage", fig["id"], 10)
        self.assertGreaterEqual(out["stored"], 2)
        self.assertTrue(af.get_memories(self.root, "sage", 50)["memories"][0]["text"].startswith("You are"))
        af.create_profile(self.root, "blank", {"goals": ["x"], "memory_policy": {"mode": "none"}})
        skipped = api.seed_agent_memories(self.root, self.h, "blank", fig["id"], 10)
        self.assertEqual(skipped["stored"], 0)
        self.assertIn("none", skipped["reason"])

    def test_director_brief_and_export(self):
        brief = api.director_brief(self.h)
        self.assertEqual(brief["year"], 160)
        self.assertTrue(brief["civs"])
        path = api.write_director_brief(self.root, self.h)
        self.assertEqual(json.loads(path.read_text())["world_id"], "main")
        for s in api.sites_export(self.h):
            self.assertTrue(0 <= s["x"] <= 1000 and 0 <= s["y"] <= 1000)

    def test_write_books(self):
        out = api.write_books(self.root, self.h, 120)
        d = Path(out["dir"])
        index = json.loads((d / "index.json").read_text())
        self.assertEqual(len(index["books"]), out["books"])
        self.assertEqual(out["printed"], out["books"])
        book = json.loads((d / f"{index['books'][0]['id']}.json").read_text())
        self.assertEqual(book["year_written"], 120)
        self.assertTrue(book["id"].endswith("_y120"))
        self.assertEqual(len(book["pages"]), index["books"][0]["pages"])
        again = api.write_books(self.root, self.h, 120)
        self.assertEqual((again["printed"], again["books"]), (0, out["books"]))
        later = api.write_books(self.root, self.h, 140)
        self.assertEqual(later["books"], out["books"] + later["printed"])
        self.assertTrue((d / f"{index['books'][0]['id']}.json").exists())

    def test_genesis_mapping(self):
        r = api.params_from_genesis("A grim, ancient world of dwarf and elf kingdoms haunted by dragons")
        self.assertEqual(r["params"]["years"], 400)
        self.assertGreater(r["params"]["violence"], 1.0)
        self.assertEqual(r["params"]["races"], ["dwarf", "elf"])
        self.assertEqual(r["params"]["mythic"], 0.8)
        self.assertTrue(r["reasons"])
        self.assertEqual(api.params_from_genesis("hello")["params"], {})
        p = api.params_from_genesis("quiet realistic farmland")["params"]
        self.assertEqual(p["mythic"], 0.0)
        self.assertLess(p["violence"], 1.0)


if __name__ == "__main__":
    unittest.main()
