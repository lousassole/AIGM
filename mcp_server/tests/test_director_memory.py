import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import director_memory as dm
import lore_api
import lore_sim as sim
import tuning

TABLES_SRC = Path(__file__).resolve().parents[2] / "godot_project" / "content" / "lore"
TABLES = json.loads((TABLES_SRC / "tables.json").read_text())


class DirectorMemoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_remember_and_recall_by_keyword(self):
        dm.remember(self.root, "dir", "civ_01", "wars", "The dwarves besieged the elven bridge", 4, 10)
        dm.remember(self.root, "dir", "civ_01", "wars", "A harvest festival was held", 1, 11)
        hits = dm.recall(self.root, "dir", "dwarves bridge")
        self.assertEqual(len(hits), 1)
        self.assertIn("besieged", hits[0]["text"])
        self.assertEqual((hits[0]["wing"], hits[0]["room"]), ("civ_01", "wars"))

    def test_link_match_outranks_keywords(self):
        dm.remember(self.root, "dir", "w", "r", "Someone did something notable", 1, 5, links=["fig_0007"])
        dm.remember(self.root, "dir", "w", "r", "fig notes about a notable thing", 3, 5)
        hits = dm.recall(self.root, "dir", "notable fig_0007")
        self.assertEqual(hits[0]["links"], ["fig_0007"])

    def test_recency_and_importance_break_ties(self):
        dm.remember(self.root, "dir", "w", "r", "river crossing old", 2, 1)
        dm.remember(self.root, "dir", "w", "r", "river crossing new", 2, 90)
        dm.remember(self.root, "dir", "w", "r", "river crossing vital", 5, 1)
        order = [h["text"] for h in dm.recall(self.root, "dir", "river crossing", now=100)]
        self.assertEqual(order[0], "river crossing vital")
        self.assertEqual(order[1], "river crossing new")

    def test_filters_and_validation(self):
        dm.remember(self.root, "dir", "a", "x", "alpha event", 2, 1)
        dm.remember(self.root, "dir", "b", "x", "alpha event", 2, 1)
        self.assertEqual(len(dm.recall(self.root, "dir", "alpha", wing="a")), 1)
        for bad in (("../w", "r", "t", 2), ("w", "r", "", 2), ("w", "r", "t", 9), ("w", "r", "t", True)):
            with self.assertRaises(dm.MemoryError_):
                dm.remember(self.root, "dir", *bad)
        with self.assertRaises(ValueError):
            dm.remember(self.root, "../evil", "w", "r", "t", 2)

    def test_room_cap_folds_least_important_into_gist(self):
        for i in range(tuning.current("memory.room_cap") + 10):
            dm.remember(self.root, "dir", "w", "r", f"minor event number {i}", 1, i)
        dm.remember(self.root, "dir", "w", "r", "the crowning of the king", 5, 0)
        m = dm.palace_map(self.root, "dir")["wings"]["w"]["r"]
        self.assertEqual(m["entries"], tuning.current("memory.room_cap"))
        self.assertTrue(m["gist"])
        self.assertTrue(dm.recall(self.root, "dir", "crowning"))

    def test_pinned_entries_survive_folding(self):
        dm.remember(self.root, "dir", "w", "r", "sacred oath", 1, 0, pinned=True)
        for i in range(tuning.current("memory.room_cap") + 5):
            dm.remember(self.root, "dir", "w", "r", f"filler {i}", 3, i + 1)
        self.assertTrue(dm.recall(self.root, "dir", "sacred oath"))

    def test_forget_and_pin(self):
        out = dm.remember(self.root, "dir", "w", "r", "secret plan", 2, 1)
        dm.set_pinned(self.root, "dir", out["id"], True)
        self.assertTrue(dm.recall(self.root, "dir", "secret")[0]["pinned"])
        dm.forget(self.root, "dir", out["id"])
        self.assertEqual(dm.recall(self.root, "dir", "secret"), [])
        with self.assertRaises(dm.MemoryError_):
            dm.forget(self.root, "dir", "nope")

    def test_directors_are_separate(self):
        dm.remember(self.root, "one", "w", "r", "private note", 2, 1)
        self.assertEqual(dm.recall(self.root, "two", "private"), [])

    def test_seed_from_lore_is_idempotent_and_linked(self):
        h = sim.new_world(5, {"years": 150}, TABLES)
        first = dm.seed_from_lore(self.root, "dir", h)
        self.assertGreater(first["stored"], 20)
        second = dm.seed_from_lore(self.root, "dir", h)
        self.assertEqual(second["stored"], 0)
        civ = sorted(h["civs"])[0]
        hits = dm.recall(self.root, "dir", f"what happened to {civ}", limit=10)
        self.assertTrue(hits)
        self.assertTrue(all(civ in x["links"] for x in hits[:3]))
        self.assertTrue(all(x["source"] == "lore" for x in hits))

    def test_advanced_world_seeds_only_new_events(self):
        h = sim.new_world(5, {"years": 100}, TABLES)
        a = dm.seed_from_lore(self.root, "dir", h)
        sim.advance(h, 50, TABLES)
        b = dm.seed_from_lore(self.root, "dir", h)
        self.assertGreater(b["stored"], 0)
        self.assertEqual(dm.seed_from_lore(self.root, "dir", h)["stored"], 0)
        self.assertGreater(a["stored"], 0)


if __name__ == "__main__":
    unittest.main()
