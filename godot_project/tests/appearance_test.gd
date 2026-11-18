extends Node
## Headless test: the appearance pool, avatars, the appearance component, the player's character, and
## the character creator screen.
## Run: godot --headless --path godot_project res://tests/appearance_test.tscn

const ROOT := "user://appearance_test"
var failures: Array[String] = []
var _event := ""
var _info: Dictionary = {}
var _changed: Array = []
var _finished := false

func _check(condition: bool, label: String) -> void:
    if condition:
        print("PASS  %s" % label)
    else:
        print("FAIL  %s" % label)
        failures.append(label)

func _checkpoint() -> String:
    _event = ""
    GMCheckpoints.request_checkpoint("pc", "looks", false, "looks")
    var start := Time.get_ticks_msec()
    while _event.is_empty() and Time.get_ticks_msec() - start < 8000:
        await get_tree().process_frame
    return _event

func _ready() -> void:
    GMFileUtil.remove_dir_recursive(ROOT)  # an interrupted run leaves its inbox behind
    GMCheckpoints.file_dirs = ["user://appearance_test_files/agents", "user://appearance_test_files/director_memory"]
    GMCheckpoints.checkpoint_completed.connect(func(i: Dictionary) -> void: _event = "completed"; _info = i)
    GMCheckpoints.checkpoint_failed.connect(func(r: String) -> void: _event = "failed"; _info = {"reason": r})
    GMAppearance.player_character_changed.connect(func(c: Dictionary) -> void: _changed.append(c))
    var pid := "t_looks_%d" % (Time.get_ticks_usec() % 1000000)
    GMProfiles.create_profile(pid, "Looks Test")
    GMProfiles.set_active(pid)
    await _run()
    _check(_finished, "the test ran to the end")
    GMUI.close_all()
    GMAppearance.inbox_path = "res://content/appearance/inbox"
    GMAppearance.campaigns_path = "res://content/appearance/campaigns.json"
    GMProfiles.delete_profile(pid, true)
    GMFileUtil.remove_dir_recursive(ROOT)
    GMFileUtil.remove_dir_recursive("user://appearance_test_files")
    print("---")
    print("%d failure(s)" % failures.size())
    get_tree().quit(1 if not failures.is_empty() else 0)

func _texts(items: Variant) -> Array:
    return (items as Array).map(func(i: Dictionary) -> String: return str(i.text))

