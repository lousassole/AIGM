extends Node
## Headless test: pathfinding, steering, routines, and macros (autopilot) for agent-driven NPCs.
## Run: godot --headless --path godot_project res://tests/movement_test.tscn

const ROOT := "user://movement_test"
const TENT := Rect2(Vector2(785, 235) + Vector2(-52, -35), Vector2(104, 57))
var failures: Array[String] = []
var slice: Node2D
var guard: Node2D
var said: Array = []
var _event := ""
var _info: Dictionary = {}

func _check(condition: bool, label: String) -> void:
    if condition:
        print("PASS  %s" % label)
    else:
        print("FAIL  %s" % label)
        failures.append(label)

func _seconds(s: float) -> void:
    var start := Time.get_ticks_msec()
    while Time.get_ticks_msec() - start < int(s * 1000.0):
        await get_tree().physics_frame

func _until(cond: Callable, limit: float) -> bool:
    var start := Time.get_ticks_msec()
    while not cond.call():
        if Time.get_ticks_msec() - start > int(limit * 1000.0):
            return false
        await get_tree().physics_frame
    return true

func _act(action: String, args: Dictionary) -> Dictionary:
    return GMAgents._agent_action("slice_guard", action, args)

func _results(action: String) -> Array:
    return (GMAgents._pending.get("slice_guard", []) as Array).filter(func(o: Dictionary) -> bool:
        return str(o.event).begins_with("agent_result.") and str(o.payload.get("action", "")) == action)

func _checkpoint(slot: String) -> String:
    _event = ""
    GMCheckpoints.request_checkpoint("pc", "move", false, slot)
    var start := Time.get_ticks_msec()
    while _event.is_empty() and Time.get_ticks_msec() - start < 8000:
        await get_tree().process_frame
    return _event

func _ready() -> void:
    GMCheckpoints.file_dirs = ["user://movement_test_files/agents", "user://movement_test_files/director_memory"]
    GMCheckpoints.checkpoint_completed.connect(func(i: Dictionary) -> void: _event = "completed"; _info = i)
    GMCheckpoints.checkpoint_failed.connect(func(r: String) -> void: _event = "failed"; _info = {"reason": r})
    GMAgents.npc_said.connect(func(_e: String, t: String, _x: Dictionary) -> void: said.append(t))
    var pid := "t_move_%d" % (Time.get_ticks_usec() % 1000000)
    GMProfiles.create_profile(pid, "Move Test")
    GMProfiles.set_active(pid)
    await _run()
    GMProfiles.delete_profile(pid, true)
    GMFileUtil.remove_dir_recursive(ROOT)
    print("---")
    print("%d failure(s)" % failures.size())
    get_tree().quit(1 if failures.size() > 0 else 0)

