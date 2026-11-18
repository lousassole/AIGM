extends Node
## Headless test for GMDirectorLink: observation batches out, validated decisions in.
## Run: godot --headless --path godot_project res://tests/director_link_test.tscn

var failures: Array[String] = []
var announcements: Array = []
var requested: Array = []
var refused: Array = []
var reports: Array = []
var bad_files: Array = []
const ROOT := "user://dlt"

func _check(condition: bool, label: String) -> void:
    if condition:
        print("PASS  %s" % label)
    else:
        print("FAIL  %s" % label)
        failures.append(label)

func _ready() -> void:
    GMDirector.announcement_created.connect(func(a: Dictionary) -> void:
        if str(a.category) == "reasoned":
            announcements.append(a))
    GMDirector.director_action_requested.connect(func(a: Dictionary) -> void: requested.append(a))
    GMDirector.director_action_rejected.connect(func(a: Dictionary, _r: String) -> void: refused.append(a))
    GMDirectorLink.decision_applied.connect(func(r: Dictionary) -> void: reports.append(r))
    GMDirectorLink.decision_rejected.connect(func(f: String, _r: String) -> void: bad_files.append(f))
    _run()
    GMFileUtil.remove_dir_recursive(ROOT)
    print("---")
    print("%d failure(s)" % failures.size())
    get_tree().quit(1 if failures.size() > 0 else 0)

func _write(name: String, text: String) -> void:
    GMFileUtil.write_atomic(ROOT.path_join("outbox").path_join(name), text.to_utf8_buffer())

func _run() -> void:
    var link := GMDirectorLink
    link.enabled = false  # drive flush and poll by hand
    GMFileUtil.remove_dir_recursive(ROOT)
    link.bridge_root = ROOT
    link._buffer.clear()
    link.enabled = true
    GMEvents.publish(&"quest.completed", {"quest_id": "q1", "objective": "the bridge"})
    GMEvents.publish(&"director.announcement", {"message": "echo"})
    link.enabled = false
    _check(link.pending_observations() == 1, "director events are not buffered")
    _check(link.flush() == "" and link.pending_observations() == 1, "no inbox folder means nothing is written")

    DirAccess.make_dir_recursive_absolute(ROOT.path_join("inbox"))
    var name := link.flush()
    _check(name.begins_with("batch_") and name.ends_with(".json"), "batch file written")
    var batch: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(ROOT.path_join("inbox").path_join(name)))
    _check(int(batch.format) == 1 and batch.observations.size() == 1, "batch holds the observation")
    _check(str(batch.observations[0].event) == "quest.completed", "observation names its event")
    _check(batch.director_state.permissions.has("propose_quest"), "batch carries live director permissions")
    _check(link.pending_observations() == 0 and link.flush() == "", "buffer clears after a flush")

    for i in 55:
        link._on_event(&"tick.event", {"i": i})
        link.flush()
    _check(link._list(ROOT.path_join("inbox"), "batch_").size() <= GMTuning.integer("director.max_inbox_files"), "inbox is capped when nobody thinks")

    var decision := {"format": 1, "id": "dec_000001", "mode": "reasoned",
        "announcements": [{"message": "The river remembers."}, {"message": ""}],
        "actions": [{"type": "propose_quest", "payload": {"title": "Rebuild"}, "reason": "history"},
                    {"type": "modify_world", "payload": {"flood": true}},
                    {"type": "delete_everything", "payload": {}}]}
    _write("dec_000001.json", JSON.stringify(decision))
    _write("dec_000002.json.tmp", "{}")
    _check(link.poll() == 1, "one decision applied")
    _check(announcements.size() == 1 and str(announcements[0].message) == "The river remembers.", "announcement goes through GMDirector")
    _check(requested.size() == 1 and str(requested[0].type) == "propose_quest", "permitted action is requested")
    _check(str(requested[0].payload.decision) == "dec_000001", "action carries its decision id")
    _check(refused.size() == 1 and str(refused[0].type) == "modify_world", "GMDirector refuses an unpermitted action")
    _check(reports[0].skipped.has("action") and reports[0].skipped.has("announcement"), "unknown type and empty message are skipped")
    _check(not FileAccess.file_exists(ROOT.path_join("outbox/dec_000001.json")), "applied decision is removed")
    _check(FileAccess.file_exists(ROOT.path_join("outbox/dec_000002.json.tmp")), "partial files are ignored")

    _write("dec_000003.json", "not json")
    _write("dec_000004.json", JSON.stringify({"format": 1, "id": "x", "announcements": [], "actions": []}))
    _check(link.poll() == 0 and bad_files.size() == 2, "invalid decisions are rejected")
    _check(link._list(ROOT.path_join("outbox"), "dec_").is_empty(), "rejected decisions are removed")

    GMDirector.set_gm_override(true)
    _write("dec_000005.json", JSON.stringify({"format": 1, "id": "dec_000005", "announcements": [],
        "actions": [{"type": "propose_quest", "payload": {}}]}))
    link.poll()
    _check(requested.size() == 1 and reports[-1].refused == ["propose_quest"], "GM override blocks reasoned actions")
    GMDirector.set_gm_override(false)

    _check(link.default_root(true) == "res://content/director" and link.default_root(false) == "user://content/director", "export-safe default roots")
