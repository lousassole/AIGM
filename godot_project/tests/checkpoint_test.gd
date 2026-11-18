extends Node
## Headless test for character profiles and checkpoints.
## Run: godot --headless --path godot_project res://tests/checkpoint_test.tscn
## Exit code 0 on pass, 1 on any failure.

var failures: Array[String] = []
var slice: Node2D
var _event := ""
var _info: Dictionary = {}
var _completed := 0
var _gate_ok := true
var _extra_counter := 0
var _pid_a := "t_a_%d" % (Time.get_ticks_usec() % 1000000)
var _pid_b := "t_b_%d" % (Time.get_ticks_usec() % 1000000)

func _check(condition: bool, label: String) -> void:
    if condition:
        print("PASS  %s" % label)
    else:
        print("FAIL  %s" % label)
        failures.append(label)

func _ready() -> void:
    # Keep restores away from the real project folders.
    GMClock.running = false  # time passing is a real change; exactness checks need it still
    GMCheckpoints.file_dirs = ["user://checkpoint_test_files/agents", "user://checkpoint_test_files/director_memory"]
    GMCheckpoints.checkpoint_completed.connect(func(i: Dictionary) -> void: _event = "completed"; _info = i; _completed += 1)
    GMCheckpoints.checkpoint_skipped.connect(func(i: Dictionary) -> void: _event = "skipped"; _info = i)
    GMCheckpoints.checkpoint_failed.connect(func(r: String) -> void: _event = "failed"; _info = {"reason": r})
    await _run()
    GMProfiles.delete_profile(_pid_a, true)
    GMProfiles.delete_profile(_pid_b, true)
    print("---")
    if failures.is_empty():
        print("CHECKPOINT TEST PASSED")
        get_tree().quit(0)
    else:
        print("CHECKPOINT TEST FAILED (%d): %s" % [failures.size(), ", ".join(failures)])
        get_tree().quit(1)

func _wait(timeout_ms: int = 8000) -> String:
    var start := Time.get_ticks_msec()
    while _event.is_empty() and Time.get_ticks_msec() - start < timeout_ms:
        await get_tree().process_frame
    return _event

func _checkpoint(source: String, label: String = "", pinned: bool = false, slot: String = "") -> String:
    _event = ""
    GMCheckpoints.request_checkpoint(source, label, pinned, slot)
    return await _wait()

func _spawn_slice() -> void:
    slice = load("res://scenes/vertical_slice.tscn").instantiate()
    add_child(slice)
    await get_tree().process_frame
    await get_tree().process_frame
    slice.process_mode = Node.PROCESS_MODE_DISABLED  # freeze simulation so hashes are comparable

func _extra_capture() -> Dictionary:
    return {"counter": _extra_counter}

func _extra_restore(data: Dictionary) -> bool:
    _extra_counter = int(data.counter)
    return true

func _gate_validate(_data: Dictionary) -> bool:
    return _gate_ok

