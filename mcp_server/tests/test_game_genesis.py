import json
import tempfile
import unittest
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import game_genesis as gg


class GameGenesisTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_guided_interview_returns_one_question_at_a_time(self):
        started = gg.start_interview(self.root, "my_game", "session_a")
        self.assertEqual(started["next_question"]["id"], "premise")
        self.assertTrue(started["one_question_at_a_time"])
        result = gg.answer_question(self.root, "session_a", "premise", "A city built on a sleeping giant")
        self.assertEqual(result["next_question"]["id"], "player_role")
        next_q = gg.get_next_question(self.root, "session_a")
        self.assertEqual(next_q["question"]["id"], "player_role")
        self.assertEqual(next_q["progress"]["total"], 20)

    def test_assumptions_are_distinguished_from_confirmed_decisions(self):
        gg.start_interview(self.root, "my_game", "session_a")
        gg.answer_question(self.root, "session_a", "premise", "A haunted frontier", confidence="assumption", notes="Needs confirmation")
        profile = gg.get_profile(self.root, "my_game")
        self.assertEqual(len(profile["assumptions"]), 1)
        self.assertEqual(profile["confirmed_decisions"], [])

    def test_skip_preserves_unresolved_state(self):
        gg.start_interview(self.root, "my_game", "session_a")
        result = gg.skip_question(self.root, "session_a", "premise", "Still brainstorming")
        self.assertEqual(result["next_question"]["id"], "player_role")
        finalized = gg.finalize_profile(self.root, "my_game")
        self.assertGreater(finalized["unresolved_count"], 0)
        self.assertFalse(finalized["generation_authorized"])

    def test_revision_increments_profile_version_and_logs_history(self):
        gg.start_interview(self.root, "my_game", "session_a")
        gg.answer_question(self.root, "session_a", "premise", "First premise")
        result = gg.revise_decision(self.root, "my_game", "premise", "Revised premise", "GM changed direction")
        profile = gg.get_profile(self.root, "my_game")
        self.assertEqual(result["profile_version"], 2)
        self.assertEqual(profile["concept"]["premise"], "Revised premise")
        self.assertEqual(profile["decision_log"][-1]["previous_value"], "First premise")

    def test_prompt_to_game_asks_only_for_missing_fields(self):
        parsed = {"concept": {"premise": "A space salvage crew"},
                  "genre_setting": {"primary_genre": "science fiction", "setting": "Derelict stations"}}
        result = gg.start_from_prompt(self.root, "space_game", "A sci-fi salvage game", parsed, "prompt_session")
        self.assertEqual(result["next_question"]["id"], "player_role")
        self.assertEqual(result["missing_question_count"], 17)
        self.assertTrue(result["shared_profile_schema"])

    def test_prompt_profile_and_guided_profile_share_schema(self):
        guided = gg.start_interview(self.root, "guided", "guided_session")["profile"]
        prompt = gg.start_from_prompt(self.root, "prompt", "prompt", {})["profile"]
        self.assertEqual(set(guided), set(prompt))

    def test_adaptive_follow_up_is_inserted_after_parent_and_tracked(self):
        gg.start_interview(self.root, "my_game", "session_a")
        gg.answer_question(self.root, "session_a", "premise", "A city on a giant")
        added = gg.add_follow_up_question(self.root, "session_a", "premise",
            "What evidence suggests the city is alive?", "concept", "world_reveal")
        self.assertTrue(added["adaptive_follow_up"])
        self.assertEqual(added["next_question"]["id"], added["question"]["id"])
        gg.answer_question(self.root, "session_a", added["question"]["id"], "The streets move at night")
        profile = gg.get_profile(self.root, "my_game")
        self.assertEqual(profile["concept"]["world_reveal"], "The streets move at night")

    def test_finalize_can_require_complete_answers(self):
        gg.start_interview(self.root, "my_game", "session_a")
        result = gg.finalize_profile(self.root, "my_game", allow_unresolved=False)
        self.assertFalse(result["finalized"])
        self.assertEqual(result["reason"], "unresolved_questions")

    def test_duplicate_answer_requires_explicit_revision(self):
        gg.start_interview(self.root, "my_game", "session_a")
        gg.answer_question(self.root, "session_a", "premise", "One")
        with self.assertRaises(ValueError):
            gg.answer_question(self.root, "session_a", "premise", "Two")

    def test_invalid_ids_rejected(self):
        with self.assertRaises(ValueError):
            gg.start_interview(self.root, "../escape")


if __name__ == "__main__":
    unittest.main()
