import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import director_memory as dm
import memory_eval

GROUPS = [{"king", "crowned", "coronation", "monarch"}, {"plague", "disease", "outbreak"},
          {"besieged", "siege", "fortress", "stronghold", "elven", "elf"}, {"bandits", "robbed", "thieves", "merchant", "traders", "caravan"},
          {"harvest", "starved", "famine", "crop"}, {"dragon", "wyrm", "burned"}, {"treaty", "peace", "agreement"},
          {"silver", "ore", "seam", "miners", "precious"}, {"murdered", "assassination", "prince", "heir"},
          {"floods", "drowned", "waters", "rising"}, {"taxes", "tariff", "cloth", "fabric"}, {"comet", "omen", "sky", "doom"}]


def concept_embedder(texts):
    out = []
    for t in texts:
        words = set(t.lower().replace(",", " ").split())
        out.append([float(len(words & g)) for g in GROUPS] + [0.01])
    return out


class EvalTests(unittest.TestCase):
    def test_builtin_keyword_baseline_is_weak(self):
        r = memory_eval.evaluate_builtin(3)
        self.assertEqual(set(r["modes"]), {"keyword"})
        self.assertEqual(r["cases"], len(memory_eval.BUILTIN))
        self.assertLess(r["modes"]["keyword"]["recall_at_k"], 0.6)

    def test_good_embedder_beats_keywords(self):
        r = memory_eval.evaluate_builtin(3, concept_embedder, "concepts")
        self.assertGreater(r["modes"]["semantic"]["recall_at_k"], r["modes"]["keyword"]["recall_at_k"])
        self.assertGreaterEqual(r["modes"]["semantic"]["mrr"], 0.9)

    def test_useless_embedder_scores_no_better(self):
        r = memory_eval.evaluate_builtin(3, lambda ts: [[1.0, 0.0] for _ in ts], "flat")
        self.assertLessEqual(r["modes"]["semantic"]["mrr"], 1.0)
        self.assertTrue(all(c["rank"] is None or c["rank"] >= 1 for c in r["modes"]["semantic"]["cases"]))

    def test_custom_cases_on_a_real_palace_do_not_change_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            a = dm.remember(root, "d", "w", "r", "the bridge collapsed", 2, 1)["id"]
            dm.remember(root, "d", "w", "r", "the mill burned", 2, 1)
            before = (root / "content/director_memory/d.json").read_text()
            r = memory_eval.evaluate(root, "d", [{"query": "bridge", "expected": [a]}], 1)
            self.assertEqual(r["modes"]["keyword"]["recall_at_k"], 1.0)
            self.assertEqual(r["modes"]["keyword"]["mrr"], 1.0)
            self.assertEqual((root / "content/director_memory/d.json").read_text(), before)


if __name__ == "__main__":
    unittest.main()
