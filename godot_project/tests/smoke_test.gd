extends Node
## Headless smoke test for the Raider Camp vertical slice.
## Run: godot --headless --path godot_project res://tests/smoke_test.tscn
## Exit code 0 on pass, 1 on any failure.

var failures: Array[String] = []
var slice: Node2D

func _check(condition: bool, label: String) -> void:
    if condition:
        print("PASS  %s" % label)
    else:
        print("FAIL  %s" % label)
        failures.append(label)

func _ready() -> void:
    await _run()
    print("---")
    if failures.is_empty():
        print("SMOKE TEST PASSED")
        get_tree().quit(0)
    else:
        print("SMOKE TEST FAILED (%d): %s" % [failures.size(), ", ".join(failures)])
        get_tree().quit(1)

func _spawn_slice() -> void:
    slice = load("res://scenes/vertical_slice.tscn").instantiate()
    add_child(slice)
    await get_tree().process_frame
    await get_tree().process_frame

func _free_slice() -> void:
    if is_instance_valid(slice):
        slice.queue_free()
        await get_tree().process_frame

func _run() -> void:
    await _spawn_slice()
    _check(is_instance_valid(slice.player), "player spawned")
    _check(is_instance_valid(slice.guard), "guard spawned")
    _check(slice.player_health != null and slice.guard_health != null, "health components bound")
    _check(slice.player_quest != null and not slice.player_quest.completed, "quest present and incomplete")

    # Combat: kill the guard through the slice's own attack path.
    var guard_start: float = slice.guard_health.current_health
    slice.player.global_position = slice.guard.global_position - Vector2(30, 0)
    var swings := 0
    while is_instance_valid(slice.guard) and swings < 40:
        slice.player_health.heal(100.0)
        slice._player_attack()
        swings += 1
        await get_tree().create_timer(0.5).timeout
    _check(guard_start > 0.0, "guard started with health")
    _check(not is_instance_valid(slice.guard), "guard defeated within %d swings" % swings)
    _check(is_instance_valid(slice.pickup), "loot pickup dropped")
    _check(slice.player_quest.objectives.has("defeat_guard"), "quest has defeat_guard objective")

    # Loot: collect and complete the quest.
    if is_instance_valid(slice.pickup):
        slice.player.global_position = slice.pickup.global_position
        slice._collect_pickup()
    _check(not is_instance_valid(slice.pickup), "pickup consumed")
    _check(slice.player_quest.completed, "quest completed")

    # Persistence: save, rebuild world, load, verify state.
    _check(GMSaves.save_game("smoke_test"), "save_game succeeds")
    await _free_slice()
    await _spawn_slice()
    _check(is_instance_valid(slice.guard), "fresh world has guard before load")
    _check(GMSaves.load_game("smoke_test"), "load_game succeeds")
    await get_tree().process_frame
    slice._rebind_runtime_references()
    _check(not is_instance_valid(slice.guard), "destroyed guard stays absent after load")
    _check(slice.player_quest != null and slice.player_quest.completed, "quest completion restored")
    await _free_slice()