func _run() -> void:
    var link := GMAgents
    link.auto_run = false
    GMFileUtil.remove_dir_recursive(ROOT)
    link.bridge_root = ROOT.path_join("bridge")
    link.agents_root = ROOT.path_join("agents")
    GMFileUtil.write_atomic(ROOT.path_join("agents/assignments/slice_guard.json"),
        JSON.stringify({"agent_id": "brakka", "entity_id": "slice_guard", "control_mode": "autonomous"}).to_utf8_buffer())
    link.refresh_assignments()
    slice = load("res://scenes/vertical_slice.tscn").instantiate()
    add_child(slice)
    await get_tree().physics_frame
    guard = slice.guard
    var pf: GMPathfinder = link.pathfinder

    # ---- pathfinding
    var path := link.find_path(Vector2(700, 230), Vector2(870, 230))
    var crosses := false
    var prev := Vector2(700, 230)
    for point in path:
        for i in 21:
            if TENT.has_point(prev.lerp(point, i / 20.0)):
                crosses = true
        prev = point
    _check(path.size() >= 2 and not crosses, "the path goes around the tent")
    _check(path[path.size() - 1] == Vector2(870, 230), "the path ends at the goal")
    _check(not pf.is_walkable(Vector2(785, 230)) and pf.is_walkable(Vector2(600, 600)), "obstacles block cells")
    pf.add_obstacle(Rect2(1000, 0, 30, 720))
    _check(link.find_path(Vector2(900, 600), Vector2(1150, 600)).is_empty(), "a wall leaves no path")

    # ---- an agent move walks around the tent
    guard.global_position = Vector2(700, 230)
    var r := _act("move", {"x": 870, "y": 230})
    _check(r.ok and "waypoints" in str(r.detail), "move plans a path")
    _check(link._component(guard, "state_machine").suspended, "component AI yields during the move")
    var inside := false
    var arrived := await _until(func() -> bool:
        if TENT.has_point(guard.global_position):
            inside = true
        return not link._moves.has("slice_guard"), 12.0)
    _check(arrived and guard.global_position.distance_to(Vector2(870, 230)) <= link.arrive_distance + 1.0, "the guard arrives")
    _check(not inside, "the guard never entered the tent")
    _check(_results("move").any(func(o: Dictionary) -> bool: return str(o.payload.detail) == "arrived"), "arrival is reported")
    _check(not _act("move", {"x": 1150, "y": 600}).ok, "an unreachable goal is refused")
    var direct := _act("move", {"x": 1150, "y": 600, "direct": true})
    _check(direct.ok and "directly" in str(direct.detail), "direct moves skip pathfinding")
    _act("stop", {})
    pf.clear_obstacles()
    slice._register_obstacles()

    # ---- steering: manual control for a moment
    guard.global_position = Vector2(500, 600)
    _act("move", {"x": 500, "y": 300})
    var before := guard.global_position
    _act("steer", {"dx": 1, "dy": 0, "seconds": 0.5})
    await _seconds(0.3)
    _check(guard.global_position.x > before.x + 5.0 and link._moves.has("slice_guard"), "steering overrides the move and keeps it waiting")
    await _until(func() -> bool: return not link._steer.has("slice_guard"), 2.0)
    var y_then := guard.global_position.y
    await _seconds(0.4)
    _check(guard.global_position.y < y_then - 5.0, "the move resumes after steering")
    _check(not _act("steer", {"dx": 0, "dy": 0}).ok and _act("steer", {"dx": 1, "seconds": 99}).detail == "steering for 2s", "steer needs a direction and lasts at most 2 s")
    _act("stop", {})
    _check(not link._moves.has("slice_guard") and not link._steer.has("slice_guard") and not link._component(guard, "state_machine").suspended, "stop hands back to component AI")

    # ---- routines
    slice.player.global_position = Vector2(400, 620)
    guard.global_position = Vector2(620, 620)
    _check(_act("routine", {"kind": "follow", "target": "slice_player", "distance": 60}).ok, "follow starts")
    _check(await _until(func() -> bool: return guard.global_position.distance_to(slice.player.global_position) < 90.0, 6.0), "the guard follows the player")
    _check(not _act("routine", {"kind": "follow", "target": "nobody"}).ok and not _act("routine", {"kind": "dance"}).ok, "bad routines are refused")
    _act("routine", {"kind": "patrol", "points": [[560, 620], [620, 600]], "loop": false})
    _check(await _until(func() -> bool: return not link._routines.has("slice_guard"), 8.0), "a one-way patrol completes")
    _check(_results("routine").any(func(o: Dictionary) -> bool: return str(o.payload.detail) == "patrol complete"), "patrol completion is reported")
    guard.global_position = Vector2(900, 620)
    _act("routine", {"kind": "guard_area", "x": 600, "y": 620, "radius": 50})
    _check(await _until(func() -> bool: return guard.global_position.distance_to(Vector2(600, 620)) <= 55.0, 8.0), "guard_area brings the guard back to its post")
    _act("routine", {"kind": "wander", "x": 600, "y": 620, "radius": 80})
    var seen: Array = []
    await _until(func() -> bool:
        if guard.global_position.distance_to(Vector2(600, 620)) > 100.0:
            seen.append("out")
        return false, 3.0)
    _check(seen.is_empty() and not link._component(guard, "state_machine").suspended == false, "wander stays within its radius")
    slice.player.global_position = guard.global_position + Vector2(40, 0)
    _act("routine", {"kind": "flee", "from": "slice_player", "distance": 160})
    _check(await _until(func() -> bool: return guard.global_position.distance_to(slice.player.global_position) > 150.0, 6.0), "flee opens distance")
    _act("routine", {"kind": "none"})
    _check(not link._routines.has("slice_guard"), "kind none ends the routine")

    # ---- macros: the autopilot
    said.clear()
    guard.global_position = Vector2(560, 620)
    _check(not _act("run_macro", {"macro_id": "investigate"}).ok, "a missing required parameter is refused")
    _check(not _act("run_macro", {"macro_id": "no_such_macro"}).ok and not _act("run_macro", {"macro_id": "../x"}).ok, "unknown macros are refused")
    var start := guard.global_position
    _check(_act("run_macro", {"macro_id": "investigate", "params": {"x": 700, "y": 600, "line": "Rats again."}}).ok, "investigate starts")
    await _seconds(0.3)
    var paused_at := guard.global_position
    _act("steer", {"dx": 0, "dy": -1, "seconds": 0.4})
    await _seconds(0.2)
    _check(link._macros.has("slice_guard") and guard.global_position.y < paused_at.y - 3.0, "manual steering takes over mid-macro")
    var finished := await _until(func() -> bool: return not link._macros.has("slice_guard"), 15.0)
    _check(finished and said.has("Rats again."), "the macro resumes and speaks its parameter")
    _check(guard.global_position.distance_to(start) <= link.arrive_distance + 1.0, "the macro returns to its origin")
    _check(_results("run_macro").any(func(o: Dictionary) -> bool: return str(o.payload.detail) == "investigate finished"), "completion is reported to the agent")
    GMFileUtil.write_atomic(ROOT.path_join("macros/ping.json"), JSON.stringify({"macro_id": "ping", "steps": [
        {"do": "routine", "args": {"kind": "wander", "radius": 40}, "until_event": "test.ping", "timeout": 30},
        {"do": "speak", "args": {"text": "pinged"}}]}).to_utf8_buffer())
    GMFileUtil.write_atomic(ROOT.path_join("macros/broken.json"), JSON.stringify({"macro_id": "broken", "steps": [
        {"do": "attack", "args": {"target": "nobody"}}]}).to_utf8_buffer())
    var real_root := link.macro_root
    link.macro_root = ROOT.path_join("macros")
    _act("run_macro", {"macro_id": "ping"})
    await _seconds(0.3)
    _check(link._routines.has("slice_guard"), "a routine step holds until its event")
    link.observe("slice_guard", "test.ping", {})
    await _seconds(0.2)
    _check(said[-1] == "pinged" and not link._routines.has("slice_guard"), "the event ends the step and the macro continues")
    _act("run_macro", {"macro_id": "broken"})
    await _seconds(0.2)
    _check(not link._macros.has("slice_guard") and _results("run_macro").any(func(o: Dictionary) -> bool: return "no such target" in str(o.payload.detail)), "a failing step ends the macro and says why")
    # ---- nested macros
    var defs := {
        "inner": {"params": {"word": {"type": "string"}}, "steps": [{"do": "speak", "args": {"text": "$word"}}, {"do": "wait", "args": {"seconds": 0.2}}]},
        "outer": {"steps": [{"do": "run_macro", "args": {"macro_id": "inner", "params": {"word": "from inner"}}}, {"do": "speak", "args": {"text": "outer done"}}]},
        "spin": {"loop": true, "steps": [{"do": "wait", "args": {"seconds": 0.1}}]},
        "holder": {"steps": [{"do": "run_macro", "args": {"macro_id": "spin"}, "until_event": "test.release"}, {"do": "speak", "args": {"text": "released"}}]},
        "timer": {"steps": [{"do": "run_macro", "args": {"macro_id": "spin"}, "for_seconds": 0.4}, {"do": "speak", "args": {"text": "time up"}}]},
        "nester": {"steps": [{"do": "run_macro", "args": {"macro_id": "broken"}}]},
        "cyc_a": {"steps": [{"do": "run_macro", "args": {"macro_id": "cyc_b"}}]},
        "cyc_b": {"steps": [{"do": "wait", "args": {"seconds": 0.1}}, {"do": "run_macro", "args": {"macro_id": "cyc_a"}}]},
    }
    for id in defs:
        GMFileUtil.write_atomic(ROOT.path_join("macros/%s.json" % id), JSON.stringify((defs[id] as Dictionary).merged({"macro_id": id})).to_utf8_buffer())
    _check(_act("run_macro", {"macro_id": "outer"}).ok, "a macro that nests another starts")
    var nested_done := await _until(func() -> bool: return not link._macros.has("slice_guard"), 3.0)
    _check(nested_done and said.slice(-2) == ["from inner", "outer done"], "the nested macro runs with its parameters, then the outer one continues")
    _check(_results("run_macro").any(func(o: Dictionary) -> bool: return str(o.payload.detail) == "outer finished")
        and not _results("run_macro").any(func(o: Dictionary) -> bool: return str(o.payload.detail) == "inner finished"), "only the macro the agent started reports completion")
    var refused := _act("run_macro", {"macro_id": "cyc_a"})
    _check(not refused.ok and "cyc_a > cyc_b > cyc_a" in str(refused.detail), "circular macros are refused before they start")
    _check(link.macro_cycle("spin") == "" and link.macro_cycle("cyc_b") != "", "a looping macro is not circular")
    _act("run_macro", {"macro_id": "holder"})
    await _seconds(0.5)
    _check(link._macro_ids("slice_guard") == "holder > spin", "a looping macro runs nested")
    link.observe("slice_guard", "test.release", {})
    await _seconds(0.2)
    _check(said[-1] == "released" and not link._macros.has("slice_guard"), "an outer until_event ends the nested loop")
    _act("run_macro", {"macro_id": "timer"})
    var timed := await _until(func() -> bool: return said[-1] == "time up", 2.0)
    _check(timed, "an outer for_seconds bounds the nested loop")
    _act("run_macro", {"macro_id": "nester"})
    await _seconds(0.2)
    _check(_results("run_macro").any(func(o: Dictionary) -> bool: return str(o.payload.detail).begins_with("nester > broken: step 1 (attack)")), "a nested failure names the whole chain")
    _act("run_macro", {"macro_id": "holder"})
    await _seconds(0.3)
    _check(await _checkpoint("move") == "completed", "checkpoint with a nested macro")
    var nested_cp: Dictionary = _info
    _act("stop", {})
    _check(GMCheckpoints.restore_checkpoint(str(nested_cp.id)) and link._macro_ids("slice_guard") == "holder > spin", "the nested chain comes back")
    link.observe("slice_guard", "test.release", {})
    await _seconds(0.2)
    _check(said[-1] == "released", "the restored outer step still waits for its event")
    _act("stop", {})
    link.macro_root = real_root
    _check(_act("run_macro", {"macro_id": "sentry"}).ok, "sentry loops with defaults from its origin")
    await _seconds(1.5)
    _check(link._macros.has("slice_guard") and link._routines.get("slice_guard", {}).get("kind", "") == "guard_area", "sentry holds its post")

    # ---- regression: engine types in event payloads must not break checkpoints
    GMEvents.publish(&"odd.payload", {"node": guard.get_path(), "obj": guard, "vec": Vector2(1, 2), "nested": [guard.get_path()]})
    var plain: Dictionary = GMDirector.observations[-1].payload
    _check(plain.node is String and plain.obj is String and plain.vec == [1.0, 2.0] and plain.nested[0] is String, "Director observations hold plain data")

    # ---- persistence
    _check(await _checkpoint("move") == "completed", "checkpoint with a running macro (after the guard spotted the player)")
    var cp: Dictionary = _info
    _act("stop", {})
    _check(not link._macros.has("slice_guard"), "stopped before restore")
    _check(GMCheckpoints.restore_checkpoint(str(cp.id)), "restore")
    _check(link._macros.has("slice_guard") and link._macros.slice_guard.id == "sentry", "the macro comes back")
    _act("stop", {})

    # ---- the GM's queue pathfinds too, but runs no routines or macros
    guard.global_position = Vector2(700, 230)
    link.take_control("slice_guard", "test gm moves", 60.0)
    link.command("slice_guard", "move", {"x": 870, "y": 230})
    _check(link.queue_of("slice_guard")[0].status == "in_progress" and (link._moves.slice_guard.path as Array).size() >= 2, "GM moves pathfind")
    link.clear_queue("slice_guard")
    _check(not link.command("slice_guard", "routine", {"kind": "wander"}).ok, "GM queues refuse routines")
    _check(not link.command("slice_guard", "run_macro", {"macro_id": "sentry"}).ok, "GM queues refuse macros")
    link.release("slice_guard")
    slice.queue_free()
    await get_tree().physics_frame
