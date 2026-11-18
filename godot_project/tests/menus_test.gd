extends Node
## Headless test: menus and controls (docs/MENUS.md). Rebinding keys, mouse, and pad, conflicts that move a
## binding, capture and cancel, persistence and resets (Godot's own ui_* actions too), settings and their
## effects, pausing with Escape, and the menu screens.
## Run: godot --headless --path godot_project res://tests/menus_test.tscn

var failures: Array[String] = []
var _finished := false

func _check(condition: bool, label: String) -> void:
    if condition:
        print("PASS  %s" % label)
    else:
        print("FAIL  %s" % label)
        failures.append(label)

func _ready() -> void:
    process_mode = Node.PROCESS_MODE_ALWAYS  # the test keeps running while the game is paused
    GMInput.bindings_path = "user://menus_test_bindings.json"
    GMMenu.settings_path = "user://menus_test_settings.json"
    GMInput.reset_bindings()
    GMMenu.reset_settings()
    await _run()
    _check(_finished, "the test ran to the end")
    GMInput.reset_bindings()
    GMMenu.reset_settings()
    for f in ["user://menus_test_bindings.json", "user://menus_test_settings.json"]:
        DirAccess.remove_absolute(ProjectSettings.globalize_path(f))
    get_tree().paused = false
    print("---")
    print("%d failure(s)" % failures.size())
    get_tree().quit(1 if not failures.is_empty() else 0)

func _key(code: Key) -> InputEventKey:
    var e := InputEventKey.new()
    e.physical_keycode = code
    e.pressed = true
    return e

func _has(action: String, spec: String) -> bool:
    for e in InputMap.action_get_events(action):
        if GMInput.spec_of(e) == spec:
            return true
    return false

