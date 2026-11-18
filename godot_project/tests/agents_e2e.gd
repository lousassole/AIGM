extends Node
## Helper for mcp_server/tests/test_agents_e2e.py. Args after "--": <bridge_dir> <agents_dir>.
## The player greets the guard; waits up to 20 s for the agent's reply; prints one RESULT line.

func _ready() -> void:
    var args := OS.get_cmdline_user_args()
    GMAgents.auto_run = false
    GMAgents.bridge_root = args[0]
    GMAgents.agents_root = args[1]
    GMAgents.refresh_assignments()
    var said: Array = []
    GMAgents.npc_said.connect(func(e: String, t: String, _x: Dictionary) -> void: said.append({"entity": e, "text": t}))
    var slice: Node2D = load("res://scenes/vertical_slice.tscn").instantiate()
    add_child(slice)
    await get_tree().process_frame
    slice.player.global_position = slice.guard.global_position + Vector2(40, 0)
    GMAgents.player_speaks("Hail, guard. What is this place?")
    print("BATCH sent")
    var start := Time.get_ticks_msec()
    while said.is_empty() and Time.get_ticks_msec() - start < 20000:
        GMAgents.poll()
        await get_tree().process_frame
    print("RESULT " + JSON.stringify({"said": said, "message": slice._message}))
    get_tree().quit(0)
