extends Node
## File bridge between GMDirector and the Python reasoning backend (mcp_server/director_brain.py).
## Outgoing: game events are buffered and written as observation batches to <bridge_root>/inbox/.
## Incoming: decisions in <bridge_root>/outbox/ are validated and applied through GMDirector,
## so permissions and GM override still decide what happens. Run tools/director_loop.py to think.
## Opt-in: batches are written only while <bridge_root>/inbox exists. The Python loop creates it,
## so a project with no brain running collects nothing on disk.

signal batch_written(file_name: String, observation_count: int)
signal decision_applied(report: Dictionary)
signal decision_rejected(file_name: String, reason: String)

const FORMAT := 1
const ACTION_TYPES := ["propose_quest", "request_encounter", "modify_world", "issue_agent_instruction"]

var enabled := true
var bridge_root: String = default_root(OS.has_feature("editor"))
var flush_interval_sec := 0.0  # director.flush_seconds, set at start
var poll_interval_sec := 0.0   # director.poll_seconds, set at start

var _buffer: Array = []
var _since_flush := 0.0
var _since_poll := 0.0
var _seq := 0

static func default_root(editor: bool) -> String:
    return "res://content/director" if editor else "user://content/director"

func _ready() -> void:
    flush_interval_sec = GMTuning.number("director.flush_seconds")
    poll_interval_sec = GMTuning.number("director.poll_seconds")
    var bus := get_node_or_null("/root/GMEvents")
    if bus != null:
        bus.event_published.connect(_on_event)

func _on_event(event_name: StringName, payload: Dictionary) -> void:
    if not enabled or String(event_name).begins_with("director."):
        return  # the brain records its own decisions; echoing them would loop
    _buffer.append({"event": String(event_name), "payload": payload.duplicate(true), "tick": _tick()})
    while _buffer.size() > GMTuning.integer("director.max_batch"):
        _buffer.pop_front()

func _tick() -> int:
    return int(Time.get_ticks_msec() / 1000)

func _process(delta: float) -> void:
    if not enabled:
        return
    _since_flush += delta
    _since_poll += delta
    if _since_flush >= flush_interval_sec:
        _since_flush = 0.0
        flush()
    if _since_poll >= poll_interval_sec:
        _since_poll = 0.0
        poll()

func pending_observations() -> int:
    return _buffer.size()

func _list(dir_path: String, prefix: String) -> Array[String]:
    var out: Array[String] = []
    var dir := DirAccess.open(dir_path)
    if dir == null:
        return out
    for file_name in dir.get_files():
        if file_name.begins_with(prefix) and file_name.ends_with(".json"):
            out.append(file_name)
    out.sort()
    return out

## Write buffered observations as one batch. Returns the file name, or "" when nothing was buffered.
func flush() -> String:
    if _buffer.is_empty():
        return ""
    var inbox := bridge_root.path_join("inbox")
    if not DirAccess.dir_exists_absolute(inbox):
        return ""  # no brain has ever run here; keep only the in-memory buffer
    var existing := _list(inbox, "batch_")
    while existing.size() >= GMTuning.integer("director.max_inbox_files"):  # nobody is thinking: drop the oldest, keep the newest
        DirAccess.remove_absolute(inbox.path_join(existing.pop_front()))
    _seq = (_seq + 1) % 1000000
    var file_name := "batch_%d_%06d.json" % [int(Time.get_unix_time_from_system() * 1000.0), _seq]
    var director := get_node_or_null("/root/GMDirector")
    var data := {"format": FORMAT, "tick": _tick(),
        "director_state": director.get_director_state() if director != null else {},
        "observations": _buffer}
    if GMFileUtil.write_atomic(inbox.path_join(file_name), JSON.stringify(data).to_utf8_buffer()) != OK:
        return ""
    var count := _buffer.size()
    _buffer = []
    batch_written.emit(file_name, count)
    return file_name

## Apply every decision waiting in the outbox. Returns how many decisions were applied.
func poll() -> int:
    var outbox := bridge_root.path_join("outbox")
    var applied := 0
    for file_name in _list(outbox, "dec_"):
        var path := outbox.path_join(file_name)
        var parser := JSON.new()
        var ok := parser.parse(FileAccess.get_file_as_string(path)) == OK
        DirAccess.remove_absolute(path)  # one attempt per decision, so a bad file cannot repeat
        var reason := _invalid_reason(parser.data) if ok else "not valid JSON"
        if not reason.is_empty():
            decision_rejected.emit(file_name, reason)
            continue
        decision_applied.emit(_apply(parser.data))
        applied += 1
    return applied

func _invalid_reason(data: Variant) -> String:
    if not (data is Dictionary):
        return "not an object"
    var d: Dictionary = data
    if int(d.get("format", 0)) != FORMAT:
        return "unsupported format"
    if not (d.get("id") is String) or not str(d.id).begins_with("dec_"):
        return "missing decision id"
    if not (d.get("announcements", []) is Array) or not (d.get("actions", []) is Array):
        return "announcements and actions must be lists"
    return ""

func _apply(d: Dictionary) -> Dictionary:
    var director := get_node_or_null("/root/GMDirector")
    var report := {"id": str(d.id), "mode": str(d.get("mode", "")), "announced": 0, "accepted": [], "refused": [], "skipped": []}
    if director == null:
        report.skipped.append("no GMDirector")
        return report
    for item in d.get("announcements", []):
        var message: Variant = item.get("message") if item is Dictionary else null
        if not (message is String) or str(message).strip_edges().is_empty() or str(message).length() > GMTuning.integer("director.message_max"):
            report.skipped.append("announcement")
            continue
        if not director.create_announcement(str(message), "reasoned", {"decision": str(d.id)}).is_empty():
            report.announced += 1
    for item in d.get("actions", []):
        if not (item is Dictionary) or not ACTION_TYPES.has(str(item.get("type", ""))) or not (item.get("payload", {}) is Dictionary):
            report.skipped.append("action")
            continue
        var payload: Dictionary = (item.get("payload", {}) as Dictionary).duplicate(true)
        payload["decision"] = str(d.id)
        payload["reason"] = str(item.get("reason", "")).left(GMTuning.integer("director.detail_max"))
        if director.request_action(str(item.type), payload):
            report.accepted.append(str(item.type))
        else:
            report.refused.append(str(item.type))
    return report
