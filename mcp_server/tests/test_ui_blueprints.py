"""UI blueprints: validation, compilation, role scoping, and safety nets."""
import copy
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ui_fixtures import BUNDLE, Project, assets, ui  # noqa: E402
import tuning


class StarterTests(unittest.TestCase):
    def setUp(self):
        self.p = Project()

    def tearDown(self):
        self.p.cleanup()

    def test_every_starter_document_validates_and_compiles(self):
        result = ui.validate(self.p.root)
        self.assertTrue(result["ok"], json.dumps(result, indent=1)[:1500])
        self.assertEqual(sorted(result["compile"]["compiled"]), ui.list_ids(self.p.root, "screen"))

    def test_committed_manifests_match_a_fresh_compile(self):
        for screen in ui.list_ids(self.p.root, "screen"):
            fresh = ui._canon(ui.compile_screen(self.p.root, screen, write=False))
            committed = (BUNDLE / "content" / "ui" / "compiled" / f"{screen}.json").read_text(encoding="utf-8")
            self.assertEqual(fresh, committed, f"{screen}: run python mcp_server/tools/build_ui_starter.py")

    def test_compile_is_deterministic(self):
        a = ui._canon(ui.compile_screen(self.p.root, "hud", write=False))
        b = ui._canon(ui.compile_screen(self.p.root, "hud", write=False))
        self.assertEqual(a, b)

    def test_instances_get_unique_paths_and_resolved_tokens(self):
        tree = ui.compile_screen(self.p.root, "hud", write=False)["root"]
        paths = []
        def walk(n):
            paths.append(n["path"]); [walk(c) for c in n.get("children", [])]
        walk(tree)
        self.assertEqual(len(paths), len(set(paths)))
        self.assertIn("hud/stack/health/meter", paths)
        quest = tree["children"][0]["children"][1]
        self.assertEqual(quest["style"]["font_size"], 14)

    def test_catalog_lists_what_agents_may_reference(self):
        catalog = ui.get_catalog(self.p.root)
        self.assertIn("progress", catalog["primitives"])
        self.assertIn("player.health.current", catalog["providers"])
        self.assertIn("open_screen", catalog["actions"])
        self.assertEqual(sorted(catalog["role_classes"]), ["art", "coding", "gm"])


