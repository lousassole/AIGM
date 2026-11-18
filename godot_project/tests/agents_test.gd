extends Node
## Headless test: agents drive NPCs, the GM takes direct control only when asked, component AI fills the gaps.
## Run: godot --headless --path godot_project res://tests/agents_test.tscn

const ROOT := "user://agents_test"
var failures: Array[String] = []
var said: Array = []
var released: Array = []
var slice: Node2D

func _check(condition: bool, label: String) -> void:
    if condition:
        print("PASS  %s" % label)
    else:
        print("FAIL  %s" % label)
        failures.append(label)

func _put(path: String, data: Dictionary) -> void:
    GMFileUtil.write_atomic(path, JSON.stringify(data).to_utf8_buffer())

func _cmd(commands: Array) -> void:
    _put(ROOT.path_join("bridge/outbox/cmd_%06d.json" % randi_range(1, 999999)), {"format": 1, "id": "c", "commands": commands})

func _frames(n: int) -> void:
    for i in n:
        await get_tree().physics_frame

func _latest_batch() -> Dictionary:
    var files := GMAgents._list(ROOT.path_join("bridge/inbox"), "batch_")
    return JSON.parse_string(FileAccess.get_file_as_string(ROOT.path_join("bridge/inbox").path_join(files[-1]))) if not files.is_empty() else {}

func _obs(entity_id: String) -> Array:
    return GMAgents._pending.get(entity_id, [])

func _ai_suspended() -> bool:
    return GMAgents._component(slice.guard, "state_machine").suspended

func _ready() -> void:
    GMCheckpoints.file_dirs = ["user://agents_test_files/agents", "user://agents_test_files/director_memory"]
    GMAgents.npc_said.connect(func(e: String, t: String, _x: Dictionary) -> void: said.append([e, t]))
    GMAgents.control_released.connect(func(e: String, r: Dictionary) -> void: released.append([e, r]))
    await _run()
    GMFileUtil.remove_dir_recursive(ROOT)
    print("---")
    print("%d failure(s)" % failures.size())
    get_tree().quit(1 if failures.size() > 0 else 0)

