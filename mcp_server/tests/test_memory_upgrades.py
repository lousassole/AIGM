import json
import os
import re
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import agent_framework as af
import director_memory as dm
import embeddings
import model_registry as models
import world_lock
import tuning

CONCEPTS = {"king": 0, "monarch": 0, "ruler": 0, "crown": 0, "war": 1, "battle": 1, "siege": 1, "fight": 1,
            "plague": 2, "disease": 2, "sickness": 2, "fever": 2}


def fake_vector(text):
    v = [0.0] * 4
    for w in re.findall(r"[a-z]+", text.lower()):
        if w in CONCEPTS:
            v[CONCEPTS[w]] += 1.0
    v[3] = 0.01
    return v


class _Handler(BaseHTTPRequestHandler):
    calls = 0

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        type(self).calls += 1
        data = [{"index": i, "embedding": fake_vector(t)} for i, t in enumerate(body["input"])]
        raw = json.dumps({"data": data[::-1]}).encode()  # reversed: the client must sort by index
        self.send_response(200)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *a):
        pass


class StemAndWeightTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_stemming_matches_word_forms(self):
        dm.remember(self.root, "d", "w", "r", "The dwarves besieged the bridge", 2, 1)
        for query in ("besiege", "besieging", "besieges"):
            self.assertTrue(dm.recall(self.root, "d", query), query)
        self.assertEqual(dm.stem("ladies"), "lady")
        self.assertEqual(dm.stem("glass"), "glass")

    def test_rare_words_outweigh_common_ones(self):
        for i in range(6):
            dm.remember(self.root, "d", "w", "r", f"the army marched north {i}", 2, 5)
        dm.remember(self.root, "d", "w", "r", "the dragon marched", 2, 5)
        hits = dm.recall(self.root, "d", "dragon army")
        self.assertIn("dragon", hits[0]["text"])


class AccessTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        dm.remember(self.root, "d", "open", "r", "public rumor about the mill", 2, 1)
        dm.remember(self.root, "d", "secret", "r", "hidden plot about the mill", 2, 1)
        dm.restrict_wing(self.root, "d", "secret", ["spymaster"])

    def tearDown(self):
        self.tmp.cleanup()

    def test_outsider_sees_only_open_wings(self):
        texts = [h["text"] for h in dm.recall(self.root, "d", "mill", caller="guard")]
        self.assertEqual(texts, ["public rumor about the mill"])
        self.assertNotIn("secret", dm.palace_map(self.root, "d", caller="guard")["wings"])

    def test_reader_and_owner_see_everything(self):
        self.assertEqual(len(dm.recall(self.root, "d", "mill", caller="spymaster")), 2)
        self.assertEqual(len(dm.recall(self.root, "d", "mill")), 2)

    def test_outsider_cannot_write_pin_or_forget(self):
        secret_id = dm.recall(self.root, "d", "plot")[0]["id"]
        with self.assertRaises(dm.MemoryError_):
            dm.remember(self.root, "d", "secret", "r", "planted lie", 2, 1, caller="guard")
        with self.assertRaises(dm.MemoryError_):
            dm.forget(self.root, "d", secret_id, caller="guard")
        with self.assertRaises(dm.MemoryError_):
            dm.set_pinned(self.root, "d", secret_id, True, caller="guard")
        dm.forget(self.root, "d", secret_id, caller="spymaster")

    def test_restriction_can_be_lifted(self):
        dm.restrict_wing(self.root, "d", "secret", None)
        self.assertEqual(len(dm.recall(self.root, "d", "mill", caller="guard")), 2)


class EnforcedAccessTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        dm.remember(self.root, "d", "open", "r", "public rumor about the mill", 2, 1)
        dm.remember(self.root, "d", "vault", "r", "hidden plot about the mill", 2, 1)
        out = dm.restrict_wing(self.root, "d", "vault", ["spy", "owner"], enforce=True)
        self.tokens = out["tokens"]

    def tearDown(self):
        self.tmp.cleanup()

    def test_tokens_are_issued_once_and_stored_hashed(self):
        self.assertTrue(self.tokens["spy"] and self.tokens["owner"] and self.tokens["spy"] != self.tokens["owner"])
        raw = (self.root / "content" / "director_memory" / "d.json").read_text()
        for t in self.tokens.values():
            self.assertNotIn(t, raw)

    def test_omitting_the_caller_is_not_ownership(self):
        texts = [h["text"] for h in dm.recall(self.root, "d", "mill")]
        self.assertEqual(texts, ["public rumor about the mill"])
        self.assertNotIn("vault", dm.palace_map(self.root, "d")["wings"])

    def test_wrong_or_missing_token_is_denied(self):
        for kw in ({"caller": "spy"}, {"caller": "spy", "token": "nope"}, {"caller": "spy", "token": self.tokens["owner"]},
                   {"caller": "guard", "token": self.tokens["spy"]}):
            self.assertEqual(len([h for h in dm.recall(self.root, "d", "plot", **kw)]), 0, kw)

    def test_valid_token_reads_writes_pins_and_forgets(self):
        who = {"caller": "spy", "token": self.tokens["spy"]}
        hits = dm.recall(self.root, "d", "plot", **who)
        self.assertEqual(len(hits), 1)
        self.assertTrue(dm.remember(self.root, "d", "vault", "r", "new secret", 2, 2, **who)["stored"])
        dm.set_pinned(self.root, "d", hits[0]["id"], True, **who)
        dm.forget(self.root, "d", hits[0]["id"], **who)
        with self.assertRaises(dm.MemoryError_):
            dm.remember(self.root, "d", "vault", "r", "forged", 2, 3, caller="spy", token="bad")
        with self.assertRaises(dm.MemoryError_):
            dm.forget(self.root, "d", dm.recall(self.root, "d", "secret", **who)[0]["id"])

    def test_rotation_invalidates_old_tokens(self):
        new = dm.restrict_wing(self.root, "d", "vault", ["spy"], enforce=True)["tokens"]
        self.assertEqual(dm.recall(self.root, "d", "plot", caller="spy", token=self.tokens["spy"]), [])
        self.assertEqual(len(dm.recall(self.root, "d", "plot", caller="spy", token=new["spy"])), 1)

    def test_enforced_wing_needs_a_reader_and_can_be_lifted(self):
        with self.assertRaises(dm.MemoryError_):
            dm.restrict_wing(self.root, "d", "vault", [], enforce=True)
        dm.restrict_wing(self.root, "d", "vault", None)
        self.assertEqual(len(dm.recall(self.root, "d", "mill")), 2)

    def test_lore_seeding_still_fills_an_enforced_wing(self):
        import lore_sim as sim
        tables = json.loads((Path(__file__).resolve().parents[2] / "godot_project/content/lore/tables.json").read_text())
        h = sim.new_world(5, {"years": 100}, tables)
        dm.restrict_wing(self.root, "d", sorted(h["civs"])[0], ["spy"], enforce=True)
        self.assertGreater(dm.seed_from_lore(self.root, "d", h)["stored"], 0)
        self.assertEqual(dm.recall(self.root, "d", "", wing=sorted(h["civs"])[0]), [])


class EpochTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.epoch = self.root / "content" / "director_memory" / world_lock.EPOCH_NAME

    def tearDown(self):
        self.tmp.cleanup()

    def test_write_after_restore_is_refused_then_retry_works(self):
        dm.remember(self.root, "d", "w", "r", "first", 2, 1)
        palace = dm._load(self.root, "d")  # a read before the restore
        self.epoch.write_text("restore-1")  # Godot finishes a restore
        with self.assertRaises(world_lock.StaleState):
            dm._save(self.root, palace)
        self.assertTrue(dm.remember(self.root, "d", "w", "r", "second", 2, 2)["stored"])

    def test_read_after_restore_writes_normally(self):
        dm.remember(self.root, "d", "w", "r", "first", 2, 1)
        self.epoch.write_text("restore-1")
        self.assertTrue(dm.remember(self.root, "d", "w", "r", "second", 2, 2)["stored"])
        self.epoch.write_text("restore-2")
        self.assertTrue(dm.remember(self.root, "d", "w", "r", "third", 2, 3)["stored"])

    def test_agent_state_write_after_restore_is_refused(self):
        af.create_profile(self.root, "mara", {"goals": ["x"]})
        path = self.root / "content" / "agents" / "profiles" / "mara.json"
        data = af._read(path)
        (self.root / "content" / "agents" / world_lock.EPOCH_NAME).write_text("restore-1")
        with self.assertRaises(world_lock.StaleState):
            af._write(path, data)
        af._write(path, af._read(path))


class LockTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_fresh_lock_blocks_writers(self):
        dm.remember(self.root, "d", "w", "r", "before", 2, 1)
        lock = self.root / "content" / "director_memory" / world_lock.LOCK_NAME
        lock.write_text("x")
        with self.assertRaises(world_lock.RestoreInProgress):
            dm.remember(self.root, "d", "w", "r", "during", 2, 2)
        af_dir = self.root / "content" / "agents"
        af_dir.mkdir(parents=True)
        (af_dir / world_lock.LOCK_NAME).write_text("x")
        with self.assertRaises(world_lock.RestoreInProgress):
            af.create_profile(self.root, "mara", {"goals": ["x"]})

    def test_removed_or_stale_lock_allows_writers(self):
        lock = self.root / "content" / "director_memory" / world_lock.LOCK_NAME
        lock.parent.mkdir(parents=True)
        lock.write_text("x")
        old = time.time() - tuning.current("world.lock_stale_seconds") - 5
        os.utime(lock, (old, old))
        self.assertTrue(dm.remember(self.root, "d", "w", "r", "after stale", 2, 1)["stored"])
        lock.unlink()
        self.assertTrue(dm.remember(self.root, "d", "w", "r", "after removal", 2, 2)["stored"])


class ParityTests(unittest.TestCase):
    def test_lock_name_matches_godot(self):
        src = (Path(__file__).resolve().parents[2] / "godot_project/addons/game_master/runtime/gm_checkpoint_manager.gd").read_text()
        m = re.search(r'const RESTORE_LOCK := "([^"]+)"', src)
        self.assertEqual(m.group(1), world_lock.LOCK_NAME)
        self.assertIn('const RESTORE_EPOCH := "%s"' % world_lock.EPOCH_NAME, src)
        racy = re.search(r"const RACY_SECONDS := (\d+)", src)
        self.assertGreaterEqual(int(racy.group(1)), 2)


class EmbeddingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), _Handler)
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _route(self, url=None):
        models.register_endpoint(self.root, "emb", "Embedder", "local_openai_compatible",
                                 url or f"http://127.0.0.1:{self.port}", ["fake"], ["embeddings"])
        models.set_route(self.root, "embeddings", "emb", "fake")

    def test_no_route_means_none(self):
        self.assertIsNone(embeddings.endpoint_embedder(self.root))

    def test_semantic_recall_finds_what_keywords_miss(self):
        self._route()
        embed, model = embeddings.endpoint_embedder(self.root)
        dm.remember(self.root, "d", "w", "r", "The king was crowned at dawn", 2, 1)
        dm.remember(self.root, "d", "w", "r", "A harvest of barley filled the barns", 2, 1)
        self.assertEqual(dm.recall(self.root, "d", "monarch"), [])
        out = dm.embed_missing(self.root, "d", embed, model)
        self.assertEqual((out["embedded"], out["remaining"]), (2, 0))
        hits = dm.recall(self.root, "d", "monarch", embedder=embed, model_id=model)
        self.assertEqual([h["text"] for h in hits], ["The king was crowned at dawn"])
        self.assertGreater(hits[0]["similarity"], 0.9)
        self.assertNotIn("vec", hits[0])

    def test_embed_missing_is_incremental_and_model_aware(self):
        self._route()
        embed, model = embeddings.endpoint_embedder(self.root)
        dm.remember(self.root, "d", "w", "r", "plague struck the town", 2, 1)
        dm.embed_missing(self.root, "d", embed, model)
        before = _Handler.calls
        self.assertEqual(dm.embed_missing(self.root, "d", embed, model)["embedded"], 0)
        self.assertEqual(_Handler.calls, before)
        dm.remember(self.root, "d", "w", "r", "a siege began", 2, 2)
        self.assertEqual(dm.embed_missing(self.root, "d", embed, model)["embedded"], 1)
        self.assertEqual(dm.embed_missing(self.root, "d", embed, "other-model")["embedded"], 2)

    def test_stale_vectors_from_another_model_are_ignored(self):
        self._route()
        embed, model = embeddings.endpoint_embedder(self.root)
        dm.remember(self.root, "d", "w", "r", "the king died", 2, 1)
        dm.embed_missing(self.root, "d", embed, "old-model")
        self.assertEqual(dm.recall(self.root, "d", "monarch", embedder=embed, model_id=model), [])

    def test_non_loopback_endpoint_is_refused(self):
        models.register_endpoint(self.root, "remote", "Remote", "hosted_openai_compatible", "https://api.example.com",
                                 ["fake"], ["embeddings"])
        models.set_route(self.root, "embeddings", "remote", "fake")
        with self.assertRaises(ValueError):
            embeddings.endpoint_embedder(self.root)

    def test_cosine(self):
        self.assertAlmostEqual(embeddings.cosine([1, 0], [1, 0]), 1.0)
        self.assertEqual(embeddings.cosine([1, 0], [0, 1]), 0.0)
        self.assertEqual(embeddings.cosine([], []), 0.0)
        self.assertEqual(embeddings.cosine([0, 0], [1, 1]), 0.0)


if __name__ == "__main__":
    unittest.main()
