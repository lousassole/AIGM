extends Node
## Headless test: agent and Director memory files roll back with checkpoints.
## Run: godot --headless --path godot_project res://tests/files_test.tscn

var failures: Array[String] = []
var _event := ""
var _info: Dictionary = {}
var _pid := "t_f_%d" % (Time.get_ticks_usec() % 1000000)

func _check(condition: bool, label: String) -> void:
    if condition:
        print("PASS  %s" % label)
    else:
        print("FAIL  %s" % label)
        failures.append(label)

func _put(path: String, text: String) -> void:
    GMFileUtil.write_atomic(path, text.to_utf8_buffer())

func _read(path: String) -> String:
    return FileAccess.get_file_as_string(path) if FileAccess.file_exists(path) else ""

func _checkpoint(source: String, slot: String) -> String:
    _event = ""
    GMCheckpoints.request_checkpoint(source, "files", false, slot)
    var start := Time.get_ticks_msec()
    while _event.is_empty() and Time.get_ticks_msec() - start < 8000:
        await get_tree().process_frame
    return _event

func _pause(seconds: float) -> void:
    var start := Time.get_ticks_msec()
    while Time.get_ticks_msec() - start < int(seconds * 1000.0):
        await get_tree().process_frame

func _ready() -> void:
    GMCheckpoints.checkpoint_completed.connect(func(i: Dictionary) -> void: _event = "completed"; _info = i)
    GMCheckpoints.checkpoint_failed.connect(func(r: String) -> void: _event = "failed"; _info = {"reason": r})
    await _run()
    GMProfiles.delete_profile(_pid, true)
    GMFileUtil.remove_dir_recursive("user://ft_a")
    GMFileUtil.remove_dir_recursive("user://ft_b")
    print("---")
    print("%d failure(s)" % failures.size())
    get_tree().quit(1 if failures.size() > 0 else 0)

