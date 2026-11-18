extends Node
## Headless test for GMInput against a fake Steam Input. Real hardware is covered by input_probe.tscn.
## Run: godot --headless --path godot_project res://tests/input_test.tscn

const FakeSteam := preload("res://tests/fake_steam.gd")
const SnakeSteam := preload("res://tests/snake_steam.gd")

var failures: Array[String] = []
var seen: Array[String] = []

func _check(condition: bool, label: String) -> void:
    if condition:
        print("PASS  %s" % label)
    else:
        print("FAIL  %s" % label)
        failures.append(label)

func _input(event: InputEvent) -> void:
    if event is InputEventAction:
        seen.append("%s:%s" % [event.action, "down" if event.pressed else "up"])

func _has_joypad(action: String) -> bool:
    for e in InputMap.action_get_events(action):
        if e is InputEventJoypadButton or e is InputEventJoypadMotion:
            return true
    return false

func _has_key(action: String) -> bool:
    for e in InputMap.action_get_events(action):
        if e is InputEventKey:
            return true
    return false

func _ready() -> void:
    await _run()
    print("---")
    print("%d failure(s)" % failures.size())
    get_tree().quit(1 if failures.size() > 0 else 0)

func _run() -> void:
    GMInput.auto_init_steam = false
    GMInput.use_godot()
    _check(GMInput.backend == "godot", "starts on Godot input without Steam")
    for action in ["move_left", "move_right", "move_up", "move_down", "attack", "interact", "save_game", "load_game", "open_menu"]:
        _check(InputMap.has_action(action), "action registered: %s" % action)
    _check(_has_key("attack") and _has_joypad("attack"), "fallback keeps keyboard and joypad bindings")
    _check(_has_joypad("move_left"), "stick directions get joypad axes in fallback")

    var broken := FakeSteam.new()
    broken.init_ok = false
    _check(not GMInput.use_steam(broken) and GMInput.backend == "godot", "failed inputInit keeps Godot backend")
    _check(not GMInput.use_steam(RefCounted.new()), "object without the API is refused")

    var steam := FakeSteam.new()
    _check(GMInput.use_steam(steam) and GMInput.backend == "steam", "Steam backend attaches")
    _check(not _has_joypad("attack") and not _has_joypad("move_left"), "joypad bindings removed under Steam Input")
    _check(_has_key("attack") and _has_key("move_left"), "keyboard bindings survive under Steam Input")
    _check(GMInput.device_type_name() == "none", "no device before a controller connects")

    steam.connect_controller(77)
    _check(GMInput.controller_count() == 1 and GMInput.device_type_name() == "type_7", "connect signal selects the controller")

    steam.digital["attack"] = true
    GMInput.poll_now()
    _check(Input.is_action_pressed("attack"), "digital press reaches Input")
    _check(seen.has("attack:down"), "digital press emits an InputEventAction")
    steam.digital["attack"] = false
    GMInput.poll_now()
    _check(not Input.is_action_pressed("attack"), "digital release reaches Input")

    steam.analog["move"] = Vector2(1.0, 0.5)
    GMInput.poll_now()
    _check(is_equal_approx(Input.get_action_strength("move_right"), 1.0), "stick right strength")
    _check(is_equal_approx(Input.get_action_strength("move_up"), 0.5), "stick up strength (Steam Y is up)")
    _check(Input.get_vector("move_left", "move_right", "move_up", "move_down").y < 0.0, "get_vector sees up as negative Y")
    steam.analog["move"] = Vector2(-0.4, -1.0)
    GMInput.poll_now()
    _check(Input.get_action_strength("move_right") == 0.0 and is_equal_approx(Input.get_action_strength("move_left"), 0.4), "stick reverses cleanly")
    _check(is_equal_approx(Input.get_action_strength("move_down"), 1.0), "stick down strength")
    GMInput.steam_y_up = false
    steam.analog["move"] = Vector2(0.0, 1.0)
    GMInput.poll_now()
    _check(is_equal_approx(Input.get_action_strength("move_down"), 1.0), "steam_y_up=false flips Y")
    GMInput.steam_y_up = true
    steam.analog["move"] = Vector2.ZERO
    GMInput.poll_now()
    _check(Input.get_action_strength("move_left") == 0.0 and Input.get_action_strength("move_down") == 0.0, "stick centred releases all directions")

    # Action sets
    steam.digital["attack"] = true
    GMInput.poll_now()
    seen.clear()
    GMInput.push_menu()
    _check(GMInput.current_action_set() == "menu", "push_menu switches to the menu set")
    _check(not Input.is_action_pressed("attack") and seen.has("attack:up"), "switching sets releases held actions")
    GMInput.poll_now()
    _check(steam.active_set_handle == steam.getActionSetHandle("menu"), "menu set activated on the controller")
    steam.digital["ui_accept"] = true
    GMInput.poll_now()
    _check(seen.has("ui_accept:down"), "menu actions drive UI navigation events")
    steam.digital["ui_accept"] = false
    GMInput.poll_now()
    GMInput.push_menu()
    GMInput.pop_menu()
    _check(GMInput.current_action_set() == "menu", "nested menus stay in the menu set")
    GMInput.pop_menu()
    _check(GMInput.current_action_set() == "gameplay", "last pop returns to gameplay")
    _check(not GMInput.set_action_set("nope"), "unknown set is refused")
    steam.digital["attack"] = false
    GMInput.poll_now()

    # Modal GMUI screens switch the set
    var host := Control.new()
    host.size = Vector2(800, 450)
    add_child(host)
    GMUI.open_screen("checkpoint_menu", host)
    _check(GMInput.current_action_set() == "menu", "modal screen opens the menu set")
    GMUI.close_screen("checkpoint_menu")
    _check(GMInput.current_action_set() == "gameplay", "closing the modal restores gameplay")
    host.queue_free()

    # Haptics, glyphs, binding panel
    GMInput.rumble(0.5, 1.0, 0.05)
    _check(steam.vibration_calls.size() == 1 and steam.vibration_calls[0][1] == 32767 and steam.vibration_calls[0][2] == 65535, "rumble scales to 16-bit motor speeds")
    var deadline := Time.get_ticks_msec() + 120
    while Time.get_ticks_msec() < deadline:
        await get_tree().process_frame
    GMInput.poll_now()
    _check(steam.vibration_calls.size() == 2 and steam.vibration_calls[1][1] == 0 and steam.vibration_calls[1][2] == 0, "rumble stops after its duration")
    _check(GMInput.glyph_path("attack") == "glyph_42.png", "glyph path for a button")
    _check(GMInput.glyph_path("move") == "glyph_43.png", "glyph path for a stick")
    _check(GMInput.glyph_path("missing") == "", "glyph path for an unknown action is empty")
    _check(GMInput.show_binding_panel(), "binding panel request passes through")

    # Disconnect releases input
    steam.digital["attack"] = true
    GMInput.poll_now()
    steam.disconnect_controller(77)
    _check(GMInput.controller_count() == 0 and not Input.is_action_pressed("attack"), "disconnect releases held actions")
    steam.digital["attack"] = false

    # snake_case builds
    var snake := SnakeSteam.new()
    _check(GMInput.use_steam(snake), "snake_case-only Steam attaches")
    GMInput._refresh_controllers()
    GMInput.poll_now()
    _check(snake.calls.has("run_frame") and snake.calls.has("activate"), "snake_case methods are called")
    _check(Input.is_action_pressed("attack"), "snake_case digital data is read")
    _check(GMInput.missing_methods().has("enableDeviceCallbacks"), "absent optional methods are reported, not fatal")

    # Back to the fallback
    GMInput.use_godot()
    _check(GMInput.backend == "godot" and not Input.is_action_pressed("attack"), "use_godot releases everything")
    _check(_has_joypad("attack"), "joypad bindings return on the Godot backend")