class ValidationTests(unittest.TestCase):
    def setUp(self):
        self.p = Project()

    def tearDown(self):
        self.p.cleanup()

    def screen(self, root_node, **extra):
        doc = {"kind": "screen", "id": "t", "version": 1, "theme": "default", "root": root_node}
        doc.update(extra)
        return doc

    def errors(self, doc):
        return ui.validate_screen_doc(doc, ui._Ctx(self.p.root)).errors

    def label(self, **kw):
        node = {"id": "x", "type": "label", "props": {"text_key": "ui.close"}}
        node.update(kw)
        return node

    def has(self, errors, text):
        self.assertTrue(any(text in e for e in errors), f"{text!r} not in {errors}")

    def test_urls_paths_and_data_uris_are_refused_anywhere(self):
        for bad in ("http://evil.example/shrek.gif", "res://art/shrek.gif", "data:image/gif;base64,R0lG", "C:\\a\\b", "../x", "/etc/x", "shrek.gif", "icon.PNG"):
            node = self.label(props={"text_key": "ui.close", "align": bad})
            self.has(self.errors(self.screen(node)), "looks like a file path or URL")

    def test_raw_text_is_not_a_property(self):
        self.has(self.errors(self.screen(self.label(props={"text": "Hello"}))), "not a property")

    def test_style_must_use_tokens_not_raw_values(self):
        self.has(self.errors(self.screen(self.label(style={"color": "#ff0000"}))), "theme token")
        # A bare "ff0000" is a legal token NAME; compile rejects it as an unknown token.
        self.assertEqual(self.errors(self.screen(self.label(style={"color": "ff0000"}))), [])

    def test_unknown_keys_primitives_and_children(self):
        self.has(self.errors(self.screen(self.label(script="x"))), "unknown node keys")
        self.has(self.errors(self.screen({"id": "x", "type": "video"})), "unknown primitive")
        self.has(self.errors(self.screen(self.label(children=[self.label(id="y")]))), "cannot have children")
        self.has(self.errors(self.screen({"id": "x", "type": "label", "widget": "hud_bar"})), "exactly one of")

    def test_bindings_must_exist_and_match_types(self):
        bar = {"id": "p", "type": "progress", "bind": {"value": "quest.title", "max": "player.health.max"}}
        self.has(self.errors(self.screen(bar)), "has type string")
        bar["bind"] = {"value": "no.such.path", "max": "player.health.max"}
        self.has(self.errors(self.screen(bar)), "unknown data provider")
        bar["bind"] = {"value": "player.health.current"}
        self.has(self.errors(self.screen(bar)), "requires bind")

    def test_actions_are_a_closed_catalog(self):
        button = {"id": "b", "type": "button", "props": {"text_key": "ui.close"}}
        for action, text in (({"action": "delete_save"}, "unknown action"),
                             ({"action": "open_screen", "args": {"screen": "nope"}}, "unknown screen"),
                             ({"action": "open_screen", "args": {"screen": "hud", "extra": 1}}, "accepts only"),
                             ({"action": "restore_checkpoint"}, "selected item")):
            self.has(self.errors(self.screen({**button, "on": {"pressed": action}})), text)

    def test_visibility_conditions(self):
        self.has(self.errors(self.screen(self.label(visible_when={"path": "quest.title", "op": "gt", "value": 1}))), "number provider")
        self.has(self.errors(self.screen(self.label(visible_when={"path": "quest.title", "op": "exec"}))), "op in")

    def test_anchors_only_on_screen_root(self):
        child = self.label(layout={"anchors": "center"})
        root = {"id": "r", "type": "vbox", "children": [child]}
        self.has(self.errors(self.screen(root)), "only a screen root may set anchors")

    def test_unknown_widget_param_slot_and_missing_required(self):
        self.has(self.errors(self.screen({"id": "w", "widget": "ghost"})), "unknown widget")
        self.has(self.errors(self.screen({"id": "w", "widget": "hud_bar", "params": {"value_path": "player.health.current", "max_path": "player.health.max", "bogus": 1}})), "no parameter")
        self.has(self.errors(self.screen({"id": "w", "widget": "hud_bar", "params": {"value_path": "player.health.current"}})), "requires parameter")
        self.has(self.errors(self.screen({"id": "w", "widget": "hud_bar", "params": {"value_path": "nope", "max_path": "player.health.max"}})), "unknown data provider")
        self.has(self.errors(self.screen({"id": "w", "widget": "menu_list", "params": {"items_path": "profiles.list", "on_select": "activate_profile"}, "slots": {"nope": []}})), "no slot")

    def test_duplicate_sibling_ids(self):
        root = {"id": "r", "type": "vbox", "children": [self.label(id="a"), self.label(id="a")]}
        self.has(self.errors(self.screen(root)), "duplicate sibling id")

    def test_widget_cycles_are_detected(self):
        a = {"kind": "widget", "id": "wa", "version": 1, "parameters": {}, "root": {"id": "r", "type": "vbox", "children": [{"id": "i", "widget": "wb"}]}}
        b = {"kind": "widget", "id": "wb", "version": 1, "parameters": {}, "root": {"id": "r", "type": "vbox", "children": [{"id": "i", "widget": "wa"}]}}
        (self.p.root / "content/ui/widgets/wb.json").write_text(json.dumps(b))
        ctx = ui._Ctx(self.p.root)
        (self.p.root / "content/ui/widgets/wa.json").write_text(json.dumps(a))
        ctx = ui._Ctx(self.p.root)
        self.has(ui.validate_widget_doc(a, ctx).errors, "cycle")

    def test_parameter_references_only_inside_widgets(self):
        self.has(self.errors(self.screen(self.label(props={"text_key": "$k"}))), "unresolved parameter")

    def test_theme_validation(self):
        theme = ui.load_doc(self.p.root, "theme", "default")
        ctx = ui._Ctx(self.p.root)
        bad = copy.deepcopy(theme)
        bad["colors"]["accent.primary"] = "gold"
        bad["variants"]["button"]["background"] = "missing.token"
        bad["fonts"]["body"] = {"asset": "not an id"}
        errors = ui.validate_theme_doc(bad, ctx).errors
        for text in ("colors.accent.primary", "unknown token", "fonts.body"):
            self.has(errors, text)