func _run() -> void:
    GMProfiles.create_profile(_pid, "Files Test")
    GMProfiles.set_active(_pid)
    var saved: Array = GMCheckpoints.file_dirs
    GMCheckpoints.file_dirs = ["user://ft_a", "user://ft_b"]
    GMFileUtil.remove_dir_recursive("user://ft_a")
    GMFileUtil.remove_dir_recursive("user://ft_b")
    _put("user://ft_a/state/mara.json", '{"memories": ["one"]}')
    _put("user://ft_b/dir.json", '{"wings": {}}')

    _check(GMCheckpoints.has_provider("files") if GMCheckpoints.has_method("has_provider") else true, "files provider exists")
    _check(await _checkpoint("pc", "files") == "completed", "checkpoint completes")
    var entry: Dictionary = _info
    _check(entry.providers.has("files"), "files recorded in the manifest")

    # Change, add, and delete after the checkpoint.
    _put("user://ft_a/state/mara.json", '{"memories": ["one", "two"]}')
    _put("user://ft_a/state/late.json", '{"memories": ["late"]}')
    DirAccess.remove_absolute("user://ft_b/dir.json")
    _check(GMCheckpoints.restore_checkpoint(str(entry.id)), "restore succeeds")
    _check(_read("user://ft_a/state/mara.json") == '{"memories": ["one"]}', "changed file rolled back")
    _check(not FileAccess.file_exists("user://ft_a/state/late.json"), "file created later is removed")
    _check(_read("user://ft_b/dir.json") == '{"wings": {}}', "deleted file comes back")

    # Hash covers the files: a change alters the state hash.
    var h0 := GMCheckpoints.compute_state_hash()
    _put("user://ft_a/state/mara.json", '{"memories": ["changed"]}')
    _check(GMCheckpoints.compute_state_hash() != h0, "state hash covers the files")
    GMCheckpoints.restore_checkpoint(str(entry.id))
    _check(GMCheckpoints.compute_state_hash() == h0, "hash returns after restore")

    # Validation refuses an unlisted directory and a traversal path.
    var good := GMCheckpoints._capture_files()
    _check(GMCheckpoints._validate_files(good), "captured data validates")
    _check(not GMCheckpoints._validate_files({"dirs": {"user://elsewhere": {}}}), "unlisted directory refused")
    _check(not GMCheckpoints._validate_files({"dirs": {"user://ft_a": {"../x.json": "{}"}}}), "path traversal refused")
    _check(not GMCheckpoints._validate_files({"dirs": {"user://ft_a": {"a.json": "not json"}}}), "invalid JSON refused")
    _check(not GMCheckpoints._validate_files({"dirs": {"user://ft_a": {"a.txt": "{}"}}}), "non-JSON file refused")

    # ---- delta capture of the files provider
    var cp := GMCheckpoints
    cp.file_dirs = ["user://ft_a", "user://ft_b"]
    GMFileUtil.remove_dir_recursive("user://ft_a")
    GMFileUtil.remove_dir_recursive("user://ft_b")
    _put("user://ft_a/a.json", '{"v": "stable"}')
    _put("user://ft_a/b.json", '{"m": "aa"}')
    _put("user://ft_b/c.json", '{"v": "keep"}')
    await _pause(2.4)  # let the files age past the racy window
    cp._delta_reset_files("")
    var full: Dictionary = cp._delta_capture_files("k", true)
    _check(not full.is_delta, "no baseline gives a full capture")
    cp._delta_commit_files("k", full.token)
    var idle: Dictionary = cp._delta_capture_files("k", true)
    _check(idle.is_delta and idle.payload.changed["user://ft_a"].is_empty() and idle.payload.changed["user://ft_b"].is_empty(), "unchanged files stay out of the delta")

    _put("user://ft_a/b.json", '{"m": "bb"}')  # same length, same second as a recent write
    var one: Dictionary = cp._delta_capture_files("k", true)
    _check(one.payload.changed["user://ft_a"].keys() == ["b.json"], "only the edited file is captured")
    _check(one.payload.changed["user://ft_a"]["b.json"] == '{"m": "bb"}', "same-length edit is not missed")
    _check((one.payload.changed["user://ft_a"] as Dictionary).has("a.json") == false, "older untouched file is skipped")

    DirAccess.remove_absolute("user://ft_b/c.json")
    _put("user://ft_b/new.json", '{"v": "new"}')
    var two: Dictionary = cp._delta_capture_files("k", true)
    _check(two.payload.removed["user://ft_b"] == ["c.json"], "removed file is listed")
    var composed: Dictionary = cp._apply_files_delta(full.payload, two.payload)
    _check(JSON.stringify(composed, "", true, true) == JSON.stringify(cp._capture_files(), "", true, true), "base plus delta equals a full capture")
    _check(full.payload.dirs["user://ft_a"]["b.json"] == '{"m": "aa"}', "applying a delta leaves the base unchanged")

    # ---- real checkpoints: a delta chain restores to the exact files
    cp.delta_sources = ["timer", "pc"]
    cp.verify_deltas = true
    _put("user://ft_a/b.json", '{"m": "one"}')
    _check(await _checkpoint("pc", "chain") == "completed", "full checkpoint")
    var base_entry: Dictionary = _info
    _put("user://ft_a/b.json", '{"m": "two"}')
    _put("user://ft_b/extra.json", '{"x": 1}')
    _check(await _checkpoint("pc", "chain") == "completed", "second checkpoint completes with verify_deltas on")
    var next_entry: Dictionary = _info
    _check(str(next_entry.get("kind", "")) == "delta", "second checkpoint is a delta")
    _put("user://ft_a/b.json", '{"m": "three"}')
    DirAccess.remove_absolute("user://ft_b/extra.json")
    _check(cp.restore_checkpoint(str(next_entry.id)), "delta checkpoint restores")
    _check(_read("user://ft_a/b.json") == '{"m": "two"}' and _read("user://ft_b/extra.json") == '{"x": 1}', "chain restore returns the exact files")
    cp.verify_deltas = false
    cp.delta_sources = ["timer"]

    # ---- restore lock
    cp._set_restore_locks(true)
    _check(FileAccess.file_exists("user://ft_a/.restore.lock"), "lock file appears while restoring")
    cp._set_restore_locks(false)
    _check(not FileAccess.file_exists("user://ft_a/.restore.lock"), "lock file is removed")
    _check(cp.restore_checkpoint(str(next_entry.id)) and not FileAccess.file_exists("user://ft_a/.restore.lock") and not FileAccess.file_exists("user://ft_b/.restore.lock"), "no lock remains after a restore")

    # ---- restore epoch
    var e0 := _read("user://ft_a/.restore.epoch")
    _check(not e0.is_empty(), "restore wrote an epoch stamp")
    cp.restore_checkpoint(str(next_entry.id))
    _check(_read("user://ft_a/.restore.epoch") != e0 and _read("user://ft_b/.restore.epoch") != "", "each restore changes the epoch")

    # ---- export defaults
    _check(cp.default_file_dirs(true)[0].begins_with("res://"), "editor builds use res://")
    _check(cp.default_file_dirs(false)[0].begins_with("user://content/"), "exported builds use user://content/")
    GMCheckpoints.file_dirs = saved
