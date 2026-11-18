extends Node
## Headless test: the player's channel to the GM. Run: godot --headless --path godot_project res://tests/feedback_test.tscn

const ROOT := "user://feedback_test"
var failures: Array[String] = []

func _check(condition: bool, label: String) -> void:
    if condition:
        print("PASS  %s" % label)
    else:
        print("FAIL  %s" % label)
        failures.append(label)

func _ready() -> void:
    _run()
    GMFileUtil.remove_dir_recursive(ROOT)
    print("---")
    print("%d failure(s)" % failures.size())
    get_tree().quit(1 if failures.size() > 0 else 0)

func _run() -> void:
    GMFileUtil.remove_dir_recursive(ROOT)
    GMFeedback.feedback_root = ROOT
    var seen: Array = []
    GMEvents.event_published.connect(func(n: StringName, p: Dictionary) -> void:
        if String(n) == "player.feedback":
            seen.append(p))
    var id := GMFeedback.submit("bug", "The guard walked through the tent.")
    _check(id.begins_with("fb_"), "a bug report gets an id")
    var item: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(ROOT.path_join("inbox").path_join(id + ".json")))
    _check(item.kind == "bug" and item.text == "The guard walked through the tent.", "the report is written")
    _check(item.context.has("recent_events") and item.context.has("version") and item.context.has("scene"), "the report carries context")
    _check(seen.size() == 1 and seen[0].kind == "bug", "the Director sees it as an event")
    _check(GMFeedback.submit("rant", "x") == "" and GMFeedback.submit("idea", "   ") == "", "unknown kinds and empty text are refused")

    # Chat prefixes reach the GM, not the world.
    GMAgents._pending.clear()
    _check(GMAgents.chat("/idea let me pet the camp dog"), "an idea from chat")
    _check(GMAgents.chat("/ask how do I open the gate?"), "a question from chat")
    var files := DirAccess.get_files_at(ROOT.path_join("inbox"))
    _check(files.size() == 3, "chat messages to the GM are filed")
    _check(GMAgents._pending.is_empty(), "no NPC hears a message to the GM")
    _check(GMFeedback.from_chat("hello guard") == "", "ordinary chat is not feedback")

    # Replies show in game.
    var announced: Array = []
    GMDirector.announcement_created.connect(func(a: Dictionary) -> void:
        if str(a.category) == "gm_reply":
            announced.append(str(a.message)))
    GMFileUtil.write_atomic(ROOT.path_join("replies/%s_1.json" % id), JSON.stringify({"id": id, "reply": "Thanks, fixed next build.", "status": "answered"}).to_utf8_buffer())
    GMFileUtil.write_atomic(ROOT.path_join("replies/bad.json"), "{nope".to_utf8_buffer())
    _check(GMFeedback.poll() == 1, "one reply delivered")
    _check(announced == ["GM: Thanks, fixed next build."], "the reply appears as an announcement")
    _check(DirAccess.get_files_at(ROOT.path_join("replies")).is_empty(), "delivered and broken replies are removed")
