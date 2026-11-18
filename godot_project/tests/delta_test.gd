extends Node
## Headless test for delta checkpoints.
## Run: godot --headless --path godot_project res://tests/delta_test.tscn

var failures: Array[String] = []
var slice: Node2D
var _event := ""
var _info: Dictionary = {}
var _reason := ""
var _pid := "t_d_%d" % (Time.get_ticks_usec() % 1000000)

func _check(condition: bool, label: String) -> void:
    if condition:
        print("PASS  %s" % label)
    else:
        print("FAIL  %s" % label)
        failures.append(label)

func _ready() -> void:
    # Keep restores away from the real project folders.
    GMClock.running = false  # time passing is a real change; exactness checks need it still
    GMCheckpoints.file_dirs = ["user://delta_test_files/agents", "user://delta_test_files/director_memory"]
    GMCheckpoints.checkpoint_completed.connect(func(i: Dictionary) -> void: _event = "completed"; _info = i)
    GMCheckpoints.checkpoint_skipped.connect(func(i: Dictionary) -> void: _event = "skipped"; _info = i)
    GMCheckpoints.checkpoint_failed.connect(func(r: String) -> void: _event = "failed"; _reason = r)
    GMCheckpoints.restore_failed.connect(func(r: String) -> void: _reason = r)
    await _run()
    GMProfiles.delete_profile(_pid, true)
    print("---")
    if failures.is_empty():
        print("DELTA TEST PASSED")
        get_tree().quit(0)
    else:
        print("DELTA TEST FAILED (%d): %s" % [failures.size(), ", ".join(failures)])
        get_tree().quit(1)

func _checkpoint(source: String, label: String = "", pinned: bool = false, slot: String = "auto") -> String:
    _event = ""
    GMCheckpoints.request_checkpoint(source, label, pinned, slot)
    var start := Time.get_ticks_msec()
    while _event.is_empty() and Time.get_ticks_msec() - start < 8000:
        await get_tree().process_frame
    return _event

func _comp(node: Node, type: String) -> GMRuntimeComponent:
    for child in node.get_children():
        if child is GMEntityRuntime:
            return (child as GMEntityRuntime).get_component_by_type(type)
    return null

func _timer() -> String:
    return await _checkpoint("timer")

func _restore_and_hash(id: String) -> String:
    if not GMCheckpoints.restore_checkpoint(id):
        return "restore failed: %s" % _reason
    await get_tree().process_frame
    return GMCheckpoints.compute_state_hash()

