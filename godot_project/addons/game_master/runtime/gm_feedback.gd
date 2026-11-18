extends Node
## The player's out-of-character channel to the GM and the World Director (see docs/FEEDBACK.md).
## Bug reports, issues, questions, requests, and ideas go to <feedback_root>/inbox/ with context.
## They live outside checkpoints, so restoring a save never erases a report. The Director also
## sees each one as a player.feedback event. GM replies arrive in <feedback_root>/replies/ and
## appear in game as an announcement.

signal submitted(item: Dictionary)
signal reply_received(reply: Dictionary)

const FORMAT := 1
const KINDS := ["bug", "issue", "question", "request", "idea"]
## Chat prefixes that address the GM instead of the world.
const PREFIXES := {"/bug ": "bug", "/issue ": "issue", "/ask ": "question", "/gm ": "question", "/request ": "request", "/idea ": "idea"}

var feedback_root: String = ("res://content/" if OS.has_feature("editor") else "user://content/") + "feedback"
var poll_interval_sec := 0.0  # feedback.poll_seconds, set at start
var _since := 0.0
var _seq := 0

## If line starts with a feedback prefix, submit it and return the id. Otherwise return "".
func _ready() -> void:
    poll_interval_sec = GMTuning.number("feedback.poll_seconds")

func from_chat(line: String) -> String:
    var text := line.strip_edges()
    for prefix in PREFIXES:
        if text.begins_with(prefix):
            return submit(PREFIXES[prefix], text.substr(prefix.length()))
    return ""

## Send a message to the GM. Returns its id, or "" when it was refused.
func submit(kind: String, text: String) -> String:
    var clean := text.strip_edges().left(GMTuning.integer("feedback.max_text"))
    if not KINDS.has(kind) or clean.is_empty():
        return ""
    _seq = (_seq + 1) % 1000000
    var id := "fb_%d_%06d" % [int(Time.get_unix_time_from_system() * 1000.0), _seq]
    var item := {"format": FORMAT, "id": id, "kind": kind, "text": clean, "created_unix": Time.get_unix_time_from_system(),
        "context": _context()}
    var inbox := feedback_root.path_join("inbox")
    DirAccess.make_dir_recursive_absolute(inbox)
    if GMFileUtil.write_atomic(inbox.path_join(id + ".json"), JSON.stringify(item).to_utf8_buffer()) != OK:
        return ""
    GMEvents.publish(&"player.feedback", {"id": id, "kind": kind, "text": clean.left(GMTuning.integer("feedback.event_preview"))})
    submitted.emit(item)
    return id

## What the GM needs to reproduce a problem: where, when, which build, what just happened.
func _context() -> Dictionary:
    var ctx := {"version": str(ProjectSettings.get_setting("application/config/version", "")),
        "scene": str(get_tree().current_scene.scene_file_path) if get_tree().current_scene != null else "",
        "profile": GMProfiles.get_active_id(),
        "recent_events": []}
    var agents := get_node_or_null("/root/GMAgents")
    if agents != null and is_instance_valid(agents.player):
        ctx["player_position"] = [snappedf(agents.player.global_position.x, 0.1), snappedf(agents.player.global_position.y, 0.1)]
    for event in GMEvents.history.slice(-GMTuning.integer("feedback.context_events")):
        if not str(event.name).begins_with("player.feedback"):
            ctx.recent_events.append(str(event.name))
    var latest: Dictionary = GMCheckpoints.latest() if GMCheckpoints.has_method("latest") else {}
    if not latest.is_empty():
        ctx["latest_checkpoint"] = str(latest.get("id", ""))
    return ctx

## Deliver GM replies. Returns how many arrived.
func poll() -> int:
    var dir := DirAccess.open(feedback_root.path_join("replies"))
    if dir == null:
        return 0
    var count := 0
    var names := Array(dir.get_files())
    names.sort()
    for file_name in names:
        if not str(file_name).ends_with(".json"):
            continue
        var path := feedback_root.path_join("replies").path_join(str(file_name))
        var parser := JSON.new()
        var ok := parser.parse(FileAccess.get_file_as_string(path)) == OK
        DirAccess.remove_absolute(path)
        if not ok or not (parser.data is Dictionary) or not (parser.data.get("reply") is String):
            continue
        var reply: Dictionary = parser.data
        var message := "GM: %s" % str(reply.reply).left(GMTuning.integer("feedback.reply_max"))
        var director := get_node_or_null("/root/GMDirector")
        if director != null:
            director.create_announcement(message, "gm_reply", {"feedback": str(reply.get("id", ""))})
        reply_received.emit(reply)
        count += 1
    return count

func _process(delta: float) -> void:
    _since += delta
    if _since >= poll_interval_sec:
        _since = 0.0
        poll()