func _run() -> void:
    # ---- profiles
    _check(not GMProfiles.create_profile("Bad Id!"), "invalid profile id rejected")
    _check(not GMProfiles.create_profile("../escape"), "path traversal id rejected")
    _check(GMProfiles.create_profile(_pid_a, "Character A", {"class": "ranger"}), "create profile A")
    _check(GMProfiles.create_profile(_pid_b, "Character B"), "create profile B")
    _check(not GMProfiles.create_profile(_pid_a), "duplicate profile rejected")
    _check(GMProfiles.set_active(_pid_a), "activate profile A")
    _check(GMProfiles.get_active_id() == _pid_a, "active profile reported")
    _check(not GMProfiles.delete_profile(_pid_b), "delete without confirm refused")

    await _spawn_slice()

    # ---- round trip
    var h0 := GMCheckpoints.compute_state_hash()
    _check(h0 != "", "baseline state hash computes (all values serialisable)")
    _check(await _checkpoint("pc", "round trip", true) == "completed", "pc checkpoint completes")
    var cp_main: Dictionary = _info
    _check(str(cp_main.state_hash) == h0, "checkpoint state hash equals live hash")
    _check(cp_main.providers == ["entities", "director", "files", "journal", "npc_control", "clock", "schedules", "quests", "regions"], "manifest lists providers")
    print("      sizes: raw=%d stored=%d capture=%dus worker=%dus" % [cp_main.raw_bytes, cp_main.stored_bytes, GMCheckpoints.stats.capture_usec, GMCheckpoints.stats.worker_usec])

    var announce_count := GMDirector.announcements.size()
    slice.player.global_position += Vector2(120, 40)
    GMWorld.despawn_entity(slice.guard)
    GMDirector.create_announcement("mutation", "test")
    await get_tree().process_frame
    var h1 := GMCheckpoints.compute_state_hash()
    _check(h1 != h0, "mutation changes state hash")
    _check(GMCheckpoints.restore_checkpoint(str(cp_main.id)), "restore succeeds")
    await get_tree().process_frame
    slice._rebind_runtime_references()
    _check(GMCheckpoints.compute_state_hash() == h0, "restored state hash equals original")
    _check(is_instance_valid(slice.guard), "guard is back after restore")
    _check(GMDirector.announcements.size() == announce_count, "director announcements restored (%d)" % announce_count)

    # re-capture after restore must match the first checkpoint exactly
    _check(await _checkpoint("gm", "after restore", false, "verify") == "completed", "post-restore checkpoint completes")
    _check(str(_info.state_hash) == str(cp_main.state_hash), "post-restore checkpoint identical to original")

    # ---- timer skip
    GMCheckpoints.max_unpinned = 3
    _check(await _checkpoint("timer") == "completed", "first timer checkpoint writes")
    _check(await _checkpoint("timer") == "skipped", "unchanged timer checkpoint skips")
    slice.player.global_position += Vector2(1, 0)
    _check(await _checkpoint("timer") == "completed", "changed state writes again")

    # ---- pruning and pinning
    for i in 5:
        slice.player.global_position += Vector2(1, 0)
        await _checkpoint("pc", "prune %d" % i, i == 0, "prune")
    var prune_list := GMCheckpoints.list_checkpoints("", "prune")
    var pinned_count := 0
    for e in prune_list:
        if bool(e.pinned):
            pinned_count += 1
    _check(pinned_count == 1, "pinned checkpoint survives pruning")
    _check(prune_list.size() == 4, "unpinned checkpoints capped at 3 plus 1 pinned (got %d)" % prune_list.size())

    # ---- coalescing
    var before := _completed
    GMCheckpoints.request_checkpoint("pc", "a", false, "coalesce")
    GMCheckpoints.request_checkpoint("pc", "b", false, "coalesce")
    GMCheckpoints.request_checkpoint("gm", "c", true, "coalesce")
    GMCheckpoints.request_checkpoint("pc", "d", false, "coalesce")
    var start := Time.get_ticks_msec()
    while (GMCheckpoints.is_busy() or _completed - before < 2) and Time.get_ticks_msec() - start < 8000:
        await get_tree().process_frame
    var coalesced := GMCheckpoints.list_checkpoints("", "coalesce")
    _check(coalesced.size() == 2, "four same-slot requests coalesce into two checkpoints (got %d)" % coalesced.size())
    _check(coalesced.size() == 2 and bool(coalesced[1].pinned) and str(coalesced[1].source) == "gm", "coalesced request keeps pin and highest-priority source")

    # ---- corruption leaves the world untouched
    _check(await _checkpoint("pc", "corrupt me", false, "corrupt") == "completed", "checkpoint for corruption test")
    var corrupt_entry: Dictionary = _info
    var path := GMProfiles.profile_path(_pid_a, "checkpoints/corrupt/%s.gmcp" % corrupt_entry.id)
    var bytes := FileAccess.get_file_as_bytes(path)
    bytes[bytes.size() / 2] = (bytes[bytes.size() / 2] + 1) % 256
    var writer := FileAccess.open(path, FileAccess.WRITE)
    writer.store_buffer(bytes)
    writer.close()
    slice.player.global_position += Vector2(7, 7)
    var h_before_bad := GMCheckpoints.compute_state_hash()
    _check(not GMCheckpoints.restore_checkpoint(str(corrupt_entry.id)), "corrupted checkpoint refuses to restore")
    _check(GMCheckpoints.compute_state_hash() == h_before_bad, "failed restore leaves world untouched")

    # ---- extra provider appears in manifest; missing provider blocks restore
    GMCheckpoints.register_provider("extra", _extra_capture, _extra_restore)
    _extra_counter = 41
    _check(await _checkpoint("pc", "with extra", false, "extra") == "completed", "checkpoint with extra provider")
    var extra_entry: Dictionary = _info
    _check(extra_entry.providers.has("extra"), "extra provider recorded in manifest")
    _extra_counter = 99
    _check(GMCheckpoints.restore_checkpoint(str(extra_entry.id)) and _extra_counter == 41, "extra provider state restored")
    GMCheckpoints.unregister_provider("extra")
    var h_mid := GMCheckpoints.compute_state_hash()
    _check(not GMCheckpoints.restore_checkpoint(str(extra_entry.id)), "restore blocked when a needed provider is missing")
    _check(GMCheckpoints.compute_state_hash() == h_mid, "blocked restore changes nothing")

    # ---- validation gate runs before any change
    GMCheckpoints.register_provider("gate", func() -> Dictionary: return {"ok": true}, func(_d: Dictionary) -> bool: return true, _gate_validate)
    _check(await _checkpoint("pc", "gate", false, "gate") == "completed", "checkpoint with validating provider")
    var gate_entry: Dictionary = _info
    slice.player.global_position += Vector2(33, 0)
    var h_gate := GMCheckpoints.compute_state_hash()
    _gate_ok = false
    _check(not GMCheckpoints.restore_checkpoint(str(gate_entry.id)), "provider validation rejects restore")
    _check(GMCheckpoints.compute_state_hash() == h_gate, "rejected restore changes nothing")
    GMCheckpoints.unregister_provider("gate")

    # ---- profile isolation
    _check(GMCheckpoints.list_checkpoints(_pid_a).size() > 0, "profile A has checkpoints")
    _check(GMCheckpoints.list_checkpoints(_pid_b).size() == 0, "profile B has none")
    _check(not GMCheckpoints.restore_checkpoint(str(cp_main.id), _pid_b), "profile B cannot restore profile A checkpoint")
    GMProfiles.set_active(_pid_b)
    _check(await _checkpoint("pc", "b only") == "completed", "checkpoint under profile B")
    _check(GMCheckpoints.list_checkpoints(_pid_a, "manual").size() == 1 and GMCheckpoints.list_checkpoints(_pid_b, "manual").size() == 1, "each profile keeps its own manual slot")
    _check(GMProfiles.delete_profile(_pid_b, true), "delete profile B with confirm")
    _check(not DirAccess.dir_exists_absolute(GMProfiles.profile_path(_pid_b)), "profile B directory removed")
    GMProfiles.set_active(_pid_a)
    _check(GMCheckpoints.list_checkpoints(_pid_a).size() > 0, "profile A unaffected by deleting B")
    slice.queue_free()