func _run() -> void:
    GMProfiles.create_profile(_pid, "Delta")
    GMProfiles.set_active(_pid)
    slice = load("res://scenes/vertical_slice.tscn").instantiate()
    add_child(slice)
    await get_tree().process_frame
    await get_tree().process_frame
    slice.process_mode = Node.PROCESS_MODE_DISABLED
    GMCheckpoints.verify_deltas = true
    GMCheckpoints.max_unpinned = 30
    GMCheckpoints.delta_max_chain = 30
    var hashes: Dictionary = {}   # checkpoint id -> live state hash when taken
    GMSchedules.refresh()  # the guard follows the raider routine; plan it now, as a restore will
    await get_tree().process_frame

    # ---- chain start and first deltas
    _check(await _timer() == "completed" and str(_info.kind) == "full", "first timer checkpoint is full")
    var full_info := _info
    hashes[str(_info.id)] = GMCheckpoints.compute_state_hash()
    slice.player.global_position += Vector2(10, 5)
    _check(await _timer() == "completed" and str(_info.kind) == "delta", "second timer checkpoint is a delta")
    _check(_info.delta_providers == ["entities", "files"] and str(_info.base) == str(full_info.id), "delta names its base and provider")
    _check(int(_info.raw_bytes) < int(full_info.raw_bytes), "delta is smaller than the full checkpoint (%d < %d)" % [int(_info.raw_bytes), int(full_info.raw_bytes)])
    _check(str(_info.state_hash) == GMCheckpoints.compute_state_hash(), "delta state hash equals the live full hash")
    hashes[str(_info.id)] = str(_info.state_hash)
    _check(await _timer() == "skipped", "unchanged world skips a delta")

    # ---- each kind of change is tracked (verify_deltas fails the capture if one is missed)
    var guard_health := _comp(slice.guard, "health") as GMHealthComponent
    guard_health.apply_damage(5.0)
    _check(await _timer() == "completed", "health change tracked")
    hashes[str(_info.id)] = str(_info.state_hash)
    var inventory := slice.player_inventory as GMInventoryComponent
    inventory.add_item({"id": "delta_test_item", "weight": 0.1})
    _check(await _timer() == "completed", "inventory add tracked")
    hashes[str(_info.id)] = str(_info.state_hash)
    inventory.remove_item("delta_test_item")
    _check(await _timer() == "completed", "inventory remove tracked")
    hashes[str(_info.id)] = str(_info.state_hash)
    var machine := _comp(slice.guard, "state_machine") as GMStateMachineComponent
    if machine != null:
        machine.transition_to("pursue" if machine.current_state != "pursue" else "patrol")
        _check(await _timer() == "completed", "state machine change tracked")
        hashes[str(_info.id)] = str(_info.state_hash)
    var pickup := GMWorld.spawn_entity(slice.PICKUP_SCENE, slice, "delta_loot", {}, {}, {})
    pickup.set_meta("gm_item", {"id": "coin", "count": 1})
    _check(await _timer() == "completed", "spawned entity tracked")
    hashes[str(_info.id)] = str(_info.state_hash)
    pickup.get_meta("gm_item")["count"] = 2
    _check(await _timer() == "completed", "in-place edit of gm_item tracked")
    hashes[str(_info.id)] = str(_info.state_hash)
    GMWorld.despawn_entity(pickup)
    _check(await _timer() == "completed", "despawned entity tracked")
    hashes[str(_info.id)] = str(_info.state_hash)
    var deltas_before_gm := GMCheckpoints.list_checkpoints("", "auto").size()

    # ---- the guard: an untracked change is caught
    var player_health := slice.player_health as GMHealthComponent
    player_health.current_health -= 3.0   # bypasses mark_changed on purpose
    var untracked := await _timer()
    _check(untracked == "failed" and _reason.contains("not tracked"), "verify mode catches an untracked mutation")
    player_health.mark_changed()
    _check(await _timer() == "completed", "same change succeeds once marked")
    hashes[str(_info.id)] = str(_info.state_hash)

    # ---- restore through the chain
    var chain_ids: Array = []
    for entry in GMCheckpoints.list_checkpoints("", "auto"):
        chain_ids.append(str(entry.id))
    _check(chain_ids.size() == deltas_before_gm + 1 and chain_ids.size() >= 9, "chain holds %d checkpoints" % chain_ids.size())
    var latest_id: String = chain_ids[chain_ids.size() - 1]
    slice.player.global_position += Vector2(400, 400)
    _check(await _restore_and_hash(latest_id) == hashes[latest_id], "restore from newest delta reproduces its state")
    var middle_id: String = chain_ids[3]
    _check(await _restore_and_hash(middle_id) == hashes[middle_id], "restore from a middle delta reproduces its state")
    _check(await _restore_and_hash(chain_ids[0]) == hashes[chain_ids[0]], "restore from the full base reproduces its state")
    _check(await _timer() == "completed" and str(_info.kind) == "full", "first checkpoint after a restore is full")

    # ---- full requests and limits
    slice.player.global_position += Vector2(2, 0)
    _check(await _checkpoint("pc", "manual", false, "auto") == "completed" and str(_info.kind) == "full", "player checkpoint is always full")
    slice.player.global_position += Vector2(2, 0)
    _check(await _checkpoint("timer", "", true, "auto") == "completed" and str(_info.kind) == "full", "pinned checkpoint is always full")
    GMCheckpoints.delta_max_chain = 3
    var kinds: Array = []
    for i in 5:
        slice.player.global_position += Vector2(1, 0)
        await _timer()
        kinds.append(str(_info.kind))
    _check(kinds == ["delta", "delta", "full", "delta", "delta"], "chain limit starts a new full checkpoint (%s)" % str(kinds))
    GMCheckpoints.delta_max_chain = 30
    GMCheckpoints.delta_enabled = false
    slice.player.global_position += Vector2(1, 0)
    _check(await _timer() == "completed" and str(_info.kind) == "full", "delta_enabled=false forces full checkpoints")
    GMCheckpoints.delta_enabled = true

    # ---- chains survive pruning and refuse unsafe deletes
    GMCheckpoints.max_unpinned = 4
    for i in 6:
        slice.player.global_position += Vector2(1, 0)
        await _timer()
    var kept := GMCheckpoints.list_checkpoints("", "auto")
    var ids := {}
    for entry in kept:
        ids[str(entry.id)] = true
    var complete := true
    for entry in kept:
        if str(entry.get("kind", "full")) == "delta" and not ids.has(str(entry.base)):
            complete = false
    _check(complete, "pruning never removes a base that a kept delta needs")
    var newest: Dictionary = kept[kept.size() - 1]
    _check(await _restore_and_hash(str(newest.id)) != "", "newest checkpoint restores after pruning")
    var base_with_children := ""
    for entry in kept:
        if str(entry.get("kind", "full")) == "delta":
            base_with_children = str(entry.base)
            break
    if base_with_children != "":
        _check(not GMCheckpoints.delete_checkpoint(base_with_children, true), "deleting a base with dependents is refused")

    # ---- corruption in the middle of a chain
    GMCheckpoints.max_unpinned = 30
    await _timer()   # full after the restore above
    for i in 3:
        slice.player.global_position += Vector2(3, 0)
        await _timer()
    var list := GMCheckpoints.list_checkpoints("", "auto")
    var tip: Dictionary = list[list.size() - 1]
    var mid: Dictionary = list[list.size() - 2]
    _check(str(tip.kind) == "delta" and str(mid.kind) == "delta", "test chain has two deltas")
    var path := GMProfiles.profile_path(_pid, "checkpoints/auto/%s.gmcp" % mid.id)
    var bytes := FileAccess.get_file_as_bytes(path)
    bytes[bytes.size() / 2] = (bytes[bytes.size() / 2] + 1) % 256
    var writer := FileAccess.open(path, FileAccess.WRITE)
    writer.store_buffer(bytes)
    writer.close()
    var hash_before := GMCheckpoints.compute_state_hash()
    _check(not GMCheckpoints.restore_checkpoint(str(tip.id)), "corrupt link blocks restore of a later delta")
    _check(GMCheckpoints.compute_state_hash() == hash_before, "blocked chain restore changes nothing")
    _check(_reason.contains("checksum"), "failure names the checksum problem")

    # ---- deleting the newest delta drops the chain
    var fresh_tip := GMCheckpoints.list_checkpoints("", "auto")
    var last: Dictionary = fresh_tip[fresh_tip.size() - 1]
    _check(GMCheckpoints.delete_checkpoint(str(last.id), true), "newest checkpoint can be deleted")
    slice.player.global_position += Vector2(1, 1)
    _check(await _timer() == "completed" and str(_info.kind) == "full", "chain restarts with a full checkpoint after a delete")
