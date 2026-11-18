extends Node
## Headless test: canon survives a checkpoint restore; the journal does not. That gap is the effect.
## Run: godot --headless --path godot_project res://tests/canon_test.tscn

const ROOT := "user://canon_test"
var failures: Array[String] = []
var changes: Array = []
var announced: Array = []
var _event := ""
var _info: Dictionary = {}

func _check(condition: bool, label: String) -> void:
    if condition:
        print("PASS  %s" % label)
    else:
        print("FAIL  %s" % label)
        failures.append(label)

func _put(name: String, data: Dictionary) -> void:
    GMFileUtil.write_atomic(ROOT.path_join(name), JSON.stringify(data).to_utf8_buffer())

func _state(version: int, title: String) -> void:
    _put("state.json", {"format": 1, "version": version, "values": {
        "text.camp_title": {"value": title, "old": "THE RAIDER CAMP", "retcon": "r_%04d" % version}}})

func _checkpoint(slot: String) -> String:
    _event = ""
    GMCheckpoints.request_checkpoint("pc", "canon", false, slot)
    var start := Time.get_ticks_msec()
    while _event.is_empty() and Time.get_ticks_msec() - start < 8000:
        await get_tree().process_frame
    return _event

func _ready() -> void:
    GMCheckpoints.file_dirs = ["user://canon_test_files/agents", "user://canon_test_files/director_memory"]
    GMCheckpoints.checkpoint_completed.connect(func(i: Dictionary) -> void: _event = "completed"; _info = i)
    GMCheckpoints.checkpoint_failed.connect(func(r: String) -> void: _event = "failed"; _info = {"reason": r})
    GMCanon.canon_changed.connect(func(k: String, o: Variant, n: Variant, r: String) -> void: changes.append([k, o, n, r]))
    GMDirector.announcement_created.connect(func(a: Dictionary) -> void:
        if str(a.category) == "canon":
            announced.append(str(a.message)))
    var pid := "t_canon_%d" % (Time.get_ticks_usec() % 1000000)
    GMProfiles.create_profile(pid, "Canon Test")
    GMProfiles.set_active(pid)
    await _run()
    GMProfiles.delete_profile(pid, true)
    GMFileUtil.remove_dir_recursive(ROOT)
    print("---")
    print("%d failure(s)" % failures.size())
    get_tree().quit(1 if failures.size() > 0 else 0)

func _run() -> void:
    var canon := GMCanon
    GMFileUtil.remove_dir_recursive(ROOT)
    _put("texts.json", {"format": 1, "texts": {"camp_title": "THE RAIDER CAMP", "guard_title": "the camp guard"}})
    canon.canon_root = ROOT
    canon.reload(false)
    canon.clear_journal()
    _check(canon.text("camp_title") == "THE RAIDER CAMP", "default text before any retcon")
    _check(canon.text("text.guard_title") == "the camp guard", "keys work with or without the text. prefix")
    _check(canon.text("missing", "fallback") == "fallback", "unknown keys use the fallback")

    var slice: Node2D = load("res://scenes/vertical_slice.tscn").instantiate()
    add_child(slice)
    await get_tree().process_frame
    _check(slice.title_label.text == "THE RAIDER CAMP", "slice title comes from canon")
    _check(canon.journal().size() == 1 and "The Raider Camp" in str(canon.journal()[0].text), "slice writes a journal note")

    _check(await _checkpoint("before") == "completed", "checkpoint before the retcon")
    var before: Dictionary = _info
    _check(before.providers.has("journal"), "journal is part of the checkpoint")

    # The GM approves a retcon. Python writes a new canon state. Play continues unchanged.
    _state(1, "THE RAIDERS CAMP")
    for i in 5:
        await get_tree().process_frame
    _check(canon.text("camp_title") == "THE RAIDER CAMP" and changes.is_empty(), "canon does not shift during play")
    _check(not canon.has_method("_process"), "no polling")
    # The shift happens across a save.
    _check(await _checkpoint("after") == "completed", "a save picks up the new canon")
    _check(changes.size() == 1 and changes[0][0] == "text.camp_title" and changes[0][1] == "THE RAIDER CAMP" and changes[0][2] == "THE RAIDERS CAMP", "canon_changed reports old and new")
    _check(changes[0][3] == "r_0001", "change names its retcon")
    _check(slice.title_label.text == "THE RAIDERS CAMP", "slice title follows canon at once")
    _check(announced.is_empty(), "retcons pass silently by default")
    canon.note("Returned to %s." % canon.text("camp_title"))
    _check(canon.journal().size() == 2, "journal grows")

    # Reload the earlier checkpoint: the journal goes back, the canon does not.
    _check(GMCheckpoints.restore_checkpoint(str(before.id)), "restore the checkpoint from before the retcon")
    _check(changes.size() == 1, "the restore re-reads canon without reporting a change that already happened")
    _check(canon.journal().size() == 1 and "The Raider Camp" in str(canon.journal()[0].text), "journal shows the old name again")
    _check(canon.text("camp_title") == "THE RAIDERS CAMP", "canon still says the new name after the restore")
    _check(slice.title_label.text == "THE RAIDERS CAMP", "the world agrees with canon, not with the journal")

    # Reality anchor: the same kind of change, announced openly.
    canon.reality_anchor = true
    _state(2, "THE RAIDERS' CAMP")
    _check(GMSaves.save_game("canon_test"), "save slot")
    _check(canon.text("camp_title") == "THE RAIDERS' CAMP", "a slot save also picks up canon")
    _check(announced.size() == 1 and "THE RAIDERS' CAMP" in announced[0], "reality anchor announces the change")
    canon.reality_anchor = false
    _check(not canon.reload(true), "an unchanged version emits nothing")

    # A retcon that leaves canon falls back to the original text.
    _put("state.json", {"format": 1, "version": 3, "values": {}})
    _check(GMSaves.load_game("canon_test"), "load slot")
    slice._rebind_runtime_references()
    _check(canon.text("camp_title") == "THE RAIDER CAMP" and changes[-1][2] == "THE RAIDER CAMP", "removed override falls back to the default")

    _check(canon._validate_journal({"entries": [{"text": "ok"}]}) and not canon._validate_journal({"entries": [5]}) and not canon._validate_journal({}), "journal validation")
    _check(GMUI.get_value("canon.journal.list").size() == canon.journal().size(), "journal list provider")
    _check(canon.default_root(false) == "user://content/canon", "export-safe default root")
    slice.queue_free()
    await get_tree().process_frame
