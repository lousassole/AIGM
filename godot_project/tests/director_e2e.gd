extends Node
## End-to-end helper driven by mcp_server/tests/test_director_e2e.py.
## Args after "--": <bridge_dir>. Publishes events, flushes one batch, then waits up to 20 s for a
## decision, applies it, and prints one RESULT line as JSON.

var _reports: Array = []
var _announced: Array = []
var _requested: Array = []

func _ready() -> void:
    var args := OS.get_cmdline_user_args()
    var link := GMDirectorLink
    link.enabled = false
    link.bridge_root = args[0]
    GMDirector.announcement_created.connect(func(a: Dictionary) -> void:
        if str(a.category) == "reasoned":
            _announced.append(str(a.message)))
    GMDirector.director_action_requested.connect(func(a: Dictionary) -> void: _requested.append(str(a.type)))
    link.decision_applied.connect(func(r: Dictionary) -> void: _reports.append(r))
    link.enabled = true
    GMEvents.publish(&"quest.completed", {"quest_id": "q_bridge", "objective": "the old bridge"})
    GMEvents.publish(&"entity.died", {"entity_id": "raider_1"})
    link.enabled = false
    var name := link.flush()
    print("BATCH %s" % name)
    var start := Time.get_ticks_msec()
    while _reports.is_empty() and Time.get_ticks_msec() - start < 20000:
        link.poll()
        await get_tree().process_frame
    print("RESULT " + JSON.stringify({"batch": name, "reports": _reports, "announced": _announced, "requested": _requested}))
    get_tree().quit(0)
