import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import feedback

class FeedbackTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.inbox = self.root / "content" / "feedback" / "inbox"
        self.inbox.mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def put(self, fid, kind="bug", text="The guard walked through the tent.", **extra):
        (self.inbox / f"{fid}.json").write_text(json.dumps({"format": 1, "id": fid, "kind": kind, "text": text,
                                                            "created_unix": 1.0, "context": {"scene": "res://x.tscn"}, **extra}))

    def test_ingest_list_and_counts(self):
        self.put("fb_1_000001")
        self.put("fb_2_000002", "idea", "Let me pet the camp dog.")
        out = feedback.list_items(self.root)
        self.assertEqual(out["new"], 2)
        self.assertEqual(out["counts"], {"open": 2})
        self.assertEqual([i["id"] for i in out["items"]], ["fb_2_000002", "fb_1_000001"])
        self.assertEqual(feedback.list_items(self.root, kind="idea")["items"][0]["text"], "Let me pet the camp dog.")
        self.assertFalse(list(self.inbox.glob("fb_*.json")))
        self.assertEqual(feedback.get(self.root, "fb_1_000001")["context"]["scene"], "res://x.tscn")

    def test_invalid_messages_are_quarantined(self):
        self.put("fb_3_000003", kind="rant")
        self.put("fb_4_000004", text="  ")
        (self.inbox / "fb_5_000005.json").write_text("{nope")
        self.put("fb_6_000006", id="fb_7_000007")
        self.assertEqual(feedback.ingest(self.root), 0)
        self.assertEqual(len(list((self.inbox / "rejected").glob("*.json"))), 4)

    def test_reply_reaches_the_game(self):
        self.put("fb_1_000001", "question", "How do I open the gate?")
        feedback.ingest(self.root)
        item = feedback.reply(self.root, "fb_1_000001", "Talk to the guard  while he is in a good mood.")
        self.assertEqual(item["status"], "answered")
        reply = json.loads((self.root / "content/feedback/replies/fb_1_000001_1.json").read_text())
        self.assertEqual(reply["reply"], "Talk to the guard while he is in a good mood.")
        resolved = feedback.update(self.root, "fb_1_000001", "resolved", "fixed in v42")
        self.assertEqual([h["status"] for h in resolved["history"]], ["open", "answered", "resolved"])

    def test_resolution_feedback(self):
        self.put("fb_1_000001", "bug", "The wall is floating.")
        feedback.ingest(self.root)
        # Mock agent profile to avoid FileNotFoundError in agents.add_memory
        profile_dir = self.root / "content" / "agents" / "profiles"
        profile_dir.mkdir(parents=True)
        (profile_dir / "agent_1.json").write_text(json.dumps({"agent_id": "agent_1", "memory_policy": {"mode": "summary"}}))
        
        feedback.update(self.root, "fb_1_000001", "resolved", "Fixed wall", agent_id="agent_1")
        
        # Verify memory was added
        state_path = self.root / "content" / "agents" / "state" / "agent_1.json"
        self.assertTrue(state_path.exists(), f"State file {state_path} should exist")
        state = json.loads(state_path.read_text())
        self.assertTrue(any("Feedback fb_1_000001 resolved: Fixed wall" in m["text"] for m in state["memories"]))

if __name__ == "__main__":
    unittest.main()
