import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import agent_framework as af
import director_memory as dm
import lore_api
import lore_text
import retcon

PROJECT = Path(__file__).resolve().parents[2] / "godot_project"


def one_edit(name: str) -> str:
    """A Berenstein-to-Berenstain style change: swap one interior vowel."""
    for i in range(len(name) - 2, 0, -1):
        if name[i] in "aeiou":
            return name[:i] + ("e" if name[i] != "e" else "a") + name[i + 1:]
    return name + "e"


class RetconTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        content = self.root / "content"
        shutil.copytree(PROJECT / "content" / "lore", content / "lore", ignore=shutil.ignore_patterns("worlds", "active.json"))
        shutil.copytree(PROJECT / "content" / "director_profiles", content / "director_profiles")
        shutil.copytree(PROJECT / "content" / "canon", content / "canon")
        lore_api.generate(self.root, 5, {"years": 150})
        self.h = lore_api.load(self.root)
        self.fig = max((f for f in self.h["figures"].values() if f["legendary"]), key=lambda f: f["renown"])
        self.old = self.fig["name"]
        self.new = one_edit(self.old)
        for agent in ("sage", "clerk", "stranger"):
            af.create_profile(self.root, agent, {"goals": ["remember"]})
        for agent in ("sage", "clerk"):
            lore_api.seed_agent_memories(self.root, self.h, agent, self.fig["id"], 10)
        af.add_memory(self.root, "stranger", "I never met anyone famous.", "observation", 1)
        lore_api.write_books(self.root, self.h)

    def tearDown(self):
        self.tmp.cleanup()

    def approve(self, rid, **kw):
        return retcon.review(self.root, rid, "approve", reviewed_by_gm=True, **kw)

    def memories(self, agent):
        return " ".join(m["text"] for m in af.get_memories(self.root, agent, 200)["memories"])

    def test_rename_end_to_end(self):
        entry = retcon.propose(self.root, "rename", self.fig["id"], self.new, witnesses=["sage"], reason="test")
        self.assertEqual(entry["status"], "pending")
        kinds = {r["kind"] for r in entry["residue_preview"]}
        self.assertIn("book", kinds)
        self.assertIn("witness", kinds)
        done = self.approve(entry["id"])
        self.assertEqual(done["status"], "applied")
        h = lore_api.load(self.root)
        self.assertEqual(h["figures"][self.fig["id"]]["name"], self.new)
        line = next(lore_text.describe(h, e) for e in h["events"] if self.fig["id"] in e["figures"])
        self.assertIn(self.new, line)
        self.assertEqual(h["retcons"], [entry["id"]])
        # Witnesses keep the old version; everyone else follows the record.
        self.assertIn(self.old, self.memories("sage"))
        self.assertNotIn(self.old, self.memories("clerk"))
        self.assertIn(self.new, self.memories("clerk"))
        self.assertEqual(done["result"], {"agents_converted": ["clerk"], "witnesses_kept": ["sage"]})
        # Printed books keep the old text forever. Printing again the same year adds nothing;
        # a later year prints new books with the new name beside the old ones.
        books = lore_api.world_dir(self.root, "main") / "books"
        bio = books / f"bio_{self.fig['id']}_y150.json"
        before = bio.read_text()
        self.assertIn(self.old, before)
        self.assertEqual(lore_api.write_books(self.root, h)["printed"], 0)
        self.assertEqual(bio.read_text(), before)
        lore_api.advance(self.root, 5)
        out = lore_api.write_books(self.root, lore_api.load(self.root))
        self.assertGreater(out["printed"], 0)
        later = books / f"bio_{self.fig['id']}_y155.json"
        self.assertIn(self.new, later.read_text())
        self.assertIn(self.old, bio.read_text())
        ids = [b["id"] for b in json.loads((books / "index.json").read_text())["books"]]
        self.assertIn(bio.stem, ids)
        self.assertIn(later.stem, ids)
        # Godot reads the folded canon state; the Director remembers both versions.
        st = retcon.state(self.root)
        self.assertEqual(st["values"][f"lore.{self.fig['id']}.name"]["value"], self.new)
        note = dm.recall(self.root, "default_director", "", wing="canon")[0]
        self.assertTrue(note["pinned"])
        self.assertIn(self.old, note["text"])

    def test_large_changes_need_the_gm_flag(self):
        with self.assertRaises(retcon.RetconError):
            retcon.propose(self.root, "rename", self.fig["id"], "Completely Different", witnesses=["sage"])
        retcon.propose(self.root, "rename", self.fig["id"], "Completely Different", witnesses=["sage"], large=True)

    def test_no_residue_means_no_retcon(self):
        shutil.rmtree(lore_api.world_dir(self.root, "main") / "books")
        entry = retcon.propose(self.root, "rename", self.fig["id"], self.new, witnesses=[])
        with self.assertRaises(retcon.RetconError):
            self.approve(entry["id"])
        entry2 = retcon.propose(self.root, "rename", self.fig["id"], self.new, props=["The old statue's plaque"])
        self.assertEqual(self.approve(entry2["id"])["residue"][0]["kind"], "prop")

    def test_text_retcon(self):
        entry = retcon.propose(self.root, "text", "camp_title", "THE RAIDERS CAMP", props=["the torn banner by the tent"])
        self.assertEqual(entry["old"], "THE RAIDER CAMP")
        self.approve(entry["id"])
        self.assertEqual(retcon.state(self.root)["values"]["text.camp_title"]["value"], "THE RAIDERS CAMP")
        again = retcon.propose(self.root, "text", "camp_title", "THE RAIDERS' CAMP", props=["banner"])
        self.assertEqual(again["old"], "THE RAIDERS CAMP")
        with self.assertRaises(retcon.RetconError):
            retcon.propose(self.root, "text", "not_a_key", "x")

    def test_detail_and_year(self):
        ev = next(e for e in self.h["events"] if e["type"] == "war_declared")
        old = ev["data"]["casus"]
        entry = retcon.propose(self.root, "detail", ev["id"], old[:-1] + ("s" if old[-1] != "s" else "e"), field="casus", props=["a treaty copy"])
        self.approve(entry["id"])
        self.assertNotEqual(lore_api.load(self.root)["events"][self.h["events"].index(ev)]["data"]["casus"], old)
        with self.assertRaises(retcon.RetconError):
            retcon.propose(self.root, "detail", ev["id"], "x", field="bogus")
        with self.assertRaises(retcon.RetconError):
            retcon.propose(self.root, "event_year", ev["id"], ev["year"] + 5)
        moved = 0
        for e in self.h["events"]:
            try:
                retcon.propose(self.root, "event_year", e["id"], e["year"] + 1, props=["a dated coin"])
                moved += 1
                break
            except retcon.RetconError:
                continue
        self.assertEqual(moved, 1)

    def test_limits_pause_and_review_rules(self):
        entry = retcon.propose(self.root, "rename", self.fig["id"], self.new, witnesses=["sage"])
        with self.assertRaises(PermissionError):
            retcon.review(self.root, entry["id"], "approve")
        retcon.set_paused(self.root, True)
        with self.assertRaises(retcon.RetconError):
            self.approve(entry["id"])
        retcon.set_paused(self.root, False, max_per_day=1)
        self.approve(entry["id"], now=1000.0)
        other = retcon.propose(self.root, "text", "camp_title", "THE RAIDERS CAMP", props=["banner"])
        with self.assertRaises(retcon.RetconError):
            self.approve(other["id"], now=2000.0)
        self.assertEqual(self.approve(other["id"], now=1000.0 + retcon.DAY + 1)["status"], "applied")
        rejected = retcon.review(self.root, retcon.propose(self.root, "text", "guard_title", "the camp guards", props=["x"])["id"],
                                 "reject", reviewed_by_gm=True)
        self.assertEqual(rejected["status"], "rejected")

    def test_stale_proposal_is_refused(self):
        a = retcon.propose(self.root, "text", "camp_title", "THE RAIDERS CAMP", props=["banner"])
        b = retcon.propose(self.root, "text", "camp_title", "THE RAIDER CAMPS", props=["banner"])
        self.approve(a["id"])
        with self.assertRaises(retcon.RetconError):
            self.approve(b["id"])

    def test_ledger_is_signed_under_the_integrity_key(self):
        with mock.patch.dict(os.environ, {"GM_INTEGRITY_KEY": "a-long-test-integrity-key"}):
            retcon.propose(self.root, "text", "camp_title", "THE RAIDERS CAMP", props=["banner"])
            path = self.root / "content/canon/ledger.json"
            data = json.loads(path.read_text())
            data["paused"] = True
            path.write_text(json.dumps(data))
            with self.assertRaises(retcon.RetconError):
                retcon.listing(self.root)

    def test_history_stays_valid_after_retcons(self):
        import lore_sim
        entry = retcon.propose(self.root, "rename", self.fig["id"], self.new, witnesses=["sage"])
        self.approve(entry["id"])
        h = lore_api.load(self.root)
        self.assertEqual(lore_sim.validate_history(h), [])
        lore_api.advance(self.root, 10)  # the world keeps simulating on top of the retcon
        self.assertEqual(lore_api.load(self.root)["figures"][self.fig["id"]]["name"], self.new)


if __name__ == "__main__":
    unittest.main()