func _run() -> void:
    var link := GMAgents
    link.auto_run = false  # drive flush and poll by hand
    GMFileUtil.remove_dir_recursive(ROOT)
    link.bridge_root = ROOT.path_join("bridge")
    link.agents_root = ROOT.path_join("agents")
    _put(ROOT.path_join("agents/assignments/slice_guard.json"), {"agent_id": "brakka", "entity_id": "slice_guard", "control_mode": "autonomous"})
    DirAccess.make_dir_recursive_absolute(ROOT.path_join("bridge/inbox"))
    DirAccess.make_dir_recursive_absolute(ROOT.path_join("bridge/outbox"))
    link.refresh_assignments()
    _check(link.is_agent_driven("slice_guard") and not link.is_agent_driven("slice_player"), "assignments are read from the agents folder")

    slice = load("res://scenes/vertical_slice.tscn").instantiate()
    add_child(slice)
    await _frames(2)
    link._pending.clear()

    # Observations reach the agent-driven NPC only.
    GMEvents.publish(&"damaged", {"entity_path": str(slice.guard.get_path()), "amount": 5.0})
    GMEvents.publish(&"damaged", {"entity_path": str(slice.player.get_path()), "amount": 5.0})
    _check(_obs("slice_guard").size() == 1 and _obs("slice_guard")[0].event == "damaged", "component events route to the guard by node path")
    _check(not link._pending.has("slice_player"), "events about NPCs without agents are ignored")
    _check(not _obs("slice_guard")[0].payload.has("entity_path"), "node paths stay out of the batch")
    GMEvents.publish(&"target_detected", {"entity_path": str(slice.guard.get_path()), "target": slice.player.get_path()})
    var seen := _obs("slice_guard").filter(func(o: Dictionary) -> bool: return str(o.event) == "target_detected" and o.payload.has("target"))
    _check(not seen.is_empty() and str(seen[-1].payload.target) == "slice_player", "node paths in payloads become save ids")

    slice.player.global_position = slice.guard.global_position + Vector2(40, 0)
    slice._interact()
    var batch := _latest_batch()
    _check(batch.has("entities") and batch.entities.has("slice_guard"), "approaching the guard flushes a batch at once")
    var obs: Array = batch.entities.slice_guard.observations
    _check(str(obs[-1].event) == "player.addressed" and obs[-1].payload.is_empty(), "approaching carries no fixed words; the agent decides")
    _check(batch.entities.slice_guard.state.has("health") and batch.entities.slice_guard.state.gm_control == false, "the batch carries the guard's state")

    # The agent answers and acts.
    var rolls: Array = []
    var on_roll := func(name: StringName, payload: Dictionary) -> void:
        if name == &"attack_roll":
            rolls.append(payload)
    GMEvents.event_published.connect(on_roll)
    _cmd([{"kind": "action", "entity_id": "slice_guard", "agent_id": "brakka", "action": "speak", "args": {"text": "Turn back, stranger."}, "request_id": "r1"},
          {"kind": "action", "entity_id": "slice_guard", "agent_id": "brakka", "action": "attack", "args": {"target": "slice_player"}, "request_id": "r2"},
          {"kind": "action", "entity_id": "slice_guard", "agent_id": "brakka", "action": "fly", "args": {}, "request_id": "r3"}])
    var hp: float = slice.player_health.current_health
    _check(link.poll() == 3, "commands applied")
    _check(said.size() == 1 and said[0][1] == "Turn back, stranger.", "the guard speaks")
    _check("Turn back, stranger." in slice._message, "the slice shows the reply")
    GMEvents.event_published.disconnect(on_roll)
    _check(slice.player_health.current_health < hp or (not rolls.is_empty() and not bool(rolls[0].hit)), "the agent's attack lands, or its d20 roll misses: %s" % str(rolls))
    var results := _obs("slice_guard").filter(func(o: Dictionary) -> bool: return str(o.event).begins_with("agent_result.") and str(o.payload.get("request_id", "")) in ["r1", "r2", "r3"])
    _check(results.size() == 2 and str(results[0].payload.action) == "attack" and str(results[1].event) == "agent_result.failed", "results go back to the agent; speech adds none")

    # Moving suspends the component AI until arrival.
    var goal: Vector2 = slice.guard.global_position + Vector2(60, 0)
    _cmd([{"kind": "action", "entity_id": "slice_guard", "agent_id": "brakka", "action": "move", "args": {"x": goal.x, "y": goal.y}, "request_id": "r4"}])
    link.poll()
    _check(_ai_suspended(), "component AI pauses while the agent moves the guard")
    await _frames(120)
    _check(slice.guard.global_position.distance_to(goal) <= link.arrive_distance + 1.0, "the guard reaches the spot")
    _check(not _ai_suspended(), "component AI resumes after arrival")
    var arrived := _obs("slice_guard").filter(func(o: Dictionary) -> bool: return str(o.event) == "agent_result.applied" and str(o.payload.get("detail", "")) == "arrived")
    _check(arrived.size() == 1, "arrival is reported")

    # GM direct control.
    _check(link.command("slice_guard", "speak", {"text": "x"}).ok == false, "GM commands need control first")
    _check(link.take_control("slice_guard", "stage a cutscene", 60.0), "GM takes control")
    _check(_ai_suspended() and link.is_gm_controlled("slice_guard"), "component AI pauses under GM control")
    _cmd([{"kind": "action", "entity_id": "slice_guard", "agent_id": "brakka", "action": "speak", "args": {"text": "I refuse."}, "request_id": "r5"}])
    link.poll()
    var refused := _obs("slice_guard").filter(func(o: Dictionary) -> bool: return "GM has direct control" in str(o.payload.get("detail", "")))
    _check(said.size() == 1 and refused.size() == 1, "agent commands are refused while the GM drives")
    _check(link.command("slice_guard", "speak", {"text": "Follow me."}).ok, "GM makes the guard speak")
    _check(link.command("slice_guard", "move", {"x": 400.0, "y": 300.0}).ok, "GM moves the guard")
    var report := link.release("slice_guard")
    _check(not link.is_gm_controlled("slice_guard") and not _ai_suspended(), "release returns the guard to its agent and AI")
    _check(report.actions == ["speak: Follow me."] and report.unfinished == ["move to 400,300"] and report.reason == "stage a cutscene", "release reports what the body did and what was left")
    _check(_obs("slice_guard").any(func(o: Dictionary) -> bool: return str(o.event) == "gm.released"), "the agent is told about the gap")

    # GM control through the outbox (MCP tools write these), and the timeout.
    _cmd([{"kind": "gm_take", "entity_id": "slice_guard", "reason": "debug", "timeout_sec": 0.2}])
    link.poll()
    _check(link.is_gm_controlled("slice_guard"), "gm_take from the outbox")
    await _frames(30)
    _check(not link.is_gm_controlled("slice_guard") and str(released[-1][1].ended) == "timed out", "forgotten control expires")

    # Without an agent, NPCs keep their component AI and agent commands are refused.
    DirAccess.remove_absolute(ROOT.path_join("agents/assignments/slice_guard.json"))
    link.refresh_assignments()
    _cmd([{"kind": "action", "entity_id": "slice_guard", "agent_id": "brakka", "action": "speak", "args": {"text": "ghost"}, "request_id": "r6"}])
    link.poll()
    _check(said.size() == 2 and not _ai_suspended(), "an unassigned NPC ignores agent commands and keeps its AI")
    _check(link.take_control("slice_guard", "GM can still drive any NPC", 30.0) and link.release("slice_guard").size() > 0, "GM control works without an agent")

    # Bad files and the opt-in folder.
    _put(ROOT.path_join("bridge/outbox/cmd_000999.json"), {"format": 9})  # expect one warning below
    link.poll()
    _check(link._list(ROOT.path_join("bridge/outbox"), "cmd_").is_empty(), "invalid command files are removed")
    GMFileUtil.remove_dir_recursive(ROOT.path_join("bridge/inbox"))
    link.observe("slice_guard", "x", {})
    _check(link.flush() == "", "nothing is written without an inbox folder")
    slice.queue_free()
    await _frames(2)
