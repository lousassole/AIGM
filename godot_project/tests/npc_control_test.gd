extends Node
## Headless test: GM action queues and their persistence, casting, expression, hearing, chat, and voice input.
## Run: godot --headless --path godot_project res://tests/npc_control_test.tscn

const ROOT := "user://npc_control_test"
var failures: Array[String] = []
var said: Array = []
var slice: Node2D
var _event := ""
var _info: Dictionary = {}

func _check(condition: bool, label: String) -> void:
    if condition:
        print("PASS  %s" % label)
    else:
        print("FAIL  %s" % label)
        failures.append(label)

func _put(path: String, data: Variant) -> void:
    var bytes: PackedByteArray = data if data is PackedByteArray else JSON.stringify(data).to_utf8_buffer()
    GMFileUtil.write_atomic(path, bytes)

func _cmd(commands: Array) -> void:
    _put(ROOT.path_join("bridge/outbox/cmd_%06d.json" % randi_range(1, 999999)), {"format": 1, "id": "c", "commands": commands})

func _frames(n: int) -> void:
    for i in n:
        await get_tree().physics_frame

func _seconds(s: float) -> void:
    var start := Time.get_ticks_msec()
    while Time.get_ticks_msec() - start < int(s * 1000.0):
        await get_tree().physics_frame

## Observations of one kind, from pending memory and from batch files (which are then removed).
func _obs(entity_id: String, event: String) -> Array:
    var out: Array = (GMAgents._pending.get(entity_id, []) as Array).filter(func(o: Dictionary) -> bool: return str(o.event) == event)
    var inbox := ROOT.path_join("bridge/inbox")
    for file_name in GMAgents._list(inbox, "batch_"):
        var batch: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(inbox.path_join(file_name)))
        DirAccess.remove_absolute(inbox.path_join(file_name))
        if batch.entities.has(entity_id):
            out += (batch.entities[entity_id].observations as Array).filter(func(o: Dictionary) -> bool: return str(o.event) == event)
    return out

func _drain() -> void:
    GMAgents._pending.clear()
    for file_name in GMAgents._list(ROOT.path_join("bridge/inbox"), "batch_"):
        DirAccess.remove_absolute(ROOT.path_join("bridge/inbox").path_join(file_name))

func _wav(amplitude: float, samples := 4000) -> PackedByteArray:
    var data := PackedByteArray()
    data.resize(44 + samples * 2)
    data.encode_u32(0, 0x46464952)  # "RIFF"
    data.encode_u32(4, 36 + samples * 2)
    data.encode_u32(8, 0x45564157)  # "WAVE"
    data.encode_u32(12, 0x20746d66)  # "fmt "
    data.encode_u32(16, 16)
    data.encode_u16(20, 1)
    data.encode_u16(22, 1)
    data.encode_u32(24, 8000)
    data.encode_u32(28, 16000)
    data.encode_u16(32, 2)
    data.encode_u16(34, 16)
    data.encode_u32(36, 0x61746164)  # "data"
    data.encode_u32(40, samples * 2)
    for i in samples:
        data.encode_s16(44 + i * 2, int(sin(i * 0.3) * amplitude * 32767.0))
    return data

func _checkpoint(slot: String) -> String:
    _event = ""
    GMCheckpoints.request_checkpoint("pc", "npc", false, slot)
    var start := Time.get_ticks_msec()
    while _event.is_empty() and Time.get_ticks_msec() - start < 8000:
        await get_tree().process_frame
    return _event