class CompileRuleTests(unittest.TestCase):
    def setUp(self):
        self.p = Project()

    def tearDown(self):
        self.p.cleanup()

    def put_screen(self, node, **extra):
        doc = {"kind": "screen", "id": "t", "version": 1, "theme": "default", "root": node}
        doc.update(extra)
        (self.p.root / "content/ui/screens/t.json").write_text(json.dumps(doc))

    def compile_errors(self):
        with self.assertRaises(ui.UIValidationError) as ctx:
            ui.compile_screen(self.p.root, "t", write=False)
        return ctx.exception.errors

    def has(self, errors, text):
        self.assertTrue(any(text in e for e in errors), f"{text!r} not in {errors}")

    def edit_theme(self, fn):
        path = self.p.root / "content/ui/themes/default.json"
        theme = json.loads(path.read_text())
        fn(theme)
        path.write_text(json.dumps(theme))

    def label_screen(self):
        self.put_screen({"id": "r", "type": "vbox", "layout": {"anchors": "center"}, "children": [{"id": "l", "type": "label", "props": {"text_key": "ui.close"}}]})

    def test_low_contrast_text_fails(self):
        self.label_screen()
        self.edit_theme(lambda t: t["colors"].update({"text.primary": "#222a26"}))
        self.has(self.compile_errors(), "contrast")

    def test_large_text_gets_the_lower_contrast_threshold(self):
        self.label_screen()
        self.edit_theme(lambda t: t["colors"].update({"text.primary": "#6b7a70"}))
        self.has(self.compile_errors(), "contrast")  # normal text fails
        self.edit_theme(lambda t: t["numbers"].update({"size.md": 26}))
        ui.compile_screen(self.p.root, "t", write=False)  # 26px text passes at 3:1

    def test_small_fonts_fail_theme_minimum(self):
        self.label_screen()
        self.edit_theme(lambda t: t["numbers"].update({"size.md": 10}))
        self.has(self.compile_errors(), "below the theme minimum")

    def test_unknown_tokens_and_variants_fail(self):
        self.put_screen({"id": "r", "type": "label", "props": {"text_key": "ui.close"}, "style": {"color": "no.such.token", "variant": "ghost"}})
        errors = self.compile_errors()
        self.has(errors, "unknown colour token")
        self.has(errors, "unknown variant")

    def test_text_placeholders_must_match_binds(self):
        self.put_screen({"id": "r", "type": "label", "props": {"text_key": "ui.quest"}, "bind": {"title": "quest.title"}})
        self.has(self.compile_errors(), "not bound")
        self.put_screen({"id": "r", "type": "label", "props": {"text_key": "ui.close"}, "bind": {"title": "quest.title"}})
        self.has(self.compile_errors(), "not used in the text")

    def test_interactive_screens_need_initial_focus(self):
        self.put_screen({"id": "r", "type": "button", "props": {"text_key": "ui.close"}})
        self.has(self.compile_errors(), "needs initial_focus")
        self.put_screen({"id": "r", "type": "button", "props": {"text_key": "ui.close"}}, initial_focus="r/nowhere")
        self.has(self.compile_errors(), "initial_focus")

    def test_widget_parameter_substitution_is_typed(self):
        self.put_screen({"id": "r", "widget": "hud_bar", "params": {"value_path": "quest.title", "max_path": "player.health.max"}})
        self.has(self.compile_errors(), "has type string")  # progress needs a number provider

    def test_assets_must_be_approved_right_kind_and_on_style(self):
        self.p.register()
        node = {"id": "r", "type": "button", "props": {"text_key": "ui.close", "icon": "ui.icon.test"}}
        self.put_screen(node, initial_focus="r")
        self.has(self.compile_errors(), "pending, not approved")
        self.p.approve()
        ui.compile_screen(self.p.root, "t", write=False)
        node["props"] = {"text_key": "ui.close", "icon": "ui.icon.save"}
        self.put_screen(node, initial_focus="r")
        ui.compile_screen(self.p.root, "t", write=False)

    def test_wrong_slot_kind_is_refused(self):
        self.p.register(asset_id="ui.image.test", kind="image", name="img.png", data=__import__("ui_fixtures").png(seed=4))
        self.p.approve("ui.image.test")
        self.put_screen({"id": "r", "type": "button", "props": {"text_key": "ui.close", "icon": "ui.image.test"}}, initial_focus="r")
        self.has(self.compile_errors(), "this slot accepts")

    def test_theme_style_policy_rejects_off_style_assets(self):
        self.p.register(style_tags=["photoreal"])
        self.p.approve()
        self.put_screen({"id": "r", "type": "button", "props": {"text_key": "ui.close", "icon": "ui.icon.test"}}, initial_focus="r")
        self.has(self.compile_errors(), "theme requires one of")

    def test_revoked_asset_stops_screens_compiling(self):
        ui.compile_screen(self.p.root, "checkpoint_menu", write=False)
        assets.revoke_asset(self.p.root, "ui.icon.save", "rights", reviewed_by_gm=True)
        with self.assertRaises(ui.UIValidationError):
            ui.compile_screen(self.p.root, "checkpoint_menu", write=False)

    def test_tampered_starter_asset_stops_compile(self):
        (self.p.root / "assets/ui/ui.icon.save.png").write_bytes(__import__("ui_fixtures").png(seed=77))
        with self.assertRaises(ui.UIValidationError):
            ui.compile_screen(self.p.root, "checkpoint_menu", write=False)

    def test_asset_budget(self):
        children = []
        for i in range(tuning.current("ui.blueprint_max_assets") + 1):
            aid = f"ui.icon.n{i}"
            self.p.register(asset_id=aid, name=f"n{i}.png", data=__import__("ui_fixtures").png(seed=i + 100))
            self.p.approve(aid)
            children.append({"id": f"b{i}", "type": "button", "props": {"text_key": "ui.close", "icon": aid}})
        self.put_screen({"id": "r", "type": "vbox", "children": children}, initial_focus="r/b0")
        self.has(self.compile_errors(), "limit is")


