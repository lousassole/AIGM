extends Node
## Headless test: GMTuning. Registry values, campaign overrides written by the GM and picked up while the game
## runs, refusals, component defaults from schemas, a live entity reconfigured by the GM, and the GM screen.
## Run: godot --headless --path godot_project res://tests/tuning_test.tscn

var failures: Array[String] = []
var _finished := false
var _had_file := false
var _old_text := ""

func _check(condition: bool, label: String) -> void:
    if condition:
        print("PASS  %s" % label)
    else:
        print("FAIL  %s" % label)
        failures.append(label)

func _ready() -> void:
    GMClock.running = false
    _had_file = FileAccess.file_exists(GMTuning.campaign_path())
    _old_text = FileAccess.get_file_as_string(GMTuning.campaign_path()) if _had_file else ""
    await _run()
    if _had_file:  # leave the project as it was
        var f := FileAccess.open(GMTuning.campaign_path(), FileAccess.WRITE)
        f.store_string(_old_text)
        f.close()
    else:
        DirAccess.remove_absolute(ProjectSettings.globalize_path(GMTuning.campaign_path()))
    GMTuning.reload()
    _check(_finished, "the test ran to the end")
    print("---")
    print("%d failure(s)" % failures.size())
    get_tree().quit(1 if not failures.is_empty() else 0)

func _run() -> void:
    _check(GMTuning.number("agents.sight_range") == 260.0 and GMAgents.sight_range == 260.0, "values come from the registry")
    _check(GMTuning.component_default("movement", "speed") == 5.0, "component defaults come from their schemas")
    var moved: Array = []
    GMTuning.connect_changed(func(keys: Array) -> void: moved.append_array(keys))
    var set := GMTuning.set_override("agents.sight_range", 320.0)
    _check(set.ok and GMTuning.number("agents.sight_range") == 320.0 and GMAgents.sight_range == 320.0 and moved.has("agents.sight_range"), "the GM's override applies at once: %s" % set.detail)
    _check(not GMTuning.set_override("agents.sight_range", "far").ok, "a value of the wrong type is refused")
    _check(not GMTuning.set_override("agents.sight_range", 1e9).ok, "a value past its limit is refused")
    _check(not GMTuning.set_override("agents.no_such_thing", 1).ok, "an unknown key is refused")
    _check(GMTuning.set_override("ui.item_grid.fits", "#00ff0080").ok and GMTuning.color("ui.item_grid.fits") == Color("#00ff0080"), "colors are values too")

    # an override written from outside (the GM's tool) is picked up while the game runs
    var doc: Dictionary = GMFileUtil.read_json(GMTuning.campaign_path())
    doc.values["agents.sight_range"] = 410.0
    doc.values["components.movement.speed"] = 7.5
    var f := FileAccess.open(GMTuning.campaign_path(), FileAccess.WRITE)
    f.store_string(JSON.stringify(doc))
    f.close()
    var waited := 0.0
    while GMTuning.number("agents.sight_range") != 410.0 and waited < 3.0:
        await get_tree().process_frame
        waited += get_process_delta_time()
    _check(GMTuning.number("agents.sight_range") == 410.0 and GMAgents.sight_range == 410.0, "a change to the campaign file applies while the game runs (%.1fs)" % waited)

    var world := Node2D.new()
    add_child(world)
    var walker := GMWorld.spawn_entity("res://scenes/guard.tscn", world, "walker", {"components": [
        {"type": "movement", "component_id": "movement", "values": {}},
        {"type": "inventory", "component_id": "inventory", "values": {"module": "grid_inventory"}},
        {"type": "effects", "component_id": "effects", "values": {"effects": []}}]}, {"blueprint_id": "test"}, {})
    await get_tree().process_frame
    var move := GMItems._comp(walker, "movement") as GMMovementComponent
    _check(is_equal_approx(move.speed, 7.5), "a campaign's component default reaches new entities")
    var inv := GMItems._comp(walker, "inventory") as GMInventoryComponent
    GMItems.receive(walker, GMItems.generate(GMRules.module("items", "fantasy_items"), 3, "blade", "longsword"))
    GMAgents._dispatch({"kind": "gm_configure", "entity_id": "walker", "component": "inventory", "values": {"grid": [50, 20]}})
    var definition: Dictionary = walker.get_meta("gm_entity_definition", {})
    var saved: Variant = definition.components.filter(func(c: Dictionary) -> bool: return c.type == "inventory")[0].values.get("grid")
    _check(inv.pack_size() == Vector2i(50, 20) and inv.items.size() == 1 and saved == [50, 20], "the GM resizes one pack; it keeps its items and saves the size")
    GMAgents._dispatch({"kind": "gm_configure", "entity_id": "walker", "component": "movement", "values": {"speed": 3.0}})
    _check(is_equal_approx(move.speed, 3.0), "and slows one walker")

    _check(GMUI.open_screen("tuning"), "the GM tuning screen opens")
    GMUI.dispatch({"action": "tuning_filter"}, "agents.sight")
    GMUI.refresh()
    var rows: Array = GMUI.get_value("tuning.list")
    _check(rows.size() == 1 and str(rows[0].text).begins_with("* agents.sight_range"), "it filters and marks overrides")
    GMUI.dispatch({"action": "tuning_select"}, "agents.sight_range")
    _check(str(GMUI.get_value("tuning.detail")).contains("Default: 260"), "it explains the selected value")
    GMUI.dispatch({"action": "tuning_value"}, "275")
    _check(GMTuning.number("agents.sight_range") == 275.0, "typing a value sets it")
    GMUI.dispatch({"action": "tuning_reset"}, "")
    _check(GMTuning.number("agents.sight_range") == 260.0 and GMAgents.sight_range == 260.0, "reset returns the default")
    GMUI.close_screen("tuning")
    _finished = true
