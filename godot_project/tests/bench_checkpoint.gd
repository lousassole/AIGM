extends Node2D
## Benchmark: main-thread cost, worker cost, size, and restore time at 100 / 1000 / 5000 entities.
## Run: godot --headless --path godot_project res://tests/bench_checkpoint.tscn

const GUARD_SCENE := "res://scenes/guard.tscn"
const COUNTS := [100, 1000, 5000]
const RUNS := 5

var _event := ""
var _nodes: Array[Node] = []
var _pid := "bench_%d" % (Time.get_ticks_usec() % 1000000)

func _ready() -> void:
    # Keep restores away from the real project folders.
    GMCheckpoints.file_dirs = ["user://bench_checkpoint_files/agents", "user://bench_checkpoint_files/director_memory"]
    GMCheckpoints.checkpoint_completed.connect(func(_i: Dictionary) -> void: _event = "completed")
    GMCheckpoints.checkpoint_failed.connect(func(r: String) -> void: _event = "failed"; print("FAILED: ", r))
    GMProfiles.create_profile(_pid)
    GMProfiles.set_active(_pid)
    var blueprint: Dictionary = JSON.parse_string(FileAccess.get_file_as_string("res://content/blueprints/guard_patrol.json"))
    var components: Array = blueprint.get("components", [])
    await get_tree().process_frame
    process_mode = Node.PROCESS_MODE_DISABLED
    GMCheckpoints.max_unpinned = 2
    print("entities | capture ms (min/median/max) | worker ms | raw KB | stored KB | restore ms | frame hitch ms")
    var spawned := 0
    for target in COUNTS:
        while spawned < target:
            _nodes.append(GMWorld.spawn_entity(GUARD_SCENE, self, "bench_%d" % spawned, {"components": components.duplicate(true)}, {"blueprint_id": "guard_patrol"}, {}))
            spawned += 1
        var captures: Array[float] = []
        var workers: Array[float] = []
        var hitch := 0.0
        for run in RUNS:
            # Move one entity so the state differs and the checkpoint is not skipped.
            position.x += 1.0
            _event = ""
            GMCheckpoints.request_checkpoint("pc", "bench", false, "bench")
            var t0 := Time.get_ticks_usec()
            await get_tree().process_frame
            hitch = maxf(hitch, (Time.get_ticks_usec() - t0) / 1000.0)
            while _event.is_empty():
                await get_tree().process_frame
            if _event != "completed":
                return
            captures.append(GMCheckpoints.stats.capture_usec / 1000.0)
            workers.append(GMCheckpoints.stats.worker_usec / 1000.0)
        captures.sort()
        workers.sort()
        var last: Dictionary = GMCheckpoints.latest("bench")
        var t1 := Time.get_ticks_usec()
        var ok := GMCheckpoints.restore_checkpoint(str(last.id))
        var restore_ms := (Time.get_ticks_usec() - t1) / 1000.0
        print("%8d | %6.2f / %6.2f / %6.2f | %9.1f | %6.0f | %9.0f | %10.1f%s | %6.1f" % [
            target, captures[0], captures[RUNS / 2], captures[RUNS - 1], workers[RUNS / 2],
            int(last.raw_bytes) / 1024.0, int(last.stored_bytes) / 1024.0, restore_ms, "" if ok else " (FAILED)", hitch])
        await _delta_series(target)
    GMProfiles.delete_profile(_pid, true)
    get_tree().quit(0)

func _delta_series(count: int) -> void:
    ## Timer checkpoints with about 1 percent of entities changing between them.
    GMCheckpoints.max_unpinned = 30
    GMCheckpoints.delta_max_chain = 30
    _event = ""
    GMCheckpoints.request_checkpoint("timer", "base", false, "delta")
    while _event.is_empty():
        await get_tree().process_frame
    var full_capture: float = GMCheckpoints.stats.capture_usec / 1000.0
    var captures: Array[float] = []
    var workers: Array[float] = []
    var raw_kb := 0.0
    for run in RUNS:
        for i in maxi(1, count / 100):
            var runtime: Node = _nodes[(run * 37 + i * 7) % _nodes.size()].get_node_or_null("GMEntityRuntime")
            if runtime == null:
                for child in _nodes[(run * 37 + i * 7) % _nodes.size()].get_children():
                    if child is GMEntityRuntime:
                        runtime = child
            (runtime.get_component_by_type("health") as GMHealthComponent).apply_damage(1.0)
        _event = ""
        GMCheckpoints.request_checkpoint("timer", "d", false, "delta")
        while _event.is_empty():
            await get_tree().process_frame
        captures.append(GMCheckpoints.stats.capture_usec / 1000.0)
        workers.append(GMCheckpoints.stats.worker_usec / 1000.0)
        raw_kb = int(GMCheckpoints.latest("delta").raw_bytes) / 1024.0
    captures.sort()
    workers.sort()
    var tip: Dictionary = GMCheckpoints.latest("delta")
    var t0 := Time.get_ticks_usec()
    var ok := GMCheckpoints.restore_checkpoint(str(tip.id))
    var restore_ms := (Time.get_ticks_usec() - t0) / 1000.0
    print("  delta (1%% changed) | full base capture %6.2f ms | delta capture median %6.2f ms | worker %7.1f ms | raw %6.0f KB | chain restore %8.1f ms%s" % [
        full_capture, captures[RUNS / 2], workers[RUNS / 2], raw_kb, restore_ms, "" if ok else " (FAILED)"])
