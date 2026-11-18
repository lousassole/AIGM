import copy
import json
import shutil
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import appearance as ap
import casting
import characters as ch
import dice
from ui_fixtures import BUNDLE, Project


class AppearanceTests(unittest.TestCase):
    def setUp(self):
        self.project = Project()
        self.root = self.project.root
        for sub in ("appearance", "characters", "blueprints", "roles", "lore", "schedules", "rules"):
            shutil.copytree(BUNDLE / "content" / sub, self.root / "content" / sub)
        shutil.copytree(BUNDLE / "component_schemas", self.root / "component_schemas")
        self.cat = ap.get_catalog(self.root)

    def tearDown(self):
        self.project.cleanup()

    # ------------------------------------------------------------ the pool and looks

    def test_bundled_pool_is_valid(self):
        self.assertEqual(ap.validate_catalog(self.root, self.cat), [])
        for slot in self.cat["slots"]:
            self.assertTrue(ap.usable_parts(self.cat, slot["id"]), slot["id"])
        for m in self.cat["morphs"]:
            self.assertTrue(m["blend_shape"])  # every proportion names what a 3D mesh would drive
        summary = ap.summary(self.root)
        self.assertEqual([s["id"] for s in summary["slots"]], [s["id"] for s in self.cat["slots"]])
        self.assertTrue(summary["channels"]["primary"]["free"])
        self.assertFalse(summary["channels"]["skin"]["free"])

    def test_random_looks_are_valid_and_reproducible(self):
        for seed in range(200):
            look = ap.random_spec(self.cat, dice.rng_for(seed, "t"))
            self.assertEqual(ap.validate_spec(self.cat, look), [], seed)
            self.assertEqual(ap.normalize(self.cat, look), look)
        self.assertEqual(ap.random_spec(self.cat, dice.rng_for(5, "t")), ap.random_spec(self.cat, dice.rng_for(5, "t")))

    def test_look_validation(self):
        good = self.cat["presets"]["wanderer"]

        def problems(change):
            look = copy.deepcopy(good)
            change(look)
            return " ".join(ap.validate_spec(self.cat, look))
        self.assertEqual(ap.validate_spec(self.cat, good), [])
        self.assertIn("not an approved part", problems(lambda l: l["parts"].update(hair="hair_dragon")))
        self.assertIn("not an approved part", problems(lambda l: l["parts"].update(hair="torso_tunic")))  # wrong slot
        self.assertIn("a part is required", problems(lambda l: l["parts"].pop("eyes")))
        self.assertIn("unknown slot", problems(lambda l: l["parts"].update(tail="hair_wild")))
        self.assertIn("not in the palette", problems(lambda l: l["colors"].update(skin="#00ff00")))  # skin is not a free channel
        self.assertIn("not in the palette", problems(lambda l: l["colors"].update(primary="chartreuse")))
        self.assertEqual(problems(lambda l: l["colors"].update(primary="#12ab9f")), "")  # clothing accepts any color
        self.assertIn("is missing", problems(lambda l: l["colors"].pop("eyes")))
        self.assertIn("morph height must be", problems(lambda l: l["morphs"].update(height=3.0)))
        self.assertIn("unknown morph", problems(lambda l: l["morphs"].update(wingspan=1.0)))
        self.assertTrue(ap.validate_spec(self.cat, "tall"))

    def test_generated_characters_look_like_their_description(self):
        t = ch.get_template(self.root, "fantasy_town_guard")
        seen_marks = 0
        for seed in range(120):
            npc = ch.generate_npc(self.root, t, seed)
            traits, look = npc["detail"]["appearance"], npc["appearance"]
            self.assertEqual(ap.validate_spec(self.cat, look), [], seed)
            self.assertEqual((look["colors"]["skin"], look["colors"]["hair"], look["colors"]["eyes"]), (traits["skin"], traits["hair_color"], traits["eyes"]))
            self.assertEqual(look["morphs"]["height"], self.cat["trait_morphs"]["height"][traits["height"]])
            self.assertEqual(look["morphs"]["build"], self.cat["trait_morphs"]["build"][traits["build"]])
            self.assertIn(traits["build"], self.cat["parts"][look["parts"]["body"]]["matches"]["build"])
            if traits["hair"] == "shaved":
                self.assertNotIn("hair", look["parts"])
                self.assertIn("a shaved head", npc["appearance_text"])
            else:
                self.assertIn(traits["hair"], self.cat["parts"][look["parts"]["hair"]]["matches"]["hair"])
            for pid in look["parts"].values():
                marks = self.cat["parts"][pid].get("matches", {}).get("marks")
                if marks:
                    seen_marks += 1
                    self.assertIn(traits["marks"], marks)  # a scar or gold tooth shows only when described
            self.assertIn(f"{traits['skin']} skin", npc["appearance_text"])
        self.assertGreater(seen_marks, 0)
        again = ch.generate_npc(self.root, t, 7)
        self.assertEqual(again["appearance"], ch.generate_npc(self.root, t, 7)["appearance"])
        # Looks draw from their own stream: the rolls are what they were without the appearance pool.
        (self.root / "content" / "appearance" / "catalog.json").rename(self.root / "content" / "appearance" / "off.json")
        bare = ch.generate_npc(self.root, t, 7)
        self.assertNotIn("appearance", bare)
        self.assertEqual({k: again[k] for k in ("attributes", "skills", "name", "detail")}, {k: bare[k] for k in ("attributes", "skills", "name", "detail")})

    def test_describe(self):
        text = ap.describe(self.cat, self.cat["presets"]["watch_guard"])
        for part in ("tall, stocky build", "tan skin", "close-cropped hair (dark brown)", "narrow brown eyes", "a steel helm",
                     "wears a watch tabard over mail and trousers in navy and ochre"):
            self.assertIn(part, text)
        custom = copy.deepcopy(self.cat["presets"]["wanderer"])
        custom["colors"].update(primary="#12ab9f", secondary="#12ab9f")
        self.assertIn("in custom-dyed", ap.describe(self.cat, custom))

    # ------------------------------------------------------------ tags

    def test_tag_filters_narrow_the_pool(self):
        fantasy, street = {"allow": ["fantasy"], "block": []}, {"allow": ["street"]}
        self.assertTrue(all(set(p.get("tags", [])) <= set(self.cat["tags"]) for p in self.cat["parts"].values()))
        tops = ap.usable_parts(self.cat, "torso", fantasy)
        self.assertIn("torso_tabard", tops)
        self.assertIn("torso_patched", tops)  # untagged parts fit everywhere
        self.assertNotIn("torso_jacket", tops)
        self.assertEqual(ap.usable_parts(self.cat, "torso", {}), ap.usable_parts(self.cat, "torso"))
        self.assertNotIn("torso_robe", ap.usable_parts(self.cat, "torso", {"block": ["gothic"]}))  # block beats allow
        self.assertNotIn("torso_robe", ap.usable_parts(self.cat, "torso", {"allow": ["fantasy"], "block": ["gothic"]}))
        guard, fixer = self.cat["presets"]["watch_guard"], self.cat["presets"]["street_fixer"]
        self.assertEqual(ap.validate_spec(self.cat, guard, fantasy), [])
        self.assertIn("does not fit the tag filter", " ".join(ap.validate_spec(self.cat, guard, street)))
        self.assertEqual(ap.validate_spec(self.cat, fixer), [])
        for seed in range(40):
            look = ap.random_spec(self.cat, dice.rng_for(seed, "t"), street)
            self.assertEqual(ap.validate_spec(self.cat, look, street), [])
        self.assertEqual(ap.summary(self.root, street)["presets"], ["street_fixer"])
        self.assertEqual(len(ap.summary(self.root)["presets"]), 4)
        self.assertEqual(ap.validate_filter(self.cat, fantasy), [])
        self.assertIn("unknown tag", " ".join(ap.validate_filter(self.cat, {"allow": ["steampunk"]})))
        self.assertIn("both", " ".join(ap.validate_filter(self.cat, {"allow": ["street"], "block": ["street"]})))
        self.assertTrue(ap.validate_filter(self.cat, ["street"]))
        part = {"slot": "accessory", "name": "T", "draw": [{"shape": "circle", "at": [0, 0], "r": 2, "color": "#ffffff"}]}
        self.assertEqual(ap.validate_part(self.root, self.cat, "acc_t", {**part, "tags": ["street", "gothic"]}), [])
        self.assertIn("unknown tag", " ".join(ap.validate_part(self.root, self.cat, "acc_t", {**part, "tags": ["steampunk"]})))
        self.assertIn("tags must be", " ".join(ap.validate_part(self.root, self.cat, "acc_t", {**part, "tags": "street"})))
        ap.save_part(self.root, "acc_t", {**part, "tags": ["street"]}, "agent")  # tags survive a proposal
        self.assertEqual(ap.get_catalog(self.root)["parts"]["acc_t"]["tags"], ["street"])
        with self.assertRaises(PermissionError):
            ap.set_tag(self.root, "noble", "Courts and titles.", "director")
        self.assertIn("noble", ap.set_tag(self.root, "noble", "Courts and titles.", "gm")["tags"])
        self.assertEqual(ap.validate_part(self.root, ap.get_catalog(self.root), "acc_t", {**part, "tags": ["noble"]}), [])
        self.assertNotIn("noble", ap.set_tag(self.root, "noble", "", "gm", remove=True)["tags"])
        with self.assertRaises(ap.AppearanceError):
            ap.set_tag(self.root, "street", "", "gm", remove=True)  # parts still carry it
        cat = copy.deepcopy(self.cat)
        cat["parts"]["mouth_neutral"]["tags"] = ["street"]
        for pid in ("mouth_smile", "mouth_frown", "mouth_gold_tooth"):
            cat["parts"][pid]["tags"] = ["street"]
        self.assertIn("required slot mouth", " ".join(ap.validate_filter(cat, fantasy)))

    def test_templates_and_campaigns_filter_by_tag(self):
        for tid, tag in (("fantasy_town_guard", "fantasy"), ("nocturne_courtier", "gothic"), ("street_fixer", "street")):
            t = ch.get_template(self.root, tid)
            self.assertEqual(ch.validate_template(self.root, t), [])
            for seed in range(25):  # a template's characters wear only what fits its tags
                self.assertEqual(ap.validate_spec(self.cat, ch.generate_npc(self.root, t, seed)["appearance"], {"allow": [tag]}), [], (tid, seed))
        t = ch.get_template(self.root, "street_fixer")
        self.assertIn("appearance_tags: unknown tag", " ".join(ch.validate_template(self.root, {**t, "appearance_tags": {"allow": ["steampunk"]}})))
        bare = {k: v for k, v in t.items() if k != "appearance_tags"}  # no tags of its own: the campaign's apply
        for seed in range(25):
            self.assertEqual(ap.validate_spec(self.cat, ch.generate_npc(self.root, bare, seed, None, {"allow": ["gothic"]})["appearance"], {"allow": ["gothic"]}), [])

        self.assertEqual(ap.campaign_tags(self.root, "camp_a"), {})
        with self.assertRaises(PermissionError):
            ap.set_campaign_tags(self.root, "camp_a", ["fantasy"], [], "director")
        with self.assertRaises(ap.AppearanceError):
            ap.set_campaign_tags(self.root, "camp_a", ["steampunk"], [], "gm")
        self.assertEqual(ap.set_campaign_tags(self.root, "camp_a", ["fantasy"], ["gothic"], "gm")["tags"], {"allow": ["fantasy"], "block": ["gothic"]})
        self.assertEqual(ap.campaign_tags(self.root, "camp_b"), {})

        spec = copy.deepcopy(self.cat["presets"]["street_fixer"])
        ch.save_look(self.root, {"look_id": "chrome", "name": "Chrome", "spec": spec, "note": ""}, "director")
        ch.submit(self.root, "looks", "chrome", "director")
        with self.assertRaises(ch.CharacterError) as refused:  # a street look does not join a fantasy campaign
            ch.decide(self.root, "looks", "chrome", "approve", "gm", "camp_a")
        self.assertIn("does not fit the tag filter", str(refused.exception))
        ch.decide(self.root, "looks", "chrome", "approve", "gm", "camp_b")
        ch.decide(self.root, "looks", "chrome", "promote", "gm", "camp_b")  # the global pool has no filter
        ch.decide(self.root, "templates", "fantasy_town_guard", "approve", "gm", "camp_a")
        with self.assertRaises(ch.CharacterError):  # global, yet still outside this campaign's tags
            ch.generate(self.root, "fantasy_town_guard", 1, campaign="camp_a", role="gm", look_id="chrome")
        ap.set_campaign_tags(self.root, "camp_a", [], [], "gm")  # two empty lists remove the filter
        self.assertEqual(ap.campaign_tags(self.root, "camp_a"), {})
        ch.generate(self.root, "fantasy_town_guard", 1, campaign="camp_a", role="gm", look_id="chrome")

    def test_player_offers_obey_the_campaign_tags(self):
        inbox = self.root / "content" / "appearance" / "inbox"
        inbox.mkdir(parents=True)
        camp = ch.campaign_id(self.root)
        ap.set_campaign_tags(self.root, camp, ["fantasy"], [], "gm")
        (inbox / "look_1.json").write_text(json.dumps({"name": "Guard", "spec": self.cat["presets"]["watch_guard"]}))
        (inbox / "look_2.json").write_text(json.dumps({"name": "Fixer", "spec": self.cat["presets"]["street_fixer"]}))
        result = ap.collect_submissions(self.root)
        self.assertEqual(len(result["accepted"]), 1)
        self.assertIn("does not fit the tag filter", json.dumps(result["rejected"]))

    # ------------------------------------------------------------ parts: propose, review

    def test_parts_are_proposed_then_approved(self):
        part = {"slot": "headwear", "name": "Feathered cap", "describe": "a feathered cap",
                "draw": [{"shape": "arc", "at": [0, -14], "r": 9, "from": 180, "to": 360, "width": 3, "channel": "primary"},
                         {"shape": "line", "from": [6, -20], "to": [11, -27], "width": 1.2, "color": "#e8e4da"}]}
        with self.assertRaises(PermissionError):
            ap.save_part(self.root, "head_feather_cap", part, "player")
        self.assertEqual(ap.save_part(self.root, "head_feather_cap", part, "agent")["status"], "submitted")
        cat = ap.get_catalog(self.root)
        self.assertNotIn("head_feather_cap", ap.usable_parts(cat, "headwear"))
        self.assertIn("head_feather_cap", ap.summary(self.root)["waiting_for_review"])
        look = copy.deepcopy(cat["presets"]["wanderer"])
        look["parts"]["headwear"] = "head_feather_cap"
        self.assertTrue(ap.validate_spec(cat, look))
        with self.assertRaises(PermissionError):
            ap.decide_part(self.root, "head_feather_cap", "approve", "director")
        ap.decide_part(self.root, "head_feather_cap", "approve", "gm")
        cat = ap.get_catalog(self.root)
        self.assertEqual(ap.validate_spec(cat, look), [])
        self.assertIn("a feathered cap", ap.describe(cat, look))
        ap.save_part(self.root, "head_feather_cap", {**part, "name": "Plumed cap"}, "art")  # an edit needs approval again
        self.assertTrue(ap.validate_spec(ap.get_catalog(self.root), look))
        ap.decide_part(self.root, "head_feather_cap", "remove", "gm")
        self.assertNotIn("head_feather_cap", ap.get_catalog(self.root)["parts"])
        for body in ("body_slim", "body_average"):
            ap.decide_part(self.root, body, "reject", "gm")
        with self.assertRaises(ap.AppearanceError):
            ap.decide_part(self.root, "body_broad", "remove", "gm")  # a required slot keeps at least one part

    def test_bad_parts_are_refused(self):
        def problems(**change):
            part = {"slot": "accessory", "name": "Test", "draw": [{"shape": "circle", "at": [0, 0], "r": 2, "color": "#ffffff"}], **change}
            return " ".join(ap.validate_part(self.root, self.cat, "acc_test", part))
        self.assertEqual(problems(), "")
        self.assertIn("slot must be", problems(slot="wings"))
        self.assertIn("bad coordinates", problems(draw=[{"shape": "circle", "at": [0, 900], "r": 2, "color": "#ffffff"}]))
        self.assertIn("bad coordinates", problems(draw=[{"shape": "polygon", "points": [[0, 0], [1, 1]], "color": "#ffffff"}]))
        self.assertIn("unknown channel", problems(draw=[{"shape": "circle", "at": [0, 0], "r": 2, "channel": "aura"}]))
        self.assertIn("needs a channel or a color", problems(draw=[{"shape": "circle", "at": [0, 0], "r": 2}]))
        self.assertIn("color must be #rrggbb", problems(draw=[{"shape": "circle", "at": [0, 0], "r": 2, "color": "red"}]))
        self.assertIn("shape must be", problems(draw=[{"shape": "script", "code": "OS.execute()"}]))
        self.assertIn("draw must list", problems(draw=[{"shape": "circle", "at": [0, 0], "r": 1, "color": "#ffffff"}] * 41))
        self.assertIn("lowercase", " ".join(ap.validate_part(self.root, self.cat, "../x", {})))

    def test_pre_drawn_art_must_be_an_approved_asset(self):
        face = {"slot": "eyes", "name": "Painted eyes", "draw": [{"texture": "ui.image.face_eyes", "rect": [-6, -16, 12, 6]}]}
        self.assertIn("Unknown asset", " ".join(ap.validate_part(self.root, self.cat, "eyes_painted", face)))
        self.project.register("ui.image.face_eyes", kind="image", name="eyes.png")
        self.assertIn("not approved", " ".join(ap.validate_part(self.root, self.cat, "eyes_painted", face)))
        self.project.approve("ui.image.face_eyes")
        self.assertEqual(ap.validate_part(self.root, self.cat, "eyes_painted", face), [])
        self.assertIn("rect", " ".join(ap.validate_part(self.root, self.cat, "eyes_painted", {**face, "draw": [{"texture": "ui.image.face_eyes"}]})))
        ap.save_part(self.root, "eyes_painted", face, "art")
        ap.decide_part(self.root, "eyes_painted", "approve", "gm")
        self.assertIn("eyes_painted", ap.usable_parts(ap.get_catalog(self.root), "eyes"))

    # ------------------------------------------------------------ saved looks and the player's offers

    def _look(self, look_id="scarred_veteran"):
        spec = copy.deepcopy(self.cat["presets"]["watch_guard"])
        spec["parts"]["accessory"] = "acc_scar"
        return {"look_id": look_id, "name": "Scarred veteran", "spec": spec, "note": "For the gate captain."}

    def test_looks_are_reviewed_per_campaign_and_used_in_generation(self):
        with self.assertRaises(PermissionError):
            ch.save_look(self.root, self._look(), "player")
        ch.save_look(self.root, self._look(), "director")
        ch.submit(self.root, "looks", "scarred_veteran", "director")
        self.assertEqual(ch.looks(self.root, "camp_a"), [])
        waiting = ch.looks(self.root, "camp_a", include_waiting=True)
        self.assertEqual((waiting[0]["status"], waiting[0]["approved_here"]), ("submitted", False))
        ch.decide(self.root, "templates", "fantasy_town_guard", "approve", "gm", "camp_a")
        with self.assertRaises(ch.CharacterError):
            ch.generate(self.root, "fantasy_town_guard", 1, campaign="camp_a", role="gm", look_id="scarred_veteran")
        with self.assertRaises(PermissionError):
            ch.decide(self.root, "looks", "scarred_veteran", "approve", "director", "camp_a")
        ch.decide(self.root, "looks", "scarred_veteran", "approve", "gm", "camp_a")
        self.assertEqual([l["look_id"] for l in ch.looks(self.root, "camp_a")], ["scarred_veteran"])
        self.assertEqual(ch.looks(self.root, "camp_b"), [])
        self.assertIn("a scar across one cheek", ch.looks(self.root, "camp_a")[0]["describe"])
        npc_id = ch.generate(self.root, "fantasy_town_guard", 1, seed=4, campaign="camp_a", role="gm", look_id="scarred_veteran")["characters"][0]["npc_id"]
        npc = ch.get_npc(self.root, npc_id)
        self.assertEqual(npc["appearance"]["parts"]["accessory"], "acc_scar")
        self.assertIn("a scar across one cheek", npc["appearance_text"])
        self.assertEqual(ch.validate_npc(self.root, npc), [])
        ap.decide_part(self.root, "acc_scar", "reject", "gm")  # the pool changed under it
        self.assertIn("appearance:", " ".join(ch.validate_npc(self.root, npc)))
        self.assertIn("no longer approved", ch.looks(self.root, "camp_a")[0]["describe"])
        edited = self._look()
        edited["spec"]["parts"].pop("accessory")
        ch.save_look(self.root, edited, "agent", overwrite=True)  # an edit needs approval again
        self.assertEqual(ch.looks(self.root, "camp_a"), [])

    def test_players_offer_looks_through_the_inbox(self):
        inbox = self.root / "content" / "appearance" / "inbox"
        inbox.mkdir()
        good = {"name": "  Captain\tNova\x07  ", "spec": self.cat["presets"]["wanderer"], "note": "My hero.", "profile": "save_1"}
        (inbox / "look_001.json").write_text(json.dumps(good))
        (inbox / "look_002.json").write_text(json.dumps(good))
        (inbox / "look_003.json").write_text(json.dumps({"name": "Cheater", "spec": {**self.cat["presets"]["wanderer"], "morphs": {"height": 9}}}))
        (inbox / "look_004.json").write_text("{not json")
        (inbox / "look_005.json").write_text(json.dumps({"name": "Big", "spec": {}, "note": "x" * 30000}))
        (inbox / "look_006.json").write_text(json.dumps(["not", "an", "object"]))
        (inbox / "notes.txt").write_text("ignored")
        out = ap.collect_submissions(self.root)
        self.assertEqual([a["look_id"] for a in out["accepted"]], ["player_captain_nova", "player_captain_nova_2"])
        self.assertEqual([r["file"] for r in out["rejected"]], ["look_003.json", "look_004.json", "look_005.json", "look_006.json"])
        self.assertIn("morph height", " ".join(out["rejected"][0]["problems"]))
        self.assertEqual(sorted(p.name for p in inbox.iterdir()), ["notes.txt"])
        look = ch.get_look(self.root, "player_captain_nova")
        self.assertEqual((look["name"], look["author"], look["status"], look["submitted_by"]), ("Captain Nova", "player", "submitted", "save_1"))
        self.assertEqual(ch.looks(self.root, "camp_a"), [])  # offered, not yet in any pool
        ch.decide(self.root, "looks", "player_captain_nova", "approve", "gm", "camp_a")
        self.assertEqual([l["look_id"] for l in ch.looks(self.root, "camp_a")], ["player_captain_nova"])
        self.assertEqual(ap.collect_submissions(self.root), {"accepted": [], "rejected": []})

    # ------------------------------------------------------------ cast characters

    def test_cast_characters_carry_their_look_and_curators_can_change_it(self):
        ch.decide(self.root, "templates", "fantasy_town_guard", "approve", "gm", "camp_a")
        npc_id = ch.generate(self.root, "fantasy_town_guard", 1, seed=3, campaign="camp_a", role="gm")["characters"][0]["npc_id"]
        ch.decide(self.root, "npcs", npc_id, "approve", "gm", "camp_a")
        casting.cast_npc(self.root, npc_id, "town_guard_1", "camp_a", position=[100, 200], spawn=True)
        import agent_runtime as rt
        cmds = json.loads(next((rt.bridge(self.root) / "outbox").glob("cmd_*.json")).read_text())["commands"]
        spawn = next(c for c in cmds if c["kind"] == "gm_spawn")
        sheet = ch.load_living(self.root, npc_id)
        self.assertEqual(spawn["components"]["appearance"], {"spec": sheet["appearance"]})
        self.assertIn(f"Looks: {sheet['appearance_text']}", ch.brief(sheet))
        for role in ("agent", "art"):
            with self.assertRaises(PermissionError):
                ch.set_appearance(self.root, npc_id, role, self.cat["presets"]["wanderer"])
        with self.assertRaises(ch.CharacterError):
            ch.set_appearance(self.root, npc_id, "gm", {"parts": {}, "colors": {}, "morphs": {}})
        out = ch.set_appearance(self.root, npc_id, "director", self.cat["presets"]["night_courtier"])
        self.assertIn("an embroidered coat", out["appearance_text"])
        self.assertIn("an embroidered coat", ch.brief(ch.load_living(self.root, npc_id)))
        with self.assertRaises(ch.CharacterError):
            ch.set_appearance(self.root, npc_id, "gm", look_id="nope")


if __name__ == "__main__":
    unittest.main()
