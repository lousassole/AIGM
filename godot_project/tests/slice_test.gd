extends Node
## Headless integration test: the vertical slice runs on GMInput and GMUI.
## Run: godot --headless --path godot_project res://tests/slice_test.tscn

var failures: Array[String] = []

func _check(condition: bool, label: String) -> void:
    if condition:
        print("PASS  %s" % label)
    else:
        print("FAIL  %s" % label)
        failures.append(label)

func _ready() -> void:
    await _run()
    print("---")
    print("%d failure(s)" % failures.size())
    get_tree().quit(1 if failures.size() > 0 else 0)

func _run() -> void:
    var slice: Node2D = load("res://scenes/vertical_slice.tscn").instantiate()
    add_child(slice)
    await get_tree().process_frame
    await get_tree().process_frame

    # Input comes from content/input/actions.json through GMInput.
    var has_mouse := false
    for event in InputMap.action_get_events("attack"):
        has_mouse = has_mouse or event is InputEventMouseButton
    _check(has_mouse, "attack binding comes from actions.json (mouse button present)")
    _check(InputMap.has_action("save_game") and InputMap.has_action("move_left"), "slice actions exist")

    var start_x: float = slice.player.global_position.x
    Input.action_press("move_right")
    for i in 15:
        await get_tree().physics_frame
    Input.action_release("move_right")
    _check(slice.player.global_position.x > start_x + 1.0, "player moves on the GMInput action")

    # HUD is the GMUI hud screen, fed by providers.
    _check(GMUI.is_open("hud"), "hud screen is open")
    GMUI.refresh()
    var bar := GMUI.get_control("hud", "hud/stack/health/meter") as ProgressBar
    var quest := GMUI.get_control("hud", "hud/stack/quest") as Label
    _check(bar != null and is_equal_approx(bar.value, slice.player_health.current_health), "health bar shows player health")
    _check(quest != null and quest.text.begins_with("Raider Camp: Defeat the raider 0/1"), "quest line shows progress")
    slice.player_health.apply_damage(30.0)
    await get_tree().physics_frame
    GMUI.refresh()
    _check(is_equal_approx(bar.value, slice.player_health.current_health) and bar.value < bar.max_value, "bar follows damage")
    _check(not slice.has_node("PlayerBar"), "no hand-built health bar remains")
    var sheet := slice._runtime_for(slice.player).get_component_by_type("sheet") as GMSheetComponent
    _check(sheet != null and not sheet.system_id.is_empty(), "the slice player has a character sheet")
    _check(slice.player_inventory.is_grid() and str(slice.player_inventory.inv_module().get("module_id", "")) == "grid_inventory", "so its pack is the system's grid inventory")
    _check(slice._runtime_for(slice.player).get_component_by_type("effects") != null, "and carry weight can slow it")

    slice.queue_free()
    await get_tree().process_frame
    await get_tree().process_frame
    _check(not GMUI.is_open("hud"), "closing the slice closes its hud")