func _run() -> void:
    # ---- what can be bound
    var rows := GMInput.bindable()
    var ids: Array = rows.map(func(r: Dictionary) -> String: return str(r.action))
    _check(ids.has("attack") and ids.has("move_left") and ids.has("open_build") and ids.has("ui_accept"), "every action is listed, Godot's menu actions too (%d)" % rows.size())
    _check(GMInput.key_text("attack").contains("Space") and GMInput.key_text("attack").contains("Mouse 1"), "attack is Space / Mouse 1: %s" % GMInput.key_text("attack"))

    # ---- binding, conflicts
    var r := GMInput.bind("attack", "keys", 0, "key:F")
    _check(r.ok and _has("attack", "key:F") and not _has("attack", "key:Space"), "attack moves to F: %s" % str(r.detail))
    _check(str(r.moved_from) == "Work (world actions and recipes)" and not _has("open_work", "key:F"), "and F leaves the work action")
    r = GMInput.bind("attack", "keys", 5, "key:G")
    _check(r.ok and _has("attack", "key:G") and _has("attack", "key:F") and _has("attack", "mouse:1") and not _has("open_build", "key:G"), "a second key adds; build loses G")
    _check(not GMInput.bind("attack", "keys", 0, "button:0").ok, "controller input goes only in the pad slot")
    r = GMInput.bind("move_left", "keys", 0, "key:J")
    _check(r.ok and Input.get_action_strength("move_left") == 0.0 and _has("move_left", "key:J") and not _has("open_quests", "key:J"), "movement rebinds too")

    # ---- capture through the controls screen
    GMMenu.action_choice = "interact"
    GMMenu.start_capture("keys", 0)
    GMMenu.capturing["since"] = 0
    var c := GMMenu.capture(_key(KEY_Y))
    _check(c.ok and _has("interact", "key:Y") and GMMenu.capturing.is_empty(), "a key pressed while capturing binds: %s" % str(c.detail))
    GMMenu.start_capture("pad", 0)
    GMMenu.capturing["since"] = 0
    GMMenu.capture(_key(KEY_U))
    _check(not GMMenu.capturing.is_empty(), "the pad slot waits through key presses")
    var pad := InputEventJoypadButton.new()
    pad.button_index = 3
    pad.pressed = true
    c = GMMenu.capture(pad)
    _check(c.ok and _has("interact", "button:3"), "and takes a controller button: %s" % str(c.detail))
    GMMenu.start_capture("keys", 1)
    c = GMMenu.capture(_key(KEY_ESCAPE))
    _check(not c.ok and GMMenu.capturing.is_empty(), "Escape cancels a capture")

    # ---- persistence and resets
    var saved: Variant = JSON.parse_string(FileAccess.get_file_as_string("user://menus_test_bindings.json"))
    _check(saved is Dictionary and (saved as Dictionary).has("attack") and (saved as Dictionary).has("interact"), "bindings are saved")
    GMInput.overrides = {}
    GMInput.overrides = GMInput._read_json(GMInput.bindings_path)
    GMInput.rebuild_input_map()
    _check(_has("attack", "key:F") and _has("interact", "key:Y"), "and come back on the next start")
    var accept_before := InputMap.action_get_events("ui_accept").size()
    GMInput.bind("ui_accept", "keys", 0, "key:K")
    _check(_has("ui_accept", "key:K"), "Godot's ui_accept rebinds")
    GMInput.reset_bindings("ui_accept")
    _check(InputMap.action_get_events("ui_accept").size() == accept_before and not _has("ui_accept", "key:K"), "and resets to the project's own bindings")
    GMInput.reset_bindings("attack")
    _check(_has("attack", "key:Space") and _has("attack", "mouse:1") and not _has("attack", "key:F"), "reset one action")
    GMInput.unbind("open_map", "keys")
    _check(InputMap.action_get_events("open_map").filter(func(e: InputEvent) -> bool: return e is InputEventKey).is_empty() and GMInput.key_text("open_map").is_empty(), "clear unbinds")
    GMInput.reset_bindings()
    _check(GMInput.overrides.is_empty() and _has("open_work", "key:F") and _has("open_map", "key:M") and _has("interact", "key:E"), "reset all")

    # ---- key combinations
    var combo := GMInput.bind("save_game", "keys", 0, "key:Ctrl+S")
    _check(combo.ok and _has("save_game", "key:Ctrl+S") and GMInput.key_text("save_game").begins_with("Ctrl+S"), "a combination binds: %s" % str(combo.detail))
    var press := _key(KEY_S)
    press.ctrl_pressed = true
    Input.parse_input_event(press)
    Input.flush_buffered_events()
    await get_tree().process_frame
    _check(Input.is_action_pressed("save_game") and not Input.is_action_pressed("move_down"), "Ctrl+S saves and does not also move down")
    var release := _key(KEY_S)
    release.pressed = false
    Input.parse_input_event(release)
    Input.flush_buffered_events()
    await get_tree().process_frame
    var plain := _key(KEY_S)
    Input.parse_input_event(plain)
    Input.flush_buffered_events()
    await get_tree().process_frame
    _check(Input.is_action_pressed("move_down") and not Input.is_action_pressed("save_game"), "S alone still moves down")
    Input.parse_input_event(release)
    Input.flush_buffered_events()
    GMMenu.action_choice = "open_map"
    GMMenu.start_capture("keys", 0)
    GMMenu.capturing["since"] = 0
    var ctrl := _key(KEY_CTRL)
    ctrl.ctrl_pressed = true
    GMMenu.capture(ctrl)
    var m := _key(KEY_M)
    m.ctrl_pressed = true
    var got := GMMenu.capture(m)
    _check(got.ok and _has("open_map", "key:Ctrl+M"), "holding Ctrl and pressing M captures Ctrl+M")
    GMMenu.action_choice = "talk"
    GMMenu.start_capture("keys", 0)
    GMMenu.capturing["since"] = 0
    GMMenu.capture(_key(KEY_SHIFT))
    var up := _key(KEY_SHIFT)
    up.pressed = false
    got = GMMenu.capture(up)
    _check(got.ok and _has("talk", "key:Shift"), "Shift pressed and released alone binds Shift")
    GMInput.reset_bindings()

    # ---- per profile
    var prior := GMProfiles.get_active_id()
    GMInput.bindings_path = ""
    GMMenu.settings_path = ""
    GMProfiles.create_profile("t_menus_a", "A")
    GMProfiles.create_profile("t_menus_b", "B")
    GMProfiles.set_active("t_menus_a")
    GMInput.bind("attack", "keys", 0, "key:F")
    GMMenu.step_setting("master_volume", -1)
    var full_before := bool(GMMenu.value("fullscreen"))
    GMMenu.step_setting("fullscreen", 1)
    GMProfiles.set_active("t_menus_b")
    _check(_has("attack", "key:Space") and not _has("attack", "key:F") and int(GMMenu.value("master_volume")) == 80, "another profile keeps its own controls and volume")
    _check(bool(GMMenu.value("fullscreen")) != full_before, "machine settings (fullscreen) stay with the computer")
    GMProfiles.set_active("t_menus_a")
    _check(_has("attack", "key:F") and int(GMMenu.value("master_volume")) == 70, "switching back brings them back")
    _check(FileAccess.file_exists(GMProfiles.profile_path("t_menus_a", "input_bindings.json")), "they live in the profile's folder")
    GMMenu.step_setting("fullscreen", 1)
    GMProfiles.delete_profile("t_menus_a", true)
    GMProfiles.delete_profile("t_menus_b", true)
    if not prior.is_empty():
        GMProfiles.set_active(prior)
    GMInput.bindings_path = "user://menus_test_bindings.json"
    GMMenu.settings_path = "user://menus_test_settings.json"
    GMInput.reload_bindings()
    GMMenu.load_settings()

    # ---- settings
    _check(int(GMMenu.value("master_volume")) == 80, "settings start at their defaults")
    GMMenu.step_setting("master_volume", -1)
    var bus := AudioServer.get_bus_index("Master")
    _check(int(GMMenu.value("master_volume")) == 70 and is_equal_approx(AudioServer.get_bus_volume_db(bus), linear_to_db(0.7)), "lowering master volume lowers the Master bus")
    GMMenu.step_setting("ui_scale", 1)
    _check(is_equal_approx(get_tree().root.content_scale_factor, 1.25), "interface size scales the window content")
    GMMenu.step_setting("show_needs", 1)
    _check(bool(GMMenu.value("show_needs")) == false, "toggles flip")
    var stored: Variant = JSON.parse_string(FileAccess.get_file_as_string("user://menus_test_settings.json"))
    _check(stored is Dictionary and int(stored.master_volume) == 70, "settings are saved")
    GMMenu.reset_settings()
    _check(is_equal_approx(get_tree().root.content_scale_factor, 1.0) and int(GMMenu.value("master_volume")) == 80, "and reset")

    # ---- pausing and the screens
    _check(not GMMenu.in_game(), "without a player, Escape does not pause")
    var stand_in := Node2D.new()
    add_child(stand_in)
    var was: Node = GMAgents.player
    GMAgents.player = stand_in
    _check(GMMenu.in_game(), "a game scene with a player counts as in game")
    GMMenu.back()
    _check(get_tree().paused and GMUI.is_open("pause_menu"), "Escape pauses the game and opens the pause menu")
    _check(GMUI.dispatch({"action": "menu_controls"}) and GMUI.is_open("controls"), "the pause menu opens controls")
    _check(GMMenu.control_rows().size() == rows.size(), "which lists every action")
    GMMenu.back()
    _check(not GMUI.is_open("controls") and GMUI.is_open("pause_menu") and get_tree().paused, "Escape backs out one screen")
    GMUI.dispatch({"action": "menu_settings"})
    _check(GMUI.is_open("settings"), "settings open from the pause menu")
    GMMenu.back()
    GMMenu.back()
    _check(not get_tree().paused and not GMUI.is_open("pause_menu"), "and Escape again resumes")
    GMAgents.player = was
    stand_in.queue_free()
    _check(GMUI.open_screen("main_menu") and (GMUI._getters["menu.games"].call() as Array).size() == 2, "the title screen offers the games in menu.json")
    _check(not GMMenu.load_save("nope"), "loading an unknown save is refused")
    GMUI.close_screen("main_menu")
    _finished = true