func _ready() -> void:
    GMCheckpoints.file_dirs = ["user://npc_control_test_files/agents", "user://npc_control_test_files/director_memory"]
    GMCheckpoints.checkpoint_completed.connect(func(i: Dictionary) -> void: _event = "completed"; _info = i)
    GMCheckpoints.checkpoint_failed.connect(func(r: String) -> void: _event = "failed"; _info = {"reason": r})
    GMAgents.npc_said.connect(func(e: String, t: String, x: Dictionary) -> void: said.append({"entity": e, "text": t, "x": x}))
    var pid := "t_npc_%d" % (Time.get_ticks_usec() % 1000000)
    GMProfiles.create_profile(pid, "NPC Test")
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
    _put(ROOT.path_join("agents/assignments/slice_guard.json"), {"agent_id": "brakka", "entity_id": "slice_guard", "control_mode": "autonomous"})
    DirAccess.make_dir_recursive_absolute(ROOT.path_join("bridge/inbox"))
    DirAccess.make_dir_recursive_absolute(ROOT.path_join("bridge/outbox"))
    DirAccess.make_dir_recursive_absolute(ROOT.path_join("bridge/audio"))
    link.refresh_assignments()
    slice = load("res://scenes/vertical_slice.tscn").instantiate()
    add_child(slice)
    await _frames(2)
    var guard: Node2D = slice.guard
    var start_pos := guard.global_position

    # ---- the queue: in-progress on top, then the rest in order
    _check(link.take_control("slice_guard", "walk the guard to the gate", 0.4), "take control")
    var walk := start_pos + Vector2(80, 0)
    link.command("slice_guard", "move", {"x": walk.x, "y": walk.y})
    var queued := link.command("slice_guard", "speak", {"text": "At the gate."})
    link.command("slice_guard", "wait", {"seconds": 2.0})
    var q := link.queue_of("slice_guard")
    _check(q.size() == 3 and q[0].action == "move" and q[0].status == "in_progress" and q[1].status == "queued", "the move runs on top; the rest wait in order")
    _check(queued.detail == "queued" and int(queued.position) == 1, "a queued command reports its place")
    _check(said.is_empty(), "speech waits behind the move")
    link.poll()
    link._status_dirty = true
    link._write_status()
    var status: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(ROOT.path_join("bridge/status.json")))
    _check(status.gm_controlled.slice_guard.queue[0].status == "in_progress", "status file shows the queue, in-progress first")
    await _seconds(1.5)
    _check(said.size() == 1 and said[0].text == "At the gate.", "speech follows arrival")
    _check(link.is_gm_controlled("slice_guard") and link.queue_of("slice_guard")[0].action == "wait", "control holds while the queue is busy, longer than the idle timeout")
    while not link.queue_of("slice_guard").is_empty():
        await get_tree().physics_frame
    _check(link.is_gm_controlled("slice_guard"), "wait finished; still controlled")
    await _seconds(0.6)
    _check(not link.is_gm_controlled("slice_guard"), "control expires only after the queue sits idle")

    # ---- now, skip, clear
    link.take_control("slice_guard", "test interrupts", 60.0)
    link.command("slice_guard", "move", {"x": start_pos.x, "y": start_pos.y - 200.0})
    link.command("slice_guard", "speak", {"text": "later"})
    var now := link.command("slice_guard", "speak", {"text": "Now!"}, "now")
    _check(now.ok and said[-2].text == "Now!" and said[-1].text == "later", "now interrupts and runs first; the queue then carries on")
    _check(link._gm.slice_guard.log.any(func(l: String) -> bool: return "interrupted" in l), "the interrupted move is logged")
    link.command("slice_guard", "wait", {"seconds": 5.0})
    _check(link.queue_of("slice_guard")[0].action == "wait", "the next item starts")
    link.skip("slice_guard")
    _check(link.queue_of("slice_guard").is_empty() or link.queue_of("slice_guard")[0].action != "wait", "skip drops the in-progress item")
    link.command("slice_guard", "wait", {"seconds": 5.0})
    link.command("slice_guard", "wait", {"seconds": 5.0})
    link.clear_queue("slice_guard")
    _check(link.queue_of("slice_guard").is_empty(), "clear empties the queue")

    # ---- persistence: checkpoints and slot saves keep control and the queue
    link.command("slice_guard", "wait", {"seconds": 30.0})
    link.command("slice_guard", "speak", {"text": "Saved line."})
    _check(await _checkpoint("npc") == "completed", "checkpoint with a controlled guard")
    var cp: Dictionary = _info
    _check(cp.providers.has("npc_control"), "control is a checkpoint provider")
    link.release("slice_guard")
    _check(not link.is_gm_controlled("slice_guard"), "released before restore")
    var why := [""]
    var note := func(r: String) -> void: why[0] = r
    GMCheckpoints.restore_failed.connect(note)
    var restored := GMCheckpoints.restore_checkpoint(str(cp.id))
    GMCheckpoints.restore_failed.disconnect(note)
    _check(restored, "restore%s" % ("" if restored else ": " + str(why[0])))
    var rq := link.queue_of("slice_guard")
    _check(link.is_gm_controlled("slice_guard") and rq.size() == 2 and rq[0].action == "wait" and rq[0].status == "in_progress", "control and queue come back, in-progress first")
    _check(link._component(slice.guard, "state_machine").suspended, "component AI stays paused after restore")
    _check(GMSaves.save_game("npc_control_test"), "slot save")
    link.release("slice_guard")
    _check(GMSaves.load_game("npc_control_test"), "slot load")
    slice._rebind_runtime_references()
    _check(link.is_gm_controlled("slice_guard") and link.queue_of("slice_guard").size() == 2, "slot saves keep control and the queue")
    link.release("slice_guard")

    # ---- expression: words, sounds, gestures, voice
    link.take_control("slice_guard", "test expression", 60.0)
    link.command("slice_guard", "speak", {"text": "", "vocalize": "grunt", "emote": "glare"})
    _check(said[-1].text == "" and said[-1].x.vocalize == "grunt", "a grunt without words")
    _check(slice._message == "The Camp Guard grunts and glares at you.", "the slice describes it")
    _put(ROOT.path_join("bridge/audio/say_test.wav"), _wav(0.2))
    link.command("slice_guard", "speak", {"text": "Halt.", "audio": "say_test.wav", "voice": {"pitch": -2.0, "volume": 0.5}})
    var speaker := slice.guard.get_node_or_null("Voice") as AudioStreamPlayer2D
    _check(said[-1].x.audio == true and speaker != null and speaker.stream != null, "synthesized speech plays from the guard")
    _check(is_equal_approx(speaker.pitch_scale, pow(2.0, -2.0 / 12.0)), "voice pitch follows the agent's choice")
    speaker.stop()  # a clip still playing at exit leaks its playback
    speaker.stream = null
    link.command("slice_guard", "speak", {"text": "x", "audio": "../evil.wav"})
    _check(said[-1].x.audio == false, "audio paths outside the bridge are refused")
    link.release("slice_guard")

    # ---- hearing: distance and volume decide
    _drain()
    slice.player.global_position = guard.global_position + Vector2(40, 0)
    _check(link.player_speaks("Hello there") >= 1, "a nearby guard hears chat")
    var heard := _obs("slice_guard", "player.spoke")
    _check(heard.size() == 1 and float(heard[0].payload.clarity) == 1.0, "close speech is clear")
    _drain()
    slice.player.global_position = guard.global_position + Vector2(250, 0)
    link.chat("Can you hear me")
    heard = _obs("slice_guard", "player.spoke")
    _check(heard.size() == 1 and float(heard[0].payload.clarity) > 0.0 and float(heard[0].payload.clarity) < 1.0, "normal speech at 250 px is partly heard")
    _drain()
    link.chat("/w a secret")
    _check(_obs("slice_guard", "player.spoke").is_empty(), "a whisper does not carry 250 px")
    link.chat("/s HEY YOU")
    heard = _obs("slice_guard", "player.spoke")
    _check(heard.size() == 1 and str(heard[0].payload.volume) == "shout" and float(heard[0].payload.clarity) == 1.0, "a shout carries")
    _check(is_equal_approx(link.clarity(480.0, "whisper"), 0.0), "a whisper is lost at 480 px")

    # ---- chat UI
    _drain()
    slice.player.global_position = guard.global_position + Vector2(40, 0)
    _check(GMUI.open_screen("chat"), "chat screen opens")
    var line := GMUI.get_control("chat", "chat/column/line") as LineEdit
    _check(line != null, "chat has a text input")
    line.text_submitted.emit("/w psst, over here")
    heard = _obs("slice_guard", "player.spoke")
    _check(heard.size() == 1 and str(heard[0].payload.text) == "psst, over here" and str(heard[0].payload.volume) == "whisper", "typed chat reaches the world")
    _check(not GMUI.is_open("chat"), "chat closes after sending")

    # ---- voice input
    _check(link.estimate_volume(_wav(0.01)) == "whisper" and link.estimate_volume(_wav(0.15)) == "normal" and link.estimate_volume(_wav(0.8)) == "shout", "loudness sets the volume")
    _drain()
    _check(link.player_voice(_wav(0.15)) == 1, "spoken audio reaches the guard")
    var voice := _obs("slice_guard", "player.voice")
    _check(voice.size() == 1 and FileAccess.file_exists(ROOT.path_join("bridge/inbox/audio").path_join(str(voice[0].payload.file))), "the recording waits for transcription")
    _check(link.stop_listening() == -1, "stop without start is harmless")

    # ---- casting: spawn and despawn an avatar
    _cmd([{"kind": "gm_spawn", "entity_id": "gate_guard_2", "scene": "res://scenes/guard.tscn", "blueprint_id": "guard_patrol",
           "position": [300, 200], "role_id": "camp_guard"}, {"kind": "refresh_assignments", "entity_id": "gate_guard_2"}])
    link.poll()
    var spawned := link._find("gate_guard_2") as Node2D
    _check(spawned != null and spawned.global_position == Vector2(300, 200), "a cast avatar spawns where the GM asked")
    _check(link._component(spawned, "dialogue") != null and link._component(spawned, "combat") != null, "the avatar carries its blueprint's components")
    _check(link.spawn_avatar("x", "user://evil.tscn", "guard_patrol", Vector2.ZERO) == null and link.spawn_avatar("y", "res://scenes/guard.tscn", "../x", Vector2.ZERO) == null, "unsafe spawns are refused")
    _cmd([{"kind": "gm_despawn", "entity_id": "gate_guard_2"}])
    link.poll()
    await _frames(2)
    _check(link._find("gate_guard_2") == null, "the avatar despawns")

    slice.queue_free()
    await _frames(2)