func _run() -> void:
    var looks := GMAppearance
    # ---- the pool
    _check(not looks.catalog.is_empty() and looks.usable_parts("hair").size() >= 5, "the pool loads with approved parts")
    var base: Dictionary = looks.default_spec()
    _check(looks.validate(base).is_empty() and base.parts.has("body") and base.parts.has("eyes"), "the default look is valid")
    var rng := RandomNumberGenerator.new()
    rng.seed = 11
    var all_valid := true
    for i in 100:
        var r: Dictionary = looks.random_spec(rng)
        all_valid = all_valid and looks.validate(r).is_empty() and looks.normalize(r) == r
    _check(all_valid, "100 random looks are valid")
    var bad := base.duplicate(true)
    bad.parts["hair"] = "hair_dragon"
    _check(not looks.validate(bad).is_empty(), "an unknown part is refused")
    bad = base.duplicate(true)
    bad.parts["hair"] = "torso_tunic"
    _check(not looks.validate(bad).is_empty(), "a part in the wrong slot is refused")
    bad = base.duplicate(true)
    (bad.parts as Dictionary).erase("eyes")
    _check(not looks.validate(bad).is_empty(), "a required slot must be filled")
    bad = base.duplicate(true)
    bad.colors["skin"] = "#00ff00"
    _check(not looks.validate(bad).is_empty(), "skin takes palette colors only")
    var dyed := base.duplicate(true)
    dyed.colors["primary"] = "#12ab9f"
    _check(looks.validate(dyed).is_empty() and looks.color_of("primary", "#12ab9f").is_equal_approx(Color.html("#12ab9f")), "clothing takes any color")
    bad = base.duplicate(true)
    bad.morphs["height"] = 4.0
    _check(not looks.validate(bad).is_empty(), "a morph outside its range is refused")
    looks.catalog.parts["hair_wild"]["status"] = "submitted"
    bad = base.duplicate(true)
    bad.parts["hair"] = "hair_wild"
    _check(not looks.usable_parts("hair").has("hair_wild") and not looks.validate(bad).is_empty(), "a part awaiting review cannot be worn")
    looks.load_catalog()
    bad = base.duplicate(true)
    bad.morphs["height"] = 4.0  # invalid whatever the pool holds
    _check(looks.texture_for("ui.icon.save") != null and looks.texture_for("ui.icon.nope") == null and looks.texture_for("../../project") == null, "art parts load only from approved assets")

    # ---- the appearance component on a spawned character
    GMAgents.spawn_parent = self
    var guard_look: Dictionary = looks.normalize(looks.catalog.presets["watch_guard"])
    var hero: Node2D = GMAgents.spawn_avatar("looks_hero", "res://scenes/guard.tscn", "guard_patrol", Vector2(100, 100), "", {"appearance": {"spec": guard_look}}, "Bram")
    var runtime := hero.get_node("RuntimeComponents") as GMEntityRuntime
    var component := runtime.get_component_by_type("appearance") as GMAppearanceComponent
    var avatar := hero.get_node_or_null("Avatar") as GMAvatar
    _check(component != null and avatar != null and hero.get_child(0) == avatar and bool(hero.get_meta("gm_avatar_active", false)), "a character with a look gets an Avatar under its other visuals")
    _check(avatar.spec == guard_look and component.spec == guard_look, "the avatar wears the look it was given")
    for i in 3:
        await get_tree().process_frame
    var courtier: Dictionary = looks.normalize(looks.catalog.presets["night_courtier"])
    _check(component.set_spec(courtier) and avatar.spec == courtier, "the look can change at runtime")
    _check(not component.set_spec(bad) and avatar.spec == courtier, "an invalid look is refused and the old one stays")
    GMAgents._dispatch({"kind": "gm_appearance", "entity_id": "looks_hero", "spec": guard_look})
    _check(avatar.spec == guard_look, "the GM restyle command reaches the avatar")
    var odd: Node2D = GMAgents.spawn_avatar("looks_odd", "res://scenes/guard.tscn", "guard_patrol", Vector2(200, 100), "", {"appearance": {"spec": {"parts": {"hair": "gone"}}}})
    _check((odd.get_node("Avatar") as GMAvatar).spec == looks.default_spec(), "a look that does not validate falls back to the default look")
    var plain: Node2D = GMAgents.spawn_avatar("looks_plain", "res://scenes/guard.tscn", "guard_patrol", Vector2(300, 100))
    _check(plain.get_node_or_null("Avatar") == null and not plain.has_meta("gm_avatar_active"), "a character without a look keeps its own drawing")
    _check(looks.apply_to_entity(plain, courtier) and (plain.get_node("Avatar") as GMAvatar).spec == courtier, "a look can be put on any entity")

    # ---- persistence
    component.set_spec(courtier)
    _check(await _checkpoint() == "completed", "checkpoint")
    var cp: Dictionary = _info
    component.set_spec(guard_look)
    _check(GMCheckpoints.restore_checkpoint(str(cp.id)), "restore")
    await get_tree().process_frame
    var restored := GMWorld._find_persistent("looks_hero")
    _check(restored != null and (restored.get_node("Avatar") as GMAvatar).spec == courtier, "a restore brings back the look worn at the checkpoint")

    # ---- the player's character
    _check(looks.player_character().spec == looks.default_spec() and looks.player_character().name == "", "a new profile starts with the default look")
    _check(not looks.save_player_character("Nova", bad).ok, "an invalid look is not saved")
    _check(looks.save_player_character("  Captain\tNova  ", courtier).ok and _changed.size() == 1, "saving the character announces it")
    var mine: Dictionary = looks.player_character()
    _check(mine.name == "Captain Nova" and mine.spec == courtier, "the character is stored in the active profile, its name cleaned")

    # ---- the creator screen
    _check(looks.open_creator() and GMUI.is_open("character_creator"), "the creator opens")
    await get_tree().process_frame
    _check(GMUI.get_control("character_creator", "creator/column/row/who/preview") != null, "the screen shows the avatar preview")
    _check(looks.creator_spec == courtier, "the creator starts from the player's character")
    var categories: Array = GMUI.get_value("creator.categories")
    _check(_texts(categories).has("Presets") and _texts(categories).has("Hair") and _texts(categories).has("Skin") and _texts(categories).has("Height"), "categories cover presets, parts, colors, and proportions")
    _check(GMUI.dispatch({"action": "creator_category"}, "slot:hair") and GMUI.get_value("creator.category.name") == "Hair", "choosing a category")
    var options: Array = GMUI.get_value("creator.options")
    _check(_texts(options).has("None") and _texts(options).has("> Shoulder-length") and options.size() == looks.usable_parts("hair").size() + 1, "options list the approved parts and mark the current one")
    _check(GMUI.dispatch({"action": "creator_pick"}, "hair_braid") and looks.creator_spec.parts.hair == "hair_braid", "picking a part")
    _check(not GMUI.dispatch({"action": "creator_pick"}, "hair_dragon") and looks.creator_spec.parts.hair == "hair_braid", "an unknown part cannot be picked")
    _check(GMUI.dispatch({"action": "creator_pick"}, "") and not looks.creator_spec.parts.has("hair"), "an optional slot can be emptied")
    GMUI.dispatch({"action": "creator_category"}, "slot:eyes")
    _check(not _texts(GMUI.get_value("creator.options")).has("None") and not GMUI.dispatch({"action": "creator_pick"}, ""), "a required slot cannot be emptied")
    GMUI.dispatch({"action": "creator_category"}, "color:hair")
    _check(GMUI.dispatch({"action": "creator_pick"}, "auburn") and looks.creator_spec.colors.hair == "auburn", "picking a color")
    GMUI.dispatch({"action": "creator_category"}, "morph:height")
    var heights: Array = GMUI.get_value("creator.options")
    _check(heights.size() == 5 and _texts(heights).has("Very Tall") and GMUI.dispatch({"action": "creator_pick"}, str(heights[4].id)) and is_equal_approx(float(looks.creator_spec.morphs.height), 1.12), "picking a proportion")
    _check(not GMUI.dispatch({"action": "creator_pick"}, "9.0"), "a proportion outside its range is refused")
    GMUI.dispatch({"action": "creator_category"}, "preset")
    _check(GMUI.dispatch({"action": "creator_pick"}, "wanderer") and looks.creator_spec == looks.normalize(looks.catalog.presets["wanderer"]), "applying a preset")
    _check(GMUI.dispatch({"action": "creator_randomize"}) and looks.validate(looks.creator_spec).is_empty(), "randomize gives a valid look")
    _check(GMUI.dispatch({"action": "creator_name"}, "Wren of the Marsh") and GMUI.get_value("creator.name") == "Wren of the Marsh", "naming the character")
    _check(not str(GMUI.get_value("creator.summary")).is_empty(), "the summary lists the chosen parts")

    # offering the look to the GM's pool
    looks.inbox_path = ROOT.path_join("inbox")
    _check(not GMUI.dispatch({"action": "creator_offer"}) and "not taking looks" in str(GMUI.get_value("creator.message")), "nothing is written while the GM is not taking offers")
    DirAccess.make_dir_recursive_absolute(looks.inbox_path)
    var offered_spec: Dictionary = looks.creator_spec.duplicate(true)
    _check(GMUI.dispatch({"action": "creator_offer"}), "offering writes to the inbox")
    var files := Array(DirAccess.get_files_at(looks.inbox_path))
    var offer: Variant = GMFileUtil.read_json(looks.inbox_path.path_join(str(files[0]))) if files.size() == 1 else null
    _check(offer is Dictionary and offer.name == "Wren of the Marsh" and looks.normalize(offer.spec) == looks.normalize(offered_spec) and str(offer.profile) == GMProfiles.get_active_id(), "the offer carries the name, the look, and the profile")
    for i in GMTuning.integer("appearance.max_waiting_offers"):
        GMUI.dispatch({"action": "creator_offer"})
    _check(DirAccess.get_files_at(looks.inbox_path).size() == GMTuning.integer("appearance.max_waiting_offers"), "offers stop while many wait for review")

    var before := _changed.size()
    _check(GMUI.dispatch({"action": "creator_confirm"}) and not GMUI.is_open("character_creator") and _changed.size() == before + 1, "confirm saves the character and closes the screen")
    _check(looks.player_character().name == "Wren of the Marsh" and looks.player_character().spec == offered_spec, "the confirmed character is the player's character")

    # ---- the slice player wears the character
    var slice: Node2D = load("res://scenes/vertical_slice.tscn").instantiate()
    add_child(slice)
    await get_tree().physics_frame
    var worn := slice.player.get_node_or_null("Avatar") as GMAvatar
    _check(worn != null and worn.spec == offered_spec, "the player enters the slice wearing the saved character")
    looks.save_player_character("Wren of the Marsh", courtier)
    _check(worn.spec == courtier, "changing the character redresses the player")
    slice.queue_free()
    await get_tree().process_frame
    # ---- tags: the campaign's filter narrows the creator and the player's character
    GMUI.close_all()
    var street := {"allow": ["street"], "block": []}
    var guard_preset: Dictionary = looks.normalize(looks.catalog.presets["watch_guard"])
    var fixer_preset: Dictionary = looks.normalize(looks.catalog.presets["street_fixer"])
    _check(GMAppearanceManager.fits({"tags": ["street"]}, street) and GMAppearanceManager.fits({}, street) and not GMAppearanceManager.fits({"tags": ["fantasy"]}, street), "a part fits when it is untagged or shares an allowed tag")
    _check(not GMAppearanceManager.fits({"tags": ["street", "gothic"]}, {"allow": ["street"], "block": ["gothic"]}) and GMAppearanceManager.fits({"tags": ["fantasy"]}, {}), "a blocked tag wins, and no filter admits every part")
    var street_tops: Array = looks.usable_parts("torso", street)
    _check(street_tops.has("torso_jacket") and street_tops.has("torso_patched") and not street_tops.has("torso_tabard"), "a filter narrows a slot's parts")
    _check(looks.campaign_tags().is_empty() and looks.save_player_character("Guard", guard_preset).ok, "without a campaign filter every approved part is allowed")
    looks.campaigns_path = ROOT.path_join("campaigns.json")
    var campaign := str(GMLore.world_id) if not str(GMLore.world_id).is_empty() else "default"
    GMFileUtil.write_atomic(looks.campaigns_path, JSON.stringify({"format": 1, "campaigns": {campaign: street, "elsewhere": {"allow": ["fantasy"], "block": []}}}).to_utf8_buffer())
    _check(looks.campaign_tags() == street, "the game reads the filter of the campaign being played")
    _check(looks.player_character().spec == fixer_preset and looks.player_character().name == "", "a saved character outside the campaign's tags falls back to a look that fits")
    _check(not looks.save_player_character("Guard", guard_preset).ok and looks.save_player_character("Fixer", fixer_preset).ok, "the player's character must fit the campaign's tags")
    _check(looks.validate(guard_preset).is_empty() and not looks.validate(guard_preset, street).is_empty(), "plain validation stays approval-only, for characters the GM already filtered")
    looks.open_creator()
    _check(_texts(GMUI.get_value("creator.options")) == ["Street fixer"], "the creator lists only the presets that fit")
    GMUI.dispatch({"action": "creator_category"}, "slot:torso")
    var top_ids: Array = (GMUI.get_value("creator.options") as Array).map(func(i: Dictionary) -> String: return str(i.id))
    _check(top_ids.has("torso_jacket") and top_ids.has("torso_patched") and not top_ids.has("torso_tabard") and not top_ids.has("torso_robe"), "the creator lists only the parts that fit")
    _check(not GMUI.dispatch({"action": "creator_pick"}, "torso_tabard") and GMUI.dispatch({"action": "creator_pick"}, "torso_patched"), "a part outside the campaign's tags cannot be picked")
    var fit := true
    for i in 30:
        GMUI.dispatch({"action": "creator_randomize"})
        fit = fit and looks.validate(looks.creator_spec, street).is_empty()
    _check(fit, "randomize stays inside the campaign's tags")
    GMUI.close_all()

    # ---- free colors through the color picker
    looks.open_creator()
    GMUI.dispatch({"action": "creator_category"}, "color:skin")
    _check(not bool(GMUI.get_value("creator.color_free")) and not GMUI.dispatch({"action": "creator_color"}, "#123abc"), "palette-only channels take no free color")
    GMUI.dispatch({"action": "creator_category"}, "color:primary")
    _check(bool(GMUI.get_value("creator.color_free")) and str(GMUI.get_value("creator.color")).begins_with("#"), "the main color channel takes free colors")
    _check(GMUI.dispatch({"action": "creator_color"}, "#123ABC") and looks.creator_spec.colors.primary == "#123abc", "the picker sets a free color (stored lowercase)")
    _check(str(_texts(GMUI.get_value("creator.options"))[0]) == "> Custom #123abc", "the options show the custom color as chosen")
    _check(not looks.pick_color("#12345") and not looks.pick_color("teal") and looks.creator_spec.colors.primary == "#123abc", "malformed colors are refused")
    await get_tree().process_frame
    var pickers := GMUI.get_tree().root.find_children("*", "ColorPickerButton", true, false)
    _check(pickers.size() == 1 and (pickers[0] as ColorPickerButton).visible and (pickers[0] as ColorPickerButton).color.to_html(false) == "123abc", "the screen's picker shows the channel's color")
    GMUI.dispatch({"action": "creator_category"}, "slot:torso")
    GMUI.refresh()  # bound values follow on GMUI's poll; refresh now instead of waiting
    _check(not (pickers[0] as ColorPickerButton).visible, "the picker hides for other categories")
    (pickers[0] as ColorPickerButton).color_changed.emit(Color.html("#ff8800"))
    _check(looks.creator_spec.colors.primary == "#123abc", "a stray picker change outside a color category does nothing")
    GMUI.close_all()

    # ---- the GM restyles an NPC in the same screen
    var npc := GMWorld.spawn_entity("res://scenes/guard.tscn", self, "restyle_npc", {"components": [
        {"type": "appearance", "component_id": "appearance", "values": {"spec": guard_preset}}]}, {"blueprint_id": "test", "name": "Old Bram"}, {})
    await get_tree().process_frame
    var player_before: Dictionary = looks.player_character()
    looks.gm_tools = false
    _check(not looks.open_creator_for(npc), "without GM tools the creator will not restyle an NPC")
    looks.gm_tools = true
    GMFileUtil.remove_dir_recursive(looks.campaigns_path)
    DirAccess.remove_absolute(looks.campaigns_path)
    _check(looks.open_creator_for(npc) and str(GMUI.get_value("creator.title")) == "Restyle Old Bram" and bool(GMUI.get_value("creator.restyling")), "the GM opens the creator on an NPC")
    _check(looks.creator_spec == looks.normalize(guard_preset), "it starts from the NPC's look")
    await get_tree().process_frame
    var inputs := GMUI.get_tree().root.find_children("*", "LineEdit", true, false).filter(func(n: Node) -> bool: return (n as Control).is_visible_in_tree())
    _check(inputs.is_empty() and not GMUI.dispatch({"action": "creator_name"}, "Bob"), "the name stays the character's: no name field, no renaming")
    GMUI.dispatch({"action": "creator_category"}, "color:primary")
    GMUI.dispatch({"action": "creator_color"}, "#7f1d1d")
    _changed.clear()
    var seen: Array = []
    var watch := func(name: StringName, payload: Dictionary) -> void:
        if name == &"appearance.restyled":
            seen.append(payload)
    GMEvents.event_published.connect(watch)
    _check(GMUI.dispatch({"action": "creator_confirm"}) and not GMUI.is_open("character_creator"), "confirm restyles and closes")
    GMEvents.event_published.disconnect(watch)
    var npc_look: Dictionary = npc.get_node("RuntimeComponents").get_component_by_type("appearance").spec
    _check(npc_look.colors.primary == "#7f1d1d" and looks.player_character() == player_before, "the NPC wears the new look; the player's character is untouched")
    _check(seen.size() == 1 and seen[0].entity_id == "restyle_npc" and not str(seen[0].text).is_empty(), "appearance.restyled names the NPC, so its agent observes it")
    _check(looks.creator_target.is_empty() and str(GMUI.get_value("creator.title")) == "Character", "the creator returns to the player's look afterwards")
    GMAgents._assigned["restyle_npc"] = {"agent_id": "bram", "control_mode": "autonomous"}
    var st: Dictionary = GMAgents._state("restyle_npc")
    _check(st.get("appearance", {}).get("spec", {}).get("colors", {}).get("primary", "") == "#7f1d1d" and not str(st.appearance.text).is_empty(), "the agent's state carries its look and how it reads")
    GMAgents._assigned.erase("restyle_npc")
    GMWorld.despawn_entity("restyle_npc")
    _finished = true