class RoleTests(unittest.TestCase):
    def setUp(self):
        self.p = Project()

    def tearDown(self):
        self.p.cleanup()

    def test_art_can_restyle_but_not_rewire(self):
        out = ui.update_doc(self.p.root, "theme", "default", {"colors": {"accent.primary": "#e0b050"}}, "art")
        self.assertEqual(out["changed_classes"], ["style"])
        with self.assertRaises(PermissionError):
            ui.update_doc(self.p.root, "screen", "hud", {"root": {"children": [{"id": "stack", "children": [{"id": "quest", "bind": {"title": "quest.progress"}}]}]}}, "art")

    def test_art_cannot_loosen_the_media_policy(self):
        with self.assertRaises(PermissionError):
            ui.update_doc(self.p.root, "theme", "default", {"media_policy": {"style_tags": []}}, "art")
        with self.assertRaises(PermissionError):
            ui.update_doc(self.p.root, "theme", "default", {"media_policy": None}, "gm")
        ui.update_doc(self.p.root, "theme", "default", {"media_policy": {"style_tags": ["placeholder", "grim"]}}, "coding")

    def test_gm_can_recompose_but_not_style(self):
        patch = {"root": {"children": [{"id": "stack", "children": [{"id": "quest", "layout": {"min_size": [200, 20]}}]}]}}
        patch["root"]["children"] = [{"id": "stack", "props": {"separation": 10}}]
        self.assertEqual(ui.update_doc(self.p.root, "screen", "hud", {"root": {"props": {"margin": 20}}}, "gm")["changed_classes"], ["layout"])
        with self.assertRaises(PermissionError):
            ui.update_doc(self.p.root, "theme", "default", {"colors": {"accent.primary": "#ffffff"}}, "gm")

    def test_gm_cannot_restyle_a_node(self):
        doc = ui.load_doc(self.p.root, "screen", "hud")
        doc["root"]["children"][0]["children"][1]["style"] = {"variant": "title"}
        with self.assertRaises(PermissionError) as raised:
            ui.create_doc(self.p.root, "screen", "hud", doc, "gm", overwrite=True)
        self.assertIn("style", str(raised.exception))

    def test_art_cannot_swap_widgets_or_media_props_it_does_not_own(self):
        doc = ui.load_doc(self.p.root, "screen", "checkpoint_menu")
        doc["root"]["params"]["on_select"] = "activate_profile"
        with self.assertRaises(PermissionError):
            ui.create_doc(self.p.root, "screen", "checkpoint_menu", doc, "art", overwrite=True)

    def test_gm_creates_a_screen_from_existing_widgets(self):
        doc = {"theme": "default", "layer": 20, "root": {"id": "s", "widget": "hud_bar", "layout": {"anchors": "top_right"},
               "params": {"value_path": "player.health.current", "max_path": "player.health.max"}}}
        out = ui.create_doc(self.p.root, "screen", "mini_hud", doc, "gm")
        self.assertTrue(out["compile"]["ok"], out)
        self.assertEqual(out["version"], 1)

    def test_gm_cannot_invent_style_inside_a_new_widget(self):
        widget = {"parameters": {}, "root": {"id": "r", "type": "label", "props": {"text_key": "ui.close"}, "style": {"variant": "title"}}}
        with self.assertRaises(PermissionError):
            ui.create_doc(self.p.root, "widget", "fancy", widget, "gm")
        self.assertFalse((self.p.root / "content/ui/widgets/fancy.json").exists())

    def test_unclassified_fields_are_coding_only(self):
        classes = ui.node_classes({"id": "a", "type": "label"}, {"id": "a", "type": "label", "mystery": 1}, ui._Ctx(self.p.root).prims)
        self.assertEqual(classes, {"unclassified"})
        self.assertTrue("unclassified" not in ui.ROLE_CLASSES["art"] | ui.ROLE_CLASSES["gm"])

    def test_unknown_role_refused(self):
        with self.assertRaises(ValueError):
            ui.update_doc(self.p.root, "theme", "default", {}, "intern")

    def test_updates_bump_version_and_validate(self):
        out = ui.update_doc(self.p.root, "theme", "default", {"colors": {"accent.primary": "#e0b050"}}, "art")
        self.assertEqual(out["version"], 2)
        with self.assertRaises(ui.UIValidationError):
            ui.update_doc(self.p.root, "theme", "default", {"colors": {"accent.primary": "gold"}}, "art")
        self.assertEqual(ui.load_doc(self.p.root, "theme", "default")["version"], 2)

    def test_change_that_breaks_a_working_screen_is_rolled_back(self):
        before = (self.p.root / "content/ui/themes/default.json").read_text()
        with self.assertRaises(ui.UIValidationError) as raised:
            ui.update_doc(self.p.root, "theme", "default", {"colors": {"text.primary": "#222a26"}}, "art")
        self.assertIn("would break screen", str(raised.exception))
        self.assertEqual((self.p.root / "content/ui/themes/default.json").read_text(), before)

    def test_widget_change_that_breaks_screens_is_rolled_back(self):
        before = (self.p.root / "content/ui/widgets/hud_bar.json").read_text()
        with self.assertRaises(ui.UIValidationError):
            ui.update_doc(self.p.root, "widget", "hud_bar", {"parameters": {"max_path": None}}, "coding")
        self.assertEqual((self.p.root / "content/ui/widgets/hud_bar.json").read_text(), before)

    def test_merge_patch_semantics(self):
        self.assertEqual(ui.merge_patch({"a": {"b": 1, "c": 2}, "d": [1]}, {"a": {"b": None, "e": 3}, "d": [2]}), {"a": {"c": 2, "e": 3}, "d": [2]})

    def test_ids_cannot_traverse(self):
        for bad in ("../x", "A", "a b", ""):
            with self.assertRaises(ValueError):
                ui.load_doc(self.p.root, "theme", bad)


class ContrastMathTests(unittest.TestCase):
    def test_known_ratios(self):
        self.assertAlmostEqual(ui.contrast_ratio("#000000", "#ffffff"), 21.0, places=1)
        self.assertAlmostEqual(ui.contrast_ratio("#777777", "#ffffff"), 4.48, places=1)
        self.assertAlmostEqual(ui.contrast_ratio("#ffffff", "#ffffff"), 1.0, places=2)


if __name__ == "__main__":
    unittest.main()
