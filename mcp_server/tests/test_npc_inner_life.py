import json
import shutil
import struct
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import agent_framework as af
import agent_runtime as rt
import casting
import model_registry as models

PROJECT = Path(__file__).resolve().parents[2] / "godot_project"


def wav(seconds=0.05, rate=8000) -> bytes:
    frames = b"\x00\x00" * int(seconds * rate)
    return (b"RIFF" + struct.pack("<I", 36 + len(frames)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16)
            + b"data" + struct.pack("<I", len(frames)) + frames)


class Fake(BaseHTTPRequestHandler):
    chat = "{}"
    tts = wav()
    heard = "Open the gate, please."
    log: list = []

    def do_POST(self):
        raw = self.rfile.read(int(self.headers["Content-Length"]))
        type(self).log.append((self.path, raw))
        if self.path.endswith("/chat/completions"):
            out, ctype = json.dumps({"choices": [{"message": {"content": type(self).chat}}]}).encode(), "application/json"
        elif self.path.endswith("/audio/speech"):
            out, ctype = type(self).tts, "audio/wav"
        else:
            out, ctype = json.dumps({"text": type(self).heard}).encode(), "application/json"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *a):
        pass


class InnerLifeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.server.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        for sub in ("roles", "blueprints", "characters", "appearance", "schedules", "rules"):
            shutil.copytree(PROJECT / "content" / sub, self.root / "content" / sub)
        casting.cast(self.root, "camp_guard", "slice_guard", agent_id="brakka")
        self.profile = af.get_profile(self.root, "brakka")
        Fake.log = []
        self.n = 0

    def tearDown(self):
        self.tmp.cleanup()

    def route(self, *caps):
        models.register_endpoint(self.root, f"ep{len(caps)}{caps[0].replace('.', '')}", "Fake", "local_openai_compatible", self.url, ["fake"], list(caps))
        for c in caps:
            models.set_route(self.root, c, f"ep{len(caps)}{caps[0].replace('.', '')}", "fake")

    def batch(self, observations, state=None):
        self.n += 1
        p = rt.bridge(self.root) / "inbox" / f"batch_{100 + self.n}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"format": 1, "entities": {"slice_guard": {
            "observations": observations, "state": state or {"health": 70, "max_health": 70, "gm_control": False}}}}))

    def think(self):
        return rt.think(self.root, lambda p: rt.chat_caller(self.root, p))["entities"]["slice_guard"]

    def speaks(self):
        out = []
        for p in sorted((rt.bridge(self.root) / "outbox").glob("cmd_*.json")):
            out += [c for c in json.loads(p.read_text())["commands"] if c.get("action") == "speak"]
        return out

    def set_mood(self, mood):
        inner = rt.load_inner(self.root, "brakka", self.profile)
        inner.update(mood=mood, intensity=0.9)
        rt.save_inner(self.root, "brakka", inner)

    # --- feelings by rule
    def test_damage_and_pain_move_the_mood(self):
        inner = rt.load_inner(self.root, "brakka", self.profile)
        self.assertEqual(inner["mood"], "neutral")
        hit = rt.feel(self.profile, inner, [{"event": "damaged"}], {"health": 60, "max_health": 70})
        self.assertEqual(hit["mood"], "angry")
        hurt = rt.feel(self.profile, hit, [], {"health": 20, "max_health": 70})
        self.assertEqual((hurt["mood"], hurt["pain"]), ("pained", 0.71))
        calm = rt.feel(self.profile, {**hit, "intensity": 0.4}, [], {"health": 70, "max_health": 70})
        self.assertEqual(calm["mood"], "neutral")

    # --- reflexes without a model
    def test_good_mood_greets_cheerfully(self):
        self.set_mood("cheerful")
        self.batch([{"event": "player.addressed", "payload": {}}])
        out = self.think()
        self.assertEqual(out["reflex"], "cheerful")
        args = self.speaks()[0]["args"]
        self.assertIn(args["text"], self.profile["reflex_lines"]["cheerful"])
        self.assertEqual((args["emote"], args["voice"]["style"]), ("nod", "warm"))

    def test_pain_brings_a_groan_not_words(self):
        self.batch([{"event": "player.addressed", "payload": {}}], {"health": 15, "max_health": 70})
        out = self.think()
        args = self.speaks()[0]["args"]
        self.assertEqual((out["reflex"], args["text"], args["vocalize"]), ("pained", "", "groan"))
        self.assertEqual(args["voice"]["style"], "strained")

    def test_bad_mood_often_stops_at_a_grunt(self):
        self.set_mood("irritable")
        results = []
        for _ in range(2):
            self.batch([{"event": "player.addressed", "payload": {}}])
            self.think()
        texts = [c["args"]["text"] for c in self.speaks()]
        vocals = {c["args"]["vocalize"] for c in self.speaks()}
        self.assertIn("", texts)
        self.assertEqual(vocals, {"grunt"})

    def test_no_reflex_unless_addressed(self):
        self.batch([{"event": "target_detected", "payload": {}}])
        self.think()
        self.assertEqual(self.speaks(), [])

    # --- the model roleplays
    def test_model_chooses_mood_thought_and_a_grunt(self):
        self.route("agent_dialogue")
        Fake.chat = json.dumps({"inner": {"mood": "irritable", "intensity": 0.8, "thought": "Another nosy traveler. My feet hurt."},
                                "say": "", "vocalize": "grunt", "emote": "glare", "voice": {"style": "gruff", "pitch": 99}})
        self.batch([{"event": "player.addressed", "payload": {}}])
        out = self.think()
        args = self.speaks()[0]["args"]
        self.assertEqual((args["text"], args["vocalize"], args["emote"], args["voice"]["pitch"]), ("", "grunt", "glare", 12.0))
        inner = rt.load_inner(self.root, "brakka", self.profile)
        self.assertEqual((inner["mood"], inner["intensity"]), ("irritable", 0.8))
        self.assertIn("My feet hurt.", inner["thoughts"][-1])
        mems = [m["text"] for m in af.get_memories(self.root, "brakka", 50)["memories"]]
        self.assertTrue(any(m.startswith("(I thought)") for m in mems))
        self.assertTrue(any("grunted" in m for m in mems))
        user = json.loads(json.loads(Fake.log[0][1])["messages"][1]["content"])
        self.assertEqual(user["how_you_feel"]["mood"], "neutral")
        system = json.loads(Fake.log[0][1])["messages"][0]["content"]
        self.assertIn("may just grunt", system)

    def test_model_may_choose_silence(self):
        self.route("agent_dialogue")
        Fake.chat = json.dumps({"inner": {"mood": "sad", "thought": "Not today."}, "say": "", "vocalize": "none", "emote": "none"})
        self.batch([{"event": "player.addressed", "payload": {}}])
        self.think()
        self.assertEqual(self.speaks(), [])

    def test_invalid_expression_values_are_cleaned(self):
        actions, expr, update, dropped = rt.validate_reply(
            {"vocalize": "explode", "emote": "dance", "inner": {"mood": "ecstatic", "intensity": 5}, "voice": "loud"},
            ["speak"], self.profile)
        self.assertEqual((expr["vocalize"], expr["emote"]), ("none", "none"))
        self.assertNotIn("mood", update)
        self.assertEqual(update["intensity"], 1.0)
        self.assertEqual(expr["voice"]["voice_id"], "low_male")

    # --- voice out and in
    def test_tts_attaches_audio(self):
        self.route("agent_dialogue")
        self.route("voice.tts")
        Fake.chat = json.dumps({"say": "Halt.", "voice": {"style": "stern", "rate": 1.2}})
        self.batch([{"event": "player.addressed", "payload": {}}])
        self.think()
        args = self.speaks()[0]["args"]
        audio = rt.bridge(self.root) / "audio" / args["audio"]
        self.assertTrue(audio.read_bytes().startswith(b"RIFF"))
        body = json.loads(next(raw for path, raw in Fake.log if path.endswith("/audio/speech")))
        self.assertEqual((body["input"], body["voice"], body["speed"]), ("Halt.", "low_male", 1.2))
        self.assertIn("stern", body["instructions"])

    def test_bad_tts_output_still_speaks(self):
        self.route("agent_dialogue")
        self.route("voice.tts")
        Fake.chat = json.dumps({"say": "Halt."})
        Fake.tts = b"not audio"
        try:
            self.batch([{"event": "player.addressed", "payload": {}}])
            out = self.think()
        finally:
            Fake.tts = wav()
        self.assertNotIn("audio", self.speaks()[0]["args"])
        self.assertTrue(any("tts failed" in n for n in out["notes"]))

    def test_player_voice_is_transcribed(self):
        self.route("speech.transcribe")
        audio = rt.bridge(self.root) / "inbox" / "audio" / "voice_abc123.wav"
        audio.parent.mkdir(parents=True, exist_ok=True)
        audio.write_bytes(wav())
        self.batch([{"event": "player.voice", "payload": {"file": "voice_abc123.wav"}}])
        self.think()
        mems = [m["text"] for m in af.get_memories(self.root, "brakka", 50)["memories"]]
        self.assertIn('The player said: "Open the gate, please."', mems)
        self.assertFalse(audio.exists())
        self.assertTrue(any(b'name="file"' in raw for path, raw in Fake.log if "transcriptions" in path))

    def test_distance_garbles_what_is_heard(self):
        line = "Meet me at the north gate after dark with the stolen keys"
        self.batch([{"event": "player.spoke", "payload": {"text": line, "volume": "whisper", "clarity": 0.35, "distance": 55}}])
        out = self.think()
        heard = next(m for m in [m["text"] for m in af.get_memories(self.root, "brakka", 50)["memories"]] if "partly caught" in m)
        self.assertIn("whispered", heard)
        self.assertIn("...", heard)
        self.assertLess(len(heard.split()), len(line.split()) + 8)
        self.assertNotIn("reflex", out)  # barely-heard speech does not prompt a reply
        self.assertEqual(rt.garble(line, 0.35, "x"), rt.garble(line, 0.35, "x"))
        self.assertEqual(rt.garble(line, 1.0, "x"), line)
        self.assertEqual(rt.garble("one", 0.0, "x"), "...")

    def test_shared_voice_file_is_transcribed_once(self):
        self.route("speech.transcribe")
        casting.cast(self.root, "camp_guard", "gate_guard_2")
        audio = rt.bridge(self.root) / "inbox" / "audio" / "voice_shared.wav"
        audio.parent.mkdir(parents=True, exist_ok=True)
        audio.write_bytes(wav())
        p = rt.bridge(self.root) / "inbox" / "batch_900.json"
        obs = lambda c: {"observations": [{"event": "player.voice", "payload": {"file": "voice_shared.wav", "volume": "normal", "clarity": c}}],
                         "state": {}}
        p.write_text(json.dumps({"format": 1, "entities": {"slice_guard": obs(1.0), "gate_guard_2": obs(0.5)}}))
        rt.think(self.root, lambda pr: rt.chat_caller(self.root, pr))
        self.assertEqual(sum(1 for path, _ in Fake.log if "transcriptions" in path), 1)
        self.assertFalse(audio.exists())
        far = [m["text"] for m in af.get_memories(self.root, "camp_guard_gate_guard_2", 50)["memories"]]
        self.assertTrue(any("partly caught" in m for m in far))

    def test_unheard_voice_without_a_route(self):
        self.batch([{"event": "player.voice", "payload": {"file": "voice_x.wav"}}])
        self.think()
        mems = [m["text"] for m in af.get_memories(self.root, "brakka", 50)["memories"]]
        self.assertIn("The player said something aloud that I could not make out.", mems)

    # --- casting
    def test_cast_fits_the_role(self):
        self.assertEqual(self.profile["role_id"], "camp_guard")
        self.assertEqual(self.profile["voice"]["voice_id"], "low_male")
        self.assertIn("speak", rt.assignment_for_entity(self.root, "slice_guard")["capabilities"]["actions"])
        out = casting.cast(self.root, "camp_guard", "gate_guard_2", name="Orsk", position=[300, 200], spawn=True)
        cmds = json.loads((rt.bridge(self.root) / "outbox" / f"{out['queued']}.json").read_text())["commands"]
        self.assertEqual(cmds[0]["kind"], "gm_spawn")
        self.assertEqual((cmds[0]["scene"], cmds[0]["position"]), ("res://scenes/guard.tscn", [300.0, 200.0]))
        self.assertEqual(cmds[1]["kind"], "refresh_assignments")
        self.assertEqual(af.get_profile(self.root, out["agent_id"])["name"], "Orsk")

    def test_cast_rules(self):
        with self.assertRaises(casting.CastingError):
            casting.cast(self.root, "no_such_role", "x1")
        with self.assertRaises(casting.CastingError):
            casting.cast(self.root, "camp_guard", "x2", spawn=True)
        with self.assertRaises(casting.CastingError):
            casting.cast(self.root, "camp_guard", "slice_guard", agent_id="someone_else")
        again = casting.cast(self.root, "camp_guard", "slice_guard", agent_id="brakka")
        self.assertFalse(again["profile_created"])
        out = casting.uncast(self.root, "slice_guard", despawn=True)
        self.assertEqual(out["agent_id"], "brakka")
        self.assertIsNone(rt.assignment_for_entity(self.root, "slice_guard"))
        cmds = json.loads((rt.bridge(self.root) / "outbox" / f"{out['queued']}.json").read_text())["commands"]
        self.assertEqual([c["kind"] for c in cmds], ["gm_despawn", "refresh_assignments"])
        self.assertEqual(casting.list_roles(self.root)[0]["role_id"], "camp_guard")

    def test_gm_queue_commands(self):
        rt.gm_command(self.root, "slice_guard", "speak", {"text": "Hold!"}, mode="now")
        rt.gm_queue(self.root, "slice_guard", "skip")
        with self.assertRaises(rt.RuntimeError_):
            rt.gm_command(self.root, "slice_guard", "speak", {}, mode="later")
        with self.assertRaises(rt.RuntimeError_):
            rt.gm_queue(self.root, "slice_guard", "shuffle")
        self.assertFalse(rt.npc_status(self.root)["reported"])


if __name__ == "__main__":
    unittest.main()
