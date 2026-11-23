extends Node
## NPC control in the engine (see docs/NPC_AGENTS.md). Three layers decide who drives an NPC:
## 1. GM direct control: take_control / command / release. Logged, auto-expiring, used only when necessary.
## 2. The assigned agent: commands from mcp_server/agent_runtime.py through <bridge_root>/outbox/.
## 3. The NPC's component AI (state machine), which runs whenever neither of the others drives.
## Observations about agent-driven NPCs go to <bridge_root>/inbox/, only while that folder exists.
## The GM's commands form a per-NPC action queue: the in-progress item sits on top, the rest wait.
## GM control and its queue are saved by checkpoints and slot saves.
## Players speak into the world by chat or microphone. Each NPC hears by distance and volume.
## Movement pathfinds by default (navigation regions if the scene has them, else a grid around
## obstacles). Agents may also set routines (follow, patrol, guard_area, wander, flee) that run every
## frame without the model, or steer directly for up to 2 seconds when they need fine control.
## Avatars run on autopilot: macros (content/macros/*.json) are reusable step lists the agent
## starts by id with parameters. Macros nest through run_macro steps (up to max_macro_depth); circular nesting is refused. A direct agent move or steer pauses the macro; it then resumes.
## Within the agent layer: steer, then a direct move, then the macro, then the routine, then component AI.

signal npc_said(entity_id: String, text: String, expression: Dictionary)
signal control_taken(entity_id: String, reason: String)
signal control_released(entity_id: String, report: Dictionary)
signal command_applied(entity_id: String, source: String, action: String, result: Dictionary)

const FORMAT := 1
const ID_KEYS := ["entity_id", "target_id", "source_id", "actor_id"]
const SKIP_EVENTS := ["npc.said", "gm_control.taken", "gm_control.released", "player.said"]
## Hearing range per volume: agents.hearing_<volume>. Clarity is full inside agents.clear_fraction of it.
const VOLUMES := ["whisper", "normal", "shout"]
const INSTANT := ["speak", "attack", "observe"]

var enabled := true
## False stops the automatic flush and poll timers; flush() and poll() still work when called.
var auto_run := true
var bridge_root: String = ("res://content/" if OS.has_feature("editor") else "user://content/") + "agent_bridge"
var agents_root: String = ("res://content/" if OS.has_feature("editor") else "user://content/") + "agents"
# Loaded from GMTuning (agents.*) at start and whenever the campaign's tuning changes; scripts may set them.
var flush_interval_sec := 0.0
var poll_interval_sec := 0.0
var move_timeout_sec := 0.0
var arrive_distance := 0.0

var _assigned: Dictionary = {}   # entity_id -> {agent_id, control_mode}
var _pending: Dictionary = {}    # entity_id -> Array of observations
var _gm: Dictionary = {}         # entity_id -> {reason, started_msec, timeout_sec, log}
var _moves: Dictionary = {}      # entity_id -> {target, path, deadline_msec, source, direct, best, progress_msec, repaths}
var _steer: Dictionary = {}      # entity_id -> {dir, until_msec, source}
var _routines: Dictionary = {}   # entity_id -> {kind, args, index, waiting_until, counter, next_msec}
var pathfinder := GMPathfinder.new()
var repath_interval_sec := 0.0
const ROUTINES := ["follow", "patrol", "guard_area", "wander", "flee", "none"]
var max_macro_depth := 0
var macro_root := "res://content/macros"
var sight_range := 0.0         # how far an NPC notices doors and entities (nearby, observe)
var interact_reach := 0.0      # how close an NPC must be to use an entity
var door_lookahead := 0.0      # moving NPCs open doors this far ahead
var _ai_paths: Dictionary = {} # component AI path cache: instance id -> {target, path, at}
var _macros: Dictionary = {}     # entity_id -> {id, steps, index, loop, params, origin, active, started_msec, runs}
var _executors: Dictionary = {}  # action -> Callable(entity: Node, args: Dictionary) -> {ok, detail}
var player: Node2D = null  ## the listener origin for player speech; the game sets it
var spawn_parent: Node = null  ## where cast avatars spawn; defaults to the current scene
var _status_dirty := true
var _since_flush := 0.0
var _since_poll := 0.0
var _seq := 0

func _on_tuning_changed(_keys: Array) -> void:
    apply_tuning()

## Read this manager's values from GMTuning (agents.*).
func apply_tuning() -> void:
    flush_interval_sec = GMTuning.number("agents.flush_seconds")
    poll_interval_sec = GMTuning.number("agents.poll_seconds")
    move_timeout_sec = GMTuning.number("agents.move_timeout")
    arrive_distance = GMTuning.number("agents.arrive_distance")
    repath_interval_sec = GMTuning.number("agents.repath_seconds")
    sight_range = GMTuning.number("agents.sight_range")
    interact_reach = GMTuning.number("agents.interact_reach")
    door_lookahead = GMTuning.number("agents.door_lookahead")
    max_macro_depth = GMTuning.integer("agents.max_macro_depth")

func _ready() -> void:
    apply_tuning()
    GMTuning.connect_changed(_on_tuning_changed)  # a bound method: freed with this node, unlike a lambda
    var bus := get_node_or_null("/root/GMEvents")
    if bus != null:
        bus.event_published.connect(_on_event)
    refresh_assignments()
    var checkpoints := get_node_or_null("/root/GMCheckpoints")
    if checkpoints != null:
        checkpoints.register_provider("npc_control", capture_control, restore_control, validate_control)
    var saves := get_node_or_null("/root/GMSaves")
    if saves != null and saves.has_method("register_extra"):
        saves.register_extra("npc_control", capture_control, restore_control)
    var ui := get_node_or_null("/root/GMUI")
    if ui != null:
        ui.register_action("player_say", func(_args: Dictionary, text: String) -> bool:
            var ok := chat(text)
            ui.close_screen("chat")
            return ok)

# ------------------------------------------------------------------ assignments

func refresh_assignments() -> void:
    _assigned.clear()
    var dir := GMFileUtil.open(agents_root.path_join("assignments"))
    if dir == null:
        return
    for file_name in dir.get_files():
        if not file_name.ends_with(".json"):
            continue
        var parser := JSON.new()
        if parser.parse(FileAccess.get_file_as_string(agents_root.path_join("assignments").path_join(file_name))) != OK:
            continue
        var rec: Variant = parser.data
        if rec is Dictionary and rec.get("entity_id") is String and rec.get("agent_id") is String:
            _assigned[str(rec.entity_id)] = {"agent_id": str(rec.agent_id), "control_mode": str(rec.get("control_mode", "gm_directed"))}

## Agent-played NPCs in the world without a character sheet. Casting gives one; this lists any that slipped through.
func missing_sheets() -> Array:
    var out: Array = []
    for entity_id in _assigned:
        var node := _find(entity_id)
        if node != null and node != player and _component(node, "sheet") == null:
            out.append(entity_id)
    out.sort()
    return out

func is_agent_driven(entity_id: String) -> bool:
    return _assigned.has(entity_id) and ["autonomous", "gm_directed"].has(_assigned[entity_id].control_mode)

func is_gm_controlled(entity_id: String) -> bool:
    return _gm.has(entity_id)

# ------------------------------------------------------------------ observations

func _find(entity_id: String) -> Node:
    for node in get_tree().get_nodes_in_group("gm_persistent"):
        if str(node.get_meta("gm_save_id", "")) == entity_id:
            return node
    return null

func _save_id_of(value: Variant) -> String:
    var path := ""
    if value is NodePath:
        path = str(value)
    elif value is String and str(value).begins_with("/root"):
        path = str(value)
    if path.is_empty():
        return ""
    var node := get_node_or_null(path)
    return str(node.get_meta("gm_save_id", "")) if node != null else ""

func _on_event(event_name: StringName, payload: Dictionary) -> void:
    if not enabled or SKIP_EVENTS.has(String(event_name)):
        return
    var clean := {}
    for key in payload:
        var as_id := _save_id_of(payload[key])
        clean[key] = as_id if not as_id.is_empty() else payload[key]
    var ids: Array[String] = []
    var source := _save_id_of(payload.get("entity_path", ""))
    if not source.is_empty():
        ids.append(source)
    for key in ID_KEYS:
        if clean.get(key) is String and not ids.has(str(clean[key])):
            ids.append(str(clean[key]))
    clean.erase("entity_path")
    for entity_id in ids:
        if _assigned.has(entity_id) or _gm.has(entity_id):
            observe(entity_id, String(event_name), clean)

## Record something an NPC's agent should know about.
func observe(entity_id: String, event: String, payload: Dictionary = {}) -> void:
    var frame: Variant = _macros.get(entity_id)
    while frame != null:  # the innermost waiting step wins; outer ones end the nested macros below them
        if bool(frame.active) and str(frame.steps[int(frame.index)].get("until_event", "")) == event:
            _unwind(entity_id, frame)
            _macro_step_done(entity_id, true, "saw %s" % event)
            break
        frame = frame.parent
    var list: Array = _pending.get(entity_id, [])
    list.append({"event": event, "payload": payload.duplicate(true), "tick": int(Time.get_ticks_msec() / 1000)})
    while list.size() > GMTuning.integer("agents.max_observations"):
        list.pop_front()
    _pending[entity_id] = list

## The player approaches one NPC and addresses it without words. The agent decides how to react.
func player_addresses(entity_id: String) -> void:
    observe(entity_id, "player.addressed", {})
    flush()

## Chat input: plain text speaks normally, "/w text" whispers, "/s text" shouts.
func chat(line: String) -> bool:
    var feedback := get_node_or_null("/root/GMFeedback")
    if feedback != null and not feedback.from_chat(line).is_empty():
        return true  # a message to the GM; no NPC hears it
    var text := line.strip_edges()
    var volume := "normal"
    if text.begins_with("/w "):
        volume = "whisper"
        text = text.substr(3)
    elif text.begins_with("/s "):
        volume = "shout"
        text = text.substr(3)
    return player_speaks(text, volume) >= 0

## How clearly an NPC at this distance hears this volume: 1 is perfect, 0 is not at all.
static func clarity(distance: float, volume: String) -> float:
    var reach := hearing(volume)
    var ratio := distance / reach
    var clear := GMTuning.number("agents.clear_fraction")
    if ratio <= clear:
        return 1.0
    return clampf((1.0 - ratio) / (1.0 - clear), 0.0, 1.0)

## How far a volume carries (agents.hearing_<volume>); unknown volumes carry as normal speech.
static func hearing(volume: String) -> float:
    return GMTuning.number("agents.hearing_%s" % (volume if VOLUMES.has(volume) else "normal"))

func _listeners(volume: String) -> Array:
    var origin := player.global_position if is_instance_valid(player) else Vector2.ZERO
    var out: Array = []
    for entity_id in _assigned:
        var node := _find(entity_id)
        if not (node is Node2D):
            continue
        var distance := origin.distance_to((node as Node2D).global_position)
        var c := clarity(distance, volume)
        if c > 0.0:
            out.append({"entity_id": entity_id, "distance": int(distance), "clarity": snappedf(c, 0.01)})
    return out

## The player says something into the world. Returns how many NPCs heard any of it.
func player_speaks(text: String, volume := "normal", via := "text") -> int:
    var clean := text.strip_edges().left(GMTuning.integer("agents.max_heard"))
    if clean.is_empty():
        return -1
    if not VOLUMES.has(volume):
        volume = "normal"
    GMEvents.publish(&"player.said", {"text": clean, "volume": volume, "via": via})
    var heard := _listeners(volume)
    for h in heard:
        observe(h.entity_id, "player.spoke", {"text": clean, "volume": volume, "distance": h.distance, "clarity": h.clarity, "via": via})
    if not heard.is_empty():
        flush()
    return heard.size()

## The player spoke into the microphone. The WAV goes to the agents' inbox for transcription.
func player_voice(wav: PackedByteArray, volume := "") -> int:
    var audio_dir := bridge_root.path_join("inbox/audio")
    if not GMFileUtil.exists(bridge_root.path_join("inbox")) or wav.size() < 44:
        return -1
    var level := volume if VOLUMES.has(volume) else estimate_volume(wav)
    var heard := _listeners(level)
    if heard.is_empty():
        return 0
    GMFileUtil.make_dir(audio_dir)
    var file_name := "voice_%d_%d.wav" % [Time.get_ticks_msec(), randi() % 100000]
    if GMFileUtil.write_atomic(audio_dir.path_join(file_name), wav) != OK:
        return -1
    for h in heard:
        observe(h.entity_id, "player.voice", {"file": file_name, "volume": level, "distance": h.distance, "clarity": h.clarity})
    flush()
    return heard.size()

## Loudness of 16-bit PCM WAV data: whisper, normal, or shout, from its RMS level.
static func estimate_volume(wav: PackedByteArray) -> String:
    var start := 44
    var count := (wav.size() - start) / 2
    if count <= 0:
        return "normal"
    var step := maxi(1, count / GMTuning.integer("agents.voice_samples"))
    var total := 0.0
    var n := 0
    for i in range(0, count, step):
        var v := float(wav.decode_s16(start + i * 2)) / 32768.0
        total += v * v
        n += 1
    var rms := sqrt(total / maxf(1.0, float(n)))
    return "whisper" if rms < 0.03 else ("shout" if rms > 0.3 else "normal")

# ------------------------------------------------------------------ microphone

var _mic_player: AudioStreamPlayer
var _record: AudioEffectRecord

## Push-to-talk: start recording the microphone. Needs audio/driver/enable_input in project settings.
func start_listening() -> bool:
    if _record == null:
        var bus := AudioServer.get_bus_index("GMMic")
        if bus < 0:
            AudioServer.add_bus()
            bus = AudioServer.bus_count - 1
            AudioServer.set_bus_name(bus, "GMMic")
            AudioServer.set_bus_mute(bus, true)
            AudioServer.add_bus_effect(bus, AudioEffectRecord.new())
        _record = AudioServer.get_bus_effect(bus, 0) as AudioEffectRecord
        _mic_player = AudioStreamPlayer.new()
        _mic_player.stream = AudioStreamMicrophone.new()
        _mic_player.bus = "GMMic"
        add_child(_mic_player)
    if _record == null:
        return false
    _mic_player.play()
    _record.set_recording_active(true)
    return true

## Push-to-talk released: send what was said. Returns how many NPCs heard it, or -1.
func stop_listening() -> int:
    if _record == null or not _record.is_recording_active():
        return -1
    _record.set_recording_active(false)
    _mic_player.stop()
    var clip := _record.get_recording()
    if clip == null:
        return -1
    var tmp := "user://gm_mic_clip.wav"
    if clip.save_to_wav(tmp) != OK:
        return -1
    return player_voice(FileAccess.get_file_as_bytes(tmp))

func _state(entity_id: String) -> Dictionary:
    var node := _find(entity_id)
    var state := {"gm_control": _gm.has(entity_id), "moving": _moves.has(entity_id), "present": node != null,
        "macro": _macro_ids(entity_id) if _macros.has(entity_id) else "none",
        "steering": _steer.has(entity_id), "routine": str(_routines[entity_id].kind) if _routines.has(entity_id) else "none",
        "nearby": nearby(node) if node != null else {}}
    var schedules := get_node_or_null("/root/GMSchedules")
    var plan: Dictionary = schedules.describe(entity_id) if schedules != null and node != null else {}
    if not plan.is_empty():
        state["schedule"] = plan
    var quests := get_node_or_null("/root/GMQuests")
    if quests != null:
        var given: Array = quests.given_by(entity_id)
        var involved: Array = quests.involving(entity_id)
        if not given.is_empty():
            state["quests_given"] = given
        if not involved.is_empty():
            state["player_quests_about_you"] = involved
    var clock := get_node_or_null("/root/GMClock")
    if clock != null:
        state["time"] = {"day": clock.day(), "clock": GMClockManager.format(clock.minute_of_day()), "phase": clock.phase()}
    if node is Node2D:
        state["position"] = [snappedf((node as Node2D).global_position.x, 0.1), snappedf((node as Node2D).global_position.y, 0.1)]
    var health := _component(node, "health")
    if health != null:
        state["health"] = health.current_health
        state["max_health"] = health.max_health
    var effects := _component(node, "effects")
    if effects != null:
        state["effects"] = effects.summary()
    var look := _component(node, "appearance")
    var looks := get_node_or_null("/root/GMAppearance")
    if look != null and looks != null and not (look.spec as Dictionary).is_empty():
        state["appearance"] = {"spec": (look.spec as Dictionary).duplicate(true), "text": looks.summary_text(look.spec)}
    if _component(node, "inventory") != null:
        state["gear"] = GMItemDatabase.summary(node)
    var sheet := _component(node, "sheet")
    if sheet != null:
        state["sheet"] = {"attributes": sheet.effective_attributes(), "trackers": sheet.trackers.duplicate(), "skills": sheet.skills.duplicate(),
            "level": sheet.level, "progress": sheet.progress_summary()}
        if not GMProgression.module_for(sheet).is_empty():
            state["practice"] = GMProgression.progress_of(sheet)  # exercise toward each skill's next rank
        if not GMRest.module_for(node).is_empty():
            state["rest"] = {"hours_to_recover": GMRest.hours_to_recover(node), "threat_near": GMRest.threat_near(node as Node2D, float(GMRest.module_for(node).get("hostile_radius", 0))) != null if node is Node2D else false}
        if not GMNeeds.module_for(node).is_empty() and GMNeeds.applies(node):
            state["needs"] = GMNeeds.summary(node)  # hunger, thirst, fatigue and their levels (docs/NEEDS.md)
        if not GMBuild.module_for(node).is_empty():
            state["build"] = GMBuild.summary(node)  # pieces it has materials and tools for (docs/BUILDING.md)
        if not GMWork.module_for(node).is_empty():
            state["work"] = GMWork.summary(node)  # doable actions here and the current job (docs/TOOLS.md)
        if not GMCrafting.module_for(node).is_empty():
            state["crafting"] = GMCrafting.summary(node)  # ingredients and what is known of them, enchantments, stations (docs/CRAFTING.md)
        var fight := GMCombatRules.summary_of(node)
        if not fight.is_empty():
            state["combat"] = fight  # armor class, attack and damage bonus, saves, conditions (docs/COMBAT.md)
        if not GMMagic.module_for(node).is_empty():
            state["magic"] = {"resource": GMMagic.resource(node), "spells": GMMagic.known(node), "concentrating": sheet.concentrating,
                "spellmakers": GMMagic.spellmakers_near(node as Node2D).map(func(m: Node) -> String: return str(m.get_meta("gm_save_id", m.name))) if node is Node2D else [],
                "known_effects": GMMagic.known_effects(node)}
    return state

func _list(dir_path: String, prefix: String) -> Array[String]:
    var out: Array[String] = []
    var dir := GMFileUtil.open(dir_path)
    if dir == null:
        return out
    for file_name in dir.get_files():
        if file_name.begins_with(prefix) and file_name.ends_with(".json"):
            out.append(file_name)
    out.sort()
    return out

## Write pending observations as one batch. Returns the file name, or "" when nothing was written.
func flush() -> String:
    if _pending.is_empty():
        return ""
    var inbox := bridge_root.path_join("inbox")
    if not GMFileUtil.exists(inbox):
        return ""  # no agent runtime has run here; observations stay capped in memory
    var existing := _list(inbox, "batch_")
    while existing.size() >= GMTuning.integer("agents.max_inbox_files"):
        GMFileUtil.remove(inbox.path_join(existing.pop_front()))
    var entities := {}
    for entity_id in _pending:
        entities[entity_id] = {"observations": _pending[entity_id], "state": _state(entity_id)}
    _seq = (_seq + 1) % 1000000
    var file_name := "batch_%d_%06d.json" % [int(Time.get_unix_time_from_system() * 1000.0), _seq]
    if GMFileUtil.write_atomic(inbox.path_join(file_name), JSON.stringify({"format": FORMAT, "entities": entities}).to_utf8_buffer()) != OK:
        return ""
    _pending.clear()
    return file_name

# ---------------------------------------------------------------------- commands

## Apply every command file waiting in the outbox. Returns the number of commands handled.
func poll() -> int:
    var outbox := bridge_root.path_join("outbox")
    var handled := 0
    for file_name in _list(outbox, "cmd_"):
        var path := outbox.path_join(file_name)
        var parser := JSON.new()
        var ok := parser.parse(FileAccess.get_file_as_string(path)) == OK
        GMFileUtil.remove(path)
        if not ok or not (parser.data is Dictionary) or int(parser.data.get("format", 0)) != FORMAT or not (parser.data.get("commands") is Array):
            push_warning("GMAgents: ignored invalid command file %s" % file_name)
            continue
        for cmd in parser.data.commands:
            if cmd is Dictionary and cmd.get("entity_id") is String:
                _dispatch(cmd)
                handled += 1
    return handled

func _dispatch(cmd: Dictionary) -> void:
    var entity_id := str(cmd.entity_id)
    var args: Dictionary = cmd.get("args", {}) if cmd.get("args", {}) is Dictionary else {}
    match str(cmd.get("kind", "")):
        "action":
            var result := _agent_action(entity_id, str(cmd.get("action", "")), args)
            if str(cmd.get("action", "")) != "speak" or not bool(result.ok):
                observe(entity_id, "agent_result." + ("applied" if result.ok else "failed"),
                    {"action": str(cmd.get("action", "")), "detail": result.detail, "request_id": str(cmd.get("request_id", ""))})
        "gm_take":
            take_control(entity_id, str(cmd.get("reason", "")), float(cmd.get("timeout_sec", GMTuning.number("agents.gm_control_timeout"))))
        "gm_command":
            command(entity_id, str(cmd.get("action", "")), args, "now" if str(cmd.get("mode", "")) == "now" else "queue")
        "gm_queue":
            if str(cmd.get("op", "")) == "skip":
                skip(entity_id)
            elif str(cmd.get("op", "")) == "clear":
                clear_queue(entity_id)
        "gm_release":
            release(entity_id)
        "gm_spawn":
            var pos: Array = cmd.get("position", [0, 0]) if cmd.get("position", [0, 0]) is Array else [0, 0]
            spawn_avatar(entity_id, str(cmd.get("scene", "")), str(cmd.get("blueprint_id", "")),
                Vector2(float(pos[0]) if pos.size() > 0 else 0.0, float(pos[1]) if pos.size() > 1 else 0.0), str(cmd.get("role_id", "")),
                cmd.get("components", {}) if cmd.get("components", {}) is Dictionary else {}, str(cmd.get("name", "")))
        "gm_despawn":
            release(entity_id, "the avatar was removed")
            var node := _find(entity_id)
            if node != null:
                GMWorld.despawn_entity(node)
        "refresh_assignments":
            refresh_assignments()
        "gm_sheet":
            # Casting a character onto an avatar already in the world: its sheet, effects, and look.
            var node := _find(entity_id)
            var runtime: Node = node.get_node_or_null("RuntimeComponents") if node != null else null
            if runtime != null and cmd.get("components") is Dictionary:
                var defs: Array = []
                for kind in cmd.components:
                    if cmd.components[kind] is Dictionary and ["sheet", "effects", "appearance"].has(str(kind)):
                        defs.append({"type": str(kind), "component_id": str(kind), "values": cmd.components[kind]})
                runtime.add_components(defs)
                if not str(cmd.get("name", "")).is_empty():
                    var context: Dictionary = (node.get_meta("gm_blueprint_context", {}) as Dictionary).duplicate(true)
                    context["name"] = str(cmd.name).left(GMTuning.integer("agents.name_max"))
                    GMFileUtil.set_node_meta(node, "gm_blueprint_context", context)
                refresh_assignments()
        "gm_appearance":
            # GM or Director restyle: new clothes, a haircut, a scar.
            var looks := get_node_or_null("/root/GMAppearance")
            if looks != null and cmd.get("spec") is Dictionary:
                looks.apply_to_entity(_find(entity_id), cmd.spec)
        "gm_quest":
            # GM or Director: prepare a quest offer from this resident. {kind?}
            var quests := get_node_or_null("/root/GMQuests")
            if quests != null:
                var made: Dictionary = quests.prepare_offer(entity_id, str(cmd.get("quest_kind", "")), "gm")
                GMEvents.publish(&"gm_quest.result", {"entity_id": entity_id, "ok": made.ok, "detail": made.detail})
        "gm_schedule":
            # GM: {op: set, schedule: {routine, blocks?, places?}} | {op: clear}
            var schedules := get_node_or_null("/root/GMSchedules")
            if schedules != null:
                var done: Dictionary = schedules.clear_schedule(entity_id) if str(cmd.get("op", "set")) == "clear" else \
                    schedules.set_schedule(entity_id, cmd.get("schedule", {}) if cmd.get("schedule", {}) is Dictionary else {})
                GMEvents.publish(&"gm_schedule.result", {"entity_id": entity_id, "ok": done.ok, "detail": done.detail})
        "gm_award":
            # GM or Director: {amount, reason} experience for this character.
            var sheet := _component(_find(entity_id), "sheet")
            if sheet != null:
                sheet.gain_xp(clampf(float(cmd.get("amount", 0.0)), 0.0, GMTuning.number("agents.xp_award_max")), "gm: " + str(cmd.get("reason", "")).left(GMTuning.integer("agents.note_max")))
        "gm_advance":
            # GM: {op: approve | reject, index} for a raise waiting on approval.
            var sheet := _component(_find(entity_id), "sheet")
            if sheet != null:
                var done: Dictionary = sheet.decide(int(cmd.get("index", 0)), str(cmd.get("op", "")) == "approve")
                GMEvents.publish(&"gm_advance.result", {"entity_id": entity_id, "ok": done.ok, "detail": done.detail})
        "gm_clock":
            # GM: {op: set, day, hour, minute} | {op: rate, minutes_per_second} | {op: pause} | {op: run}. entity_id is "world".
            var clock := get_node_or_null("/root/GMClock")
            if clock != null:
                match str(cmd.get("op", "")):
                    "set": clock.set_time(int(cmd.get("day", clock.day())), int(cmd.get("hour", GMTuning.integer("clock.start_hour"))), int(cmd.get("minute", 0)))
                    "rate": clock.minutes_per_second = clampf(float(cmd.get("minutes_per_second", 1.0)), 0.0, GMTuning.number("clock.max_rate"))
                    "pause": clock.running = false
                    "run": clock.running = true
        "gm_configure":
            # GM: {component, values} changes one entity's component config, keeping its state; saved with it.
            var node := _find(entity_id)
            var comp := _component(node, str(cmd.get("component", ""))) if node != null else null
            var values: Dictionary = cmd.get("values", {}) if cmd.get("values") is Dictionary else {}
            var done := {"ok": false, "detail": "no %s component on %s" % [str(cmd.get("component", "")), entity_id]}
            if comp != null and not values.is_empty():
                comp.reconfigure(values)
                var definition: Dictionary = (node.get_meta("gm_entity_definition", {}) as Dictionary).duplicate(true)
                for c in definition.get("components", []):
                    if c is Dictionary and str(c.get("type", "")) == str(cmd.component):
                        var kept: Dictionary = c.get("values", {}) if c.get("values") is Dictionary else {}
                        kept.merge(values, true)
                        c["values"] = kept
                node.set_meta("gm_entity_definition", definition)
                if comp is GMInventoryComponent:
                    (comp as GMInventoryComponent)._settle()
                    GMItemDatabase.sync(node)
                done = {"ok": true, "detail": "set %s on %s" % [", ".join(values.keys()), entity_id]}
            GMEvents.publish(&"gm_configure.result", {"entity_id": entity_id, "ok": done.ok, "detail": done.detail})
        "gm_item":
            # GM or Director: {op: give, item} | {op: give, generate: {module?, item_level?, base?, kinds?, tier?, seed?}} | {op: take, uid}
            var node := _find(entity_id)
            var done := {"ok": false, "detail": "no such entity"}
            if node != null and str(cmd.get("op", "give")) == "take":
                var inv := _component(node, "inventory")
                var gone: Dictionary = inv.remove_item(str(cmd.get("uid", ""))) if inv != null else {}
                done = {"ok": not gone.is_empty(), "detail": "took %s" % GMItemDatabase.title_of(gone) if not gone.is_empty() else "no such item"}
            elif node != null:
                var item: Dictionary = cmd.get("item", {}) if cmd.get("item") is Dictionary else {}
                if item.is_empty() and cmd.get("generate") is Dictionary:
                    var g: Dictionary = cmd.generate
                    var sheet := _component(node, "sheet")
                    var module := GMRules.module("items", str(g.module)) if g.has("module") else GMRules.for_system(str(sheet.system_id) if sheet != null else "", "items")
                    item = GMItemDatabase.generate(module, int(g.get("item_level", 1)), str(g.get("seed", "%s:%d" % [entity_id, Time.get_ticks_usec()])),
                        str(g.get("base", "")), g.get("kinds", []) if g.get("kinds") is Array else [], str(g.get("tier", "")))
                done = GMItemDatabase.receive(node, item) if not item.is_empty() else {"ok": false, "detail": "nothing fits that request"}
            GMEvents.publish(&"gm_item.result", {"entity_id": entity_id, "ok": done.ok, "detail": done.detail})
        "gm_spell":
            # GM or Director: {op: grant | revoke, spell} (docs/MAGIC.md)
            var node := _find(entity_id)
            var done := GMMagic.grant(node, str(cmd.get("spell", "")), str(cmd.get("op", "grant")) == "revoke") if node != null else {"ok": false, "detail": "no such entity"}
            GMEvents.publish(&"gm_spell.result", {"entity_id": entity_id, "ok": done.ok, "detail": done.detail})
        "gm_crafting":
            # GM or Director: {op: teach, ingredients: {base: [effects]}, enchantments: [effects]} (docs/CRAFTING.md)
            var node := _find(entity_id)
            var done := GMCrafting.teach(node, cmd.get("ingredients", {}) if cmd.get("ingredients") is Dictionary else {},
                cmd.get("enchantments", []) if cmd.get("enchantments") is Array else []) if node != null else {"ok": false, "detail": "no such entity"}
            GMEvents.publish(&"gm_crafting.result", {"entity_id": entity_id, "ok": done.ok, "detail": done.detail})
        "gm_effect":
            # GM-applied buff, debuff, or status: {op: add | remove, effect: {...} | effect_id}
            var effects := _component(_find(entity_id), "effects")
            if effects != null:
                if str(cmd.get("op", "add")) == "remove":
                    effects.remove_effect(str(cmd.get("effect_id", "")))
                elif cmd.get("effect") is Dictionary:
                    effects.add_effect((cmd.effect as Dictionary).merged({"source": "gm"}, true))

func _agent_action(entity_id: String, action: String, args: Dictionary) -> Dictionary:
    _drop_schedule_move(entity_id)
    if _gm.has(entity_id):
        return {"ok": false, "detail": "the GM has direct control"}
    if not is_agent_driven(entity_id):
        return {"ok": false, "detail": "this entity is not agent-controlled"}
    var node := _find(entity_id)
    if node == null:
        return {"ok": false, "detail": "the entity is not in the world"}
    var result := _execute(node, entity_id, action, args, "agent")
    command_applied.emit(entity_id, "agent", action, result)
    return result

# -------------------------------------------------------------------- GM control

## Take an NPC away from its agent and its component AI. Use only when direct control is necessary.
func take_control(entity_id: String, reason: String, timeout_sec := -1.0) -> bool:
    if timeout_sec < 0.0:
        timeout_sec = GMTuning.number("agents.gm_control_timeout")
    var node := _find(entity_id)
    if node == null or reason.strip_edges().is_empty():
        return false
    _moves.erase(entity_id)
    _steer.erase(entity_id)
    var now := Time.get_ticks_msec()
    _gm[entity_id] = {"reason": reason.left(GMTuning.integer("agents.reason_max")), "started_msec": now, "idle_since_msec": now,
        "timeout_sec": maxf(0.1, timeout_sec), "log": [], "queue": []}
    _update_ai(entity_id)
    _status_dirty = true
    GMEvents.publish(&"gm_control.taken", {"entity_id": entity_id, "reason": reason.left(GMTuning.integer("agents.reason_max"))})
    control_taken.emit(entity_id, reason)
    return true

## Queue an action for a GM-controlled NPC. mode "now" interrupts the in-progress action and goes first.
## Returns the result when the action ran at once, otherwise its place in the queue.
func command(entity_id: String, action: String, args: Dictionary = {}, mode := "queue") -> Dictionary:
    if not _gm.has(entity_id):
        return {"ok": false, "detail": "take control first"}
    if _find(entity_id) == null:
        release(entity_id, "the entity left the world")
        return {"ok": false, "detail": "the entity is not in the world"}
    var queue: Array = _gm[entity_id].queue
    var item := {"action": action, "args": args.duplicate(true), "status": "queued", "started_msec": 0, "result": {}}
    if mode == "now":
        if not queue.is_empty() and str(queue[0].status) == "in_progress":
            _moves.erase(entity_id)
            _log(entity_id, queue.pop_front(), {"ok": false, "detail": "interrupted"})
        queue.push_front(item)
    else:
        queue.append(item)
    _status_dirty = true
    _advance(entity_id)
    if not item.result.is_empty():
        return item.result
    return {"ok": true, "detail": "queued", "position": queue.find(item)}

## The GM queue for an NPC, in-progress item first.
func queue_of(entity_id: String) -> Array:
    return (_gm[entity_id].queue as Array).duplicate(true) if _gm.has(entity_id) else []

## Drop the in-progress action and continue with the next one.
func skip(entity_id: String) -> bool:
    if not _gm.has(entity_id) or (_gm[entity_id].queue as Array).is_empty():
        return false
    _moves.erase(entity_id)
    _log(entity_id, (_gm[entity_id].queue as Array).pop_front(), {"ok": false, "detail": "skipped"})
    _advance(entity_id)
    return true

func clear_queue(entity_id: String) -> void:
    if _gm.has(entity_id):
        _moves.erase(entity_id)
        (_gm[entity_id].queue as Array).clear()
        _gm[entity_id].idle_since_msec = Time.get_ticks_msec()
        _status_dirty = true

func _summary(action: String, args: Dictionary) -> String:
    if action == "speak":
        var words := str(args.get("text", ""))
        return "speak: %s" % (words.left(GMTuning.integer("agents.summary_max")) if not words.is_empty() else str(args.get("vocalize", args.get("emote", ""))))
    if args.has("x"):
        return "%s to %s,%s" % [action, _num(args.get("x")), _num(args.get("y"))]
    if args.has("target") or args.has("toward"):
        return "%s %s" % [action, str(args.get("target", args.get("toward", "")))]
    if action == "wait":
        return "wait %ss" % _num(args.get("seconds", 1))
    return action

func _log(entity_id: String, item: Dictionary, result: Dictionary) -> void:
    item["result"] = result
    (_gm[entity_id].log as Array).append(_summary(str(item.action), item.args) + ("" if result.ok else " (%s)" % str(result.detail)))
    command_applied.emit(entity_id, "gm", str(item.action), result)
    _status_dirty = true

## Start queued actions until one needs time (move, wait) or the queue is empty.
func _advance(entity_id: String) -> void:
    var queue: Array = _gm[entity_id].queue
    var node := _find(entity_id)
    while not queue.is_empty():
        var head: Dictionary = queue[0]
        if str(head.status) == "in_progress":
            return
        if node == null:
            return
        if str(head.action) == "wait":
            head.status = "in_progress"
            head.started_msec = Time.get_ticks_msec()
            _status_dirty = true
            return
        var result := _execute(node, entity_id, str(head.action), head.args, "gm")
        if result.ok and (_moves.has(entity_id) or _steer.has(entity_id)):
            head.status = "in_progress"
            head.started_msec = Time.get_ticks_msec()
            head.result = result
            _status_dirty = true
            return
        _log(entity_id, queue.pop_front(), result)
    _gm[entity_id].idle_since_msec = Time.get_ticks_msec()

func _num(value: Variant) -> String:
    var f := float(value)
    return str(int(f)) if is_equal_approx(f, roundf(f)) else str(snappedf(f, 0.1))

## Hand the NPC back. Its agent receives a gm.released observation with what its body did.
func release(entity_id: String, why := "released by the GM") -> Dictionary:
    if not _gm.has(entity_id):
        return {}
    var info: Dictionary = _gm[entity_id]
    _gm.erase(entity_id)
    _moves.erase(entity_id)
    _status_dirty = true
    var report := {"reason": info.reason, "ended": why, "seconds": int((Time.get_ticks_msec() - int(info.started_msec)) / 1000),
        "actions": (info.log as Array).duplicate(), "unfinished": (info.queue as Array).map(func(i: Dictionary) -> String: return _summary(str(i.action), i.args))}
    _steer.erase(entity_id)
    _update_ai(entity_id)
    if _assigned.has(entity_id):
        observe(entity_id, "gm.released", report)
    GMEvents.publish(&"gm_control.released", {"entity_id": entity_id, "ended": why})
    control_released.emit(entity_id, report)
    return report

# ------------------------------------------------------------------ persistence

## GM control and its queue, for checkpoints and slot saves. An in-progress item restarts on restore.
func capture_control() -> Dictionary:
    var out := {}
    var now := Time.get_ticks_msec()
    for entity_id in _gm:
        var info: Dictionary = _gm[entity_id]
        var queue: Array = []
        for item in info.queue:
            queue.append({"action": str(item.action), "args": (item.args as Dictionary).duplicate(true)})
        out[entity_id] = {"reason": info.reason, "timeout_sec": info.timeout_sec, "log": (info.log as Array).duplicate(),
            "elapsed_sec": (now - int(info.started_msec)) / 1000.0, "idle_sec": (now - int(info.idle_since_msec)) / 1000.0, "queue": queue}
    var agents := {}
    for entity_id in _routines:
        agents[entity_id] = {"routine": {"kind": _routines[entity_id].kind, "args": (_routines[entity_id].args as Dictionary).duplicate(true)}}
    for entity_id in _macros:
        var frames: Array = _macro_chain(entity_id).map(func(f: Dictionary) -> Dictionary:
            return {"id": f.id, "params": (f.params as Dictionary).duplicate(true), "index": f.index, "origin": [f.origin.x, f.origin.y]})
        var entry: Dictionary = agents.get(entity_id, {})
        entry["macro"] = (frames[0] as Dictionary).merged({"nested": frames.slice(1)})
        entry.erase("routine")  # a macro's routine step restarts with the macro
        agents[entity_id] = entry
    for entity_id in _moves:
        var job: Dictionary = _moves[entity_id]
        if job.source == "agent":
            var entry: Dictionary = agents.get(entity_id, {})
            entry["move"] = {"target": [job.target.x, job.target.y], "direct": job.direct}
            agents[entity_id] = entry
    return {"controlled": out, "agents": agents}

func validate_control(data: Dictionary) -> bool:
    if not (data.get("controlled") is Dictionary) or not (data.get("agents", {}) is Dictionary):
        return false
    for entity_id in data.controlled:
        var info: Variant = data.controlled[entity_id]
        if not (info is Dictionary) or not (info.get("queue") is Array) or not (info.get("reason") is String):
            return false
        for item in info.queue:
            if not (item is Dictionary) or not (item.get("action") is String) or not (item.get("args", {}) is Dictionary):
                return false
    return true

func restore_control(data: Dictionary) -> bool:
    if not validate_control(data):
        return false
    var touched: Array = _gm.keys() + _moves.keys() + _routines.keys() + _steer.keys() + _macros.keys()
    _macros.clear()
    _gm.clear()
    _moves.clear()
    _steer.clear()
    _routines.clear()
    for entity_id in touched:
        _update_ai(entity_id)
    var now := Time.get_ticks_msec()
    for entity_id in data.controlled:
        var info: Dictionary = data.controlled[entity_id]
        var node := _find(str(entity_id))
        if node == null:
            continue
        var queue: Array = []
        for item in info.queue:
            queue.append({"action": str(item.action), "args": (item.get("args", {}) as Dictionary).duplicate(true), "status": "queued", "started_msec": 0, "result": {}})
        _gm[str(entity_id)] = {"reason": str(info.reason), "timeout_sec": float(info.get("timeout_sec", GMTuning.number("agents.gm_control_timeout"))),
            "started_msec": now - int(float(info.get("elapsed_sec", 0.0)) * 1000.0),
            "idle_since_msec": now - int(float(info.get("idle_sec", 0.0)) * 1000.0),
            "log": (info.get("log", []) as Array).duplicate(), "queue": queue}
        _update_ai(str(entity_id))
        _advance(str(entity_id))
    for entity_id in data.get("agents", {}):
        var entry: Dictionary = data.agents[entity_id] if data.agents[entity_id] is Dictionary else {}
        var node := _find(str(entity_id))
        if node == null or _gm.has(str(entity_id)):
            continue
        if entry.get("macro") is Dictionary:
            var saved: Dictionary = entry.macro
            var origin: Array = saved.get("origin", []) if saved.get("origin", []) is Array else []
            run_macro(str(entity_id), str(saved.get("id", "")), saved.get("params", {}) if saved.get("params", {}) is Dictionary else {},
                int(saved.get("index", 0)), Vector2(float(origin[0]), float(origin[1])) if origin.size() == 2 else null)
            for inner in (saved.get("nested", []) if saved.get("nested", []) is Array else []):
                if not _macros.has(str(entity_id)) or not (inner is Dictionary):
                    break
                var at: Array = inner.get("origin", []) if inner.get("origin", []) is Array else []
                var child := _macro_frame(str(entity_id), str(inner.get("id", "")), inner.get("params", {}) if inner.get("params", {}) is Dictionary else {},
                    int(inner.get("index", 0)), Vector2(float(at[0]), float(at[1])) if at.size() == 2 else (node as Node2D).global_position)
                if child.has("error"):
                    break
                var outer: Dictionary = _macros[str(entity_id)]
                outer.active = true
                outer.started_msec = now
                child.parent = outer
                _macros[str(entity_id)] = child
        if entry.get("routine") is Dictionary:
            set_routine(str(entity_id), {"kind": str(entry.routine.get("kind", "none"))} .merged(entry.routine.get("args", {}) if entry.routine.get("args", {}) is Dictionary else {}))
        if entry.get("move") is Dictionary and entry.move.get("target") is Array and entry.move.target.size() == 2:
            _goto(str(entity_id), node, Vector2(float(entry.move.target[0]), float(entry.move.target[1])), "agent", bool(entry.move.get("direct", false)))
    _status_dirty = true
    return true

func _write_status() -> void:
    if not _status_dirty or not DirAccess.dir_exists_absolute(bridge_root.path_join("inbox")):
        return
    var out := {}
    var now := Time.get_ticks_msec()
    for entity_id in _gm:
        var info: Dictionary = _gm[entity_id]
        var queue: Array = []
        for item in info.queue:
            queue.append({"action": str(item.action), "args": item.args, "status": str(item.status)})
        var idle_left := float(info.timeout_sec) - (now - int(info.idle_since_msec)) / 1000.0 if queue.is_empty() else float(info.timeout_sec)
        out[entity_id] = {"reason": info.reason, "queue": queue, "log": (info.log as Array).slice(-10), "idle_seconds_left": snappedf(idle_left, 0.1)}
    var routines := {}
    for entity_id in _routines:
        routines[entity_id] = str(_routines[entity_id].kind)
    for entity_id in _macros:
        routines[entity_id] = "macro:%s step %d" % [_macro_ids(entity_id), int(_macros[entity_id].index) + 1]
    GMFileUtil.write_atomic(bridge_root.path_join("status.json"), JSON.stringify({"format": FORMAT, "reported": true, "gm_controlled": out, "routines": routines,
        "missing_sheets": missing_sheets()}).to_utf8_buffer())
    _status_dirty = false

# ---------------------------------------------------------------------- casting

var blueprint_root := "res://content/blueprints"

## Spawn a cast avatar from its blueprint. Python's npc_cast queues this; the GM may also call it.
## `overrides` {component type: values} merge into the blueprint's components; types it lacks are added
## (a character from the pool brings its sheet, effects, and stats derived from the sheet).
func spawn_avatar(entity_id: String, scene: String, blueprint_id: String, position: Vector2, role_id := "", overrides: Dictionary = {}, display_name := "") -> Node:
    if not scene.begins_with("res://") or blueprint_id.contains("/") or blueprint_id.contains("..") or _find(entity_id) != null:
        return null
    var parser := JSON.new()
    if parser.parse(FileAccess.get_file_as_string(blueprint_root.path_join(blueprint_id + ".json"))) != OK or not (parser.data is Dictionary):
        return null
    var components: Array = ((parser.data as Dictionary).get("components", []) as Array).duplicate(true)
    var seen := {}
    for component in components:
        var kind := str(component.get("type", ""))
        seen[kind] = true
        if overrides.get(kind) is Dictionary:
            var values: Dictionary = component.get("values", {})
            values.merge(overrides[kind], true)
            component["values"] = values
    for kind in overrides:
        if not seen.has(kind) and overrides[kind] is Dictionary and GMEntityRuntime.ADAPTERS.has(str(kind)):
            components.append({"type": str(kind), "component_id": str(kind), "values": (overrides[kind] as Dictionary).duplicate(true)})
    var parent := spawn_parent if is_instance_valid(spawn_parent) else get_tree().current_scene
    var context := {"blueprint_id": blueprint_id, "cast_role": role_id}
    if not display_name.is_empty():
        context["name"] = display_name.left(GMTuning.integer("agents.name_max"))
    var node := GMWorld.spawn_entity(scene, parent, entity_id, {"components": components}, context, {})
    if node is Node2D:
        (node as Node2D).global_position = position
    refresh_assignments()
    return node

# --------------------------------------------------------------------- execution

## A game adds actions here. The callable receives (entity, args) and returns {ok, detail}.
func register_executor(action: String, handler: Callable) -> void:
    _executors[action] = handler

func unregister_executor(action: String) -> void:
    _executors.erase(action)

## Play synthesized speech from the NPC's position, shaped by the agent's voice choice.
func _play_voice(node: Node, file_name: String, voice: Dictionary) -> bool:
    if file_name.is_empty() or not file_name.begins_with("say_") or not file_name.ends_with(".wav") or file_name.contains("/"):
        return false
    var path := bridge_root.path_join("audio").path_join(file_name)
    if not FileAccess.file_exists(path):
        return false
    var stream := AudioStreamWAV.load_from_file(path)
    if stream == null:
        return false
    var speaker := node.get_node_or_null("Voice") as AudioStreamPlayer2D
    if speaker == null:
        speaker = AudioStreamPlayer2D.new()
        speaker.name = "Voice"
        node.add_child(speaker)
    speaker.stream = stream
    var pitch := GMTuning.pair("agents.voice_pitch")
    speaker.pitch_scale = clampf(pow(2.0, float(voice.get("pitch", 0.0)) / 12.0), pitch.x, pitch.y)  # pitch in semitones
    speaker.volume_db = linear_to_db(clampf(float(voice.get("volume", 1.0)), GMTuning.number("agents.voice_volume_min"), 1.0))
    speaker.play()
    return true

func _component(node: Node, component_type: String) -> Node:
    if node == null:
        return null
    for child in node.get_children():
        if child is GMEntityRuntime:
            return (child as GMEntityRuntime).get_component_by_type(component_type)
    return null

## Whether the NPC is following its own schedule: nothing from the agent or the GM drives it now.
func is_following(entity_id: String) -> bool:
    return not (_gm.has(entity_id) or (_moves.has(entity_id) and _moves[entity_id].source != "schedule") or _steer.has(entity_id)
        or _routines.has(entity_id) or _macros.has(entity_id))

func is_schedule_moving(entity_id: String) -> bool:
    return _moves.has(entity_id) and _moves[entity_id].source == "schedule"

## GMSchedules walks an entity without component AI to its next place. Only while nothing else drives it;
## any agent action or GM control replaces the move.
func schedule_move(entity_id: String, target: Vector2) -> Dictionary:
    var node := _find(entity_id)
    if node == null or not is_following(entity_id) or _moves.has(entity_id):
        return {"ok": false, "detail": "busy"}
    return _goto(entity_id, node, target, "schedule")

func _drop_schedule_move(entity_id: String) -> void:
    if is_schedule_moving(entity_id):
        _moves.erase(entity_id)

## Component AI runs only when nobody else drives: no GM control, steering, move, or routine.
func _update_ai(entity_id: String) -> void:
    var node := _find(entity_id)
    var sm := _component(node, "state_machine") if node != null else null
    if sm != null:
        sm.suspended = _gm.has(entity_id) or _moves.has(entity_id) or _steer.has(entity_id) or _routines.has(entity_id) or _macros.has(entity_id)

## A path from `from` to `to`: the scene's navigation map when it has regions, else the grid.
func find_path(from: Vector2, to: Vector2) -> PackedVector2Array:
    var map := get_viewport().world_2d.navigation_map if get_viewport() != null and get_viewport().world_2d != null else RID()
    if map.is_valid() and not NavigationServer2D.map_get_regions(map).is_empty() and NavigationServer2D.map_get_iteration_id(map) > 0:
        var nav := NavigationServer2D.map_get_path(map, from, to, true)
        if nav.size() > 1:
            return nav.slice(1)
    return pathfinder.find_path(from, to, get_tree())

func _goto(entity_id: String, node: Node, target: Vector2, source: String, direct := false) -> Dictionary:
    var movement := _component(node, "movement")
    if movement == null or not (node is Node2D):
        return {"ok": false, "detail": "this entity cannot move"}
    var from := (node as Node2D).global_position
    var path := PackedVector2Array([target]) if direct else find_path(from, target)
    if path.is_empty():
        return {"ok": false, "detail": "no path to %d,%d" % [int(target.x), int(target.y)]}
    var length := 0.0
    var prev := from
    for point in path:
        length += prev.distance_to(point)
        prev = point
    var speed := maxf(1.0, float(movement.speed))
    var now := Time.get_ticks_msec()
    _moves[entity_id] = {"target": target, "path": Array(path), "source": source, "direct": direct, "repaths": 0,
        "deadline_msec": now + int(length / speed * GMTuning.number("agents.move_time_factor") * 1000.0 + move_timeout_sec * 1000.0), "best": from.distance_to(target), "progress_msec": now}
    _update_ai(entity_id)
    return {"ok": true, "detail": "moving to %d,%d%s" % [int(target.x), int(target.y), " directly" if direct else " (%d waypoints)" % path.size()]}

func _target_of(args: Dictionary) -> Variant:
    if args.has("toward"):
        var other := _find(str(args.toward))
        return (other as Node2D).global_position if other is Node2D else null
    if args.has("x") and args.has("y"):
        return Vector2(float(args.x), float(args.y))
    return null

## Give an agent-driven NPC a standing routine. kind "none" ends it. Returns {ok, detail}.
func set_routine(entity_id: String, args: Dictionary) -> Dictionary:
    var kind := str(args.get("kind", ""))
    var node := _find(entity_id)
    if not ROUTINES.has(kind):
        return {"ok": false, "detail": "kind must be one of %s" % ", ".join(ROUTINES)}
    if node == null or _component(node, "movement") == null or not (node is Node2D):
        return {"ok": false, "detail": "this entity cannot move"}
    if _moves.has(entity_id) and _moves[entity_id].source == "routine":
        _moves.erase(entity_id)
    if kind == "none":
        _routines.erase(entity_id)
        _update_ai(entity_id)
        return {"ok": true, "detail": "no routine"}
    var here := (node as Node2D).global_position
    var clean := {}
    match kind:
        "follow", "flee":
            var key := "target" if kind == "follow" else "from"
            if _find(str(args.get(key, ""))) == null:
                return {"ok": false, "detail": "%s needs %s: an entity id" % [kind, key]}
            clean[key] = str(args[key])
            var span := GMTuning.pair("agents.routine_distance")
            clean["distance"] = clampf(float(args.get("distance", GMTuning.number("agents.follow_distance") if kind == "follow" else GMTuning.number("agents.flee_distance"))), span.x, span.y)
        "patrol":
            var points: Array = []
            for p in (args.get("points", []) if args.get("points", []) is Array else []):
                if p is Array and p.size() == 2:
                    points.append([float(p[0]), float(p[1])])
            if points.is_empty() or points.size() > GMTuning.integer("agents.patrol_max_points"):
                return {"ok": false, "detail": "patrol needs 1 to %d points [x, y]" % GMTuning.integer("agents.patrol_max_points")}
            clean["points"] = points
            clean["loop"] = bool(args.get("loop", true))
        "guard_area", "wander":
            clean["x"] = float(args.get("x", here.x))
            clean["y"] = float(args.get("y", here.y))
            var room := GMTuning.pair("agents.routine_radius")
            clean["radius"] = clampf(float(args.get("radius", GMTuning.number("agents.guard_radius") if kind == "guard_area" else GMTuning.number("agents.wander_radius"))), room.x, room.y)
    _routines[entity_id] = {"kind": kind, "args": clean, "index": 0, "waiting_until": 0, "counter": 0, "next_msec": 0}
    _update_ai(entity_id)
    return {"ok": true, "detail": "now %s" % kind.replace("_", " ")}

func _end_routine(entity_id: String, ok: bool, detail: String) -> void:
    _routines.erase(entity_id)
    if _moves.has(entity_id) and _moves[entity_id].source == "routine":
        _moves.erase(entity_id)
    _update_ai(entity_id)
    observe(entity_id, "agent_result." + ("applied" if ok else "failed"), {"action": "routine", "detail": detail})

func _routine_step(entity_id: String, now: int) -> void:
    var r: Dictionary = _routines[entity_id]
    var node := _find(entity_id) as Node2D
    if node == null:
        _routines.erase(entity_id)
        return
    if now < int(r.next_msec):
        return
    r.next_msec = now + int(repath_interval_sec * 1000.0)
    var moving := _moves.has(entity_id)
    var here := node.global_position
    var a: Dictionary = r.args
    match str(r.kind):
        "follow":
            var leader := _find(str(a.target)) as Node2D
            if leader == null:
                _end_routine(entity_id, false, "lost %s" % str(a.target))
                return
            var gap := here.distance_to(leader.global_position)
            if gap > float(a.distance) + GMTuning.number("agents.follow_slack"):
                var spot := leader.global_position + (here - leader.global_position).normalized() * float(a.distance)
                if not moving or (_moves[entity_id].target as Vector2).distance_to(spot) > GMTuning.number("agents.retarget_distance"):
                    _goto(entity_id, node, pathfinder.nearest_walkable(spot, get_tree()), "routine")
            elif moving:
                _moves.erase(entity_id)
        "patrol":
            if not moving and now >= int(r.waiting_until):
                var p: Array = a.points[int(r.index) % (a.points as Array).size()]
                if not _goto(entity_id, node, Vector2(p[0], p[1]), "routine").ok:
                    r.index = int(r.index) + 1
        "guard_area":
            var center := Vector2(a.x, a.y)
            if not moving and here.distance_to(center) > float(a.radius):
                _goto(entity_id, node, pathfinder.nearest_walkable(center, get_tree()), "routine")
        "wander":
            if not moving and now >= int(r.waiting_until):
                var rng := RandomNumberGenerator.new()
                rng.seed = hash(entity_id) + int(r.counter)
                r.counter = int(r.counter) + 1
                var spot := Vector2(a.x, a.y) + Vector2.from_angle(rng.randf() * TAU) * rng.randf_range(GMTuning.number("agents.wander_near"), 1.0) * float(a.radius)
                _goto(entity_id, node, pathfinder.nearest_walkable(spot, get_tree()), "routine")
        "flee":
            var threat := _find(str(a.from)) as Node2D
            if threat == null:
                _end_routine(entity_id, true, "the threat is gone")
                return
            var away := here - threat.global_position
            if away.length() < float(a.distance) and not moving:
                var spot := threat.global_position + (away.normalized() if away.length() > 0.1 else Vector2.RIGHT) * float(a.distance) * GMTuning.number("agents.flee_overshoot")
                spot = spot.clamp(pathfinder.bounds.position, pathfinder.bounds.end)
                _goto(entity_id, node, pathfinder.nearest_walkable(spot, get_tree()), "routine")

func _routine_arrived(entity_id: String, done: bool) -> void:
    if not _routines.has(entity_id):
        return
    var r: Dictionary = _routines[entity_id]
    var now := Time.get_ticks_msec()
    match str(r.kind):
        "patrol":
            r.index = int(r.index) + 1
            r.waiting_until = now + int(GMTuning.number("agents.patrol_pause") * 1000.0)
            if int(r.index) >= (r.args.points as Array).size() and not bool(r.args.loop):
                _end_routine(entity_id, true, "patrol complete")
        "wander":
            var spread := maxi(1, int(GMTuning.number("agents.wander_pause_spread") * 1000.0))
            r.waiting_until = now + int(GMTuning.number("agents.wander_pause") * 1000.0) + (int(r.counter) * int(GMTuning.number("agents.wander_pause_step") * 1000.0)) % spread

# ------------------------------------------------------------------------ macros

## Load a macro definition (content/macros/<id>.json). Returns {} when it is missing or malformed.
func load_macro(macro_id: String) -> Dictionary:
    if macro_id.is_empty() or macro_id.contains("/") or macro_id.contains(".."):
        return {}
    var parser := JSON.new()
    if parser.parse(FileAccess.get_file_as_string(macro_root.path_join(macro_id + ".json"))) != OK or not (parser.data is Dictionary):
        return {}
    var data: Dictionary = parser.data
    if not (data.get("steps") is Array) or (data.steps as Array).is_empty() or (data.steps as Array).size() > GMTuning.integer("agents.max_macro_steps"):
        return {}
    return data

## Replace "$name" with parameter values: whole strings keep the value's type; text gets it spliced in.
func _resolve(value: Variant, params: Dictionary) -> Variant:
    if value is String:
        var text: String = value
        if text.begins_with("$") and params.has(text.substr(1)):
            return params[text.substr(1)]
        for key in params:
            text = text.replace("$" + str(key), str(params[key]))
        return text
    if value is Array:
        return (value as Array).map(func(v: Variant) -> Variant: return _resolve(v, params))
    if value is Dictionary:
        var out := {}
        for key in value:
            out[key] = _resolve(value[key], params)
        return out
    return value

## The cycle that macro_id would enter through nested run_macro steps, as "a > b > a", or "" when there is none.
## A macro may loop ("loop": true); it may not run itself, directly or through other macros.
func macro_cycle(macro_id: String) -> String:
    return _cycle_from(macro_id, [], {})

func _cycle_from(macro_id: String, path: Array, done: Dictionary) -> String:
    if path.has(macro_id):
        return " > ".join(PackedStringArray(path.slice(path.find(macro_id)) + [macro_id]))
    if done.has(macro_id):
        return ""
    for step in load_macro(macro_id).get("steps", []):
        if step is Dictionary and str(step.get("do", "")) == "run_macro" and step.get("args") is Dictionary:
            var found := _cycle_from(str(step.args.get("macro_id", "")), path + [macro_id], done)
            if not found.is_empty():
                return found
    done[macro_id] = true
    return ""

## One running macro: resolved steps plus position. Nested macros link to the frame that started them through "parent".
func _macro_frame(entity_id: String, macro_id: String, params: Dictionary, start_index: int, origin: Vector2) -> Dictionary:
    var def := load_macro(macro_id)
    if def.is_empty():
        return {"error": "unknown or malformed macro: %s" % macro_id}
    var values := {"self": entity_id, "origin_x": origin.x, "origin_y": origin.y}
    var spec: Dictionary = def.get("params", {}) if def.get("params", {}) is Dictionary else {}
    for name in spec:
        var p: Dictionary = spec[name] if spec[name] is Dictionary else {}
        if params.has(name):
            values[name] = params[name]
        elif p.has("default"):
            values[name] = _resolve(p.default, values)
        else:
            return {"error": "%s needs parameter %s" % [macro_id, name]}
    var steps: Array = []
    for step in def.steps:
        if not (step is Dictionary) or not (step.get("do") is String):
            return {"error": "%s has a malformed step" % macro_id}
        steps.append(_resolve(step, values))
    return {"id": macro_id, "steps": steps, "index": clampi(start_index, 0, steps.size() - 1), "loop": bool(def.get("loop", false)),
        "params": params.duplicate(true), "origin": origin, "active": false, "started_msec": 0, "runs": 0, "parent": null}

## Frames from the macro the agent started down to the one running now.
func _macro_chain(entity_id: String) -> Array:
    var chain: Array = []
    var frame: Variant = _macros.get(entity_id)
    while frame != null:
        chain.push_front(frame)
        frame = frame.parent
    return chain

func _macro_ids(entity_id: String) -> String:
    return " > ".join(PackedStringArray(_macro_chain(entity_id).map(func(f: Dictionary) -> String: return str(f.id))))

## Make `frame` the running one again, ending the nested macros below it and anything they left moving.
func _unwind(entity_id: String, frame: Dictionary) -> void:
    _macros[entity_id] = frame
    _routines.erase(entity_id)
    if _moves.has(entity_id) and _moves[entity_id].source in ["routine", "macro"]:
        _moves.erase(entity_id)
    if _steer.has(entity_id) and _steer[entity_id].source == "macro":
        _steer.erase(entity_id)

## Start a macro on an agent-driven NPC. It replaces any routine or running macro. Returns {ok, detail}.
func run_macro(entity_id: String, macro_id: String, params: Dictionary = {}, start_index := 0, origin: Variant = null) -> Dictionary:
    var node := _find(entity_id) as Node2D
    if node == null:
        return {"ok": false, "detail": "the entity is not in the world"}
    var cycle := macro_cycle(macro_id)
    if not cycle.is_empty():
        return {"ok": false, "detail": "circular macros: %s" % cycle}
    var frame := _macro_frame(entity_id, macro_id, params, start_index, origin if origin is Vector2 else node.global_position)
    if frame.has("error"):
        return {"ok": false, "detail": str(frame.error)}
    _routines.erase(entity_id)
    if _moves.has(entity_id) and _moves[entity_id].source in ["routine", "macro"]:
        _moves.erase(entity_id)
    _macros[entity_id] = frame
    _update_ai(entity_id)
    return {"ok": true, "detail": "running %s (%d steps%s)" % [macro_id, (frame.steps as Array).size(), ", looping" if bool(frame.loop) else ""]}

func _macro_tick(entity_id: String, now: int) -> void:
    var m: Dictionary = _macros[entity_id]
    var node := _find(entity_id)
    if node == null:
        _macros.erase(entity_id)
        return
    # A run_macro step may bound its nested macro with for_seconds or timeout.
    var parent: Variant = m.parent
    while parent != null:
        var pstep: Dictionary = parent.steps[int(parent.index)]
        var held := (now - int(parent.started_msec)) / 1000.0
        if pstep.has("for_seconds") and held >= float(pstep.for_seconds):
            _unwind(entity_id, parent)
            _macro_step_done(entity_id, true, "held")
            return
        if pstep.has("timeout") and held >= float(pstep.timeout):
            _unwind(entity_id, parent)
            _macro_step_done(entity_id, false, "step %d timed out" % (int(parent.index) + 1))
            return
        parent = parent.parent
    var step: Dictionary = m.steps[int(m.index)]
    if bool(m.active):
        var elapsed := (now - int(m.started_msec)) / 1000.0
        if str(step.do) == "wait" and elapsed >= float(step.get("args", {}).get("seconds", 1.0)):
            _macro_step_done(entity_id, true, "waited")
        elif str(step.do) == "routine" and step.has("for_seconds") and elapsed >= float(step.for_seconds):
            _macro_step_done(entity_id, true, "held")
        elif elapsed >= float(step.get("timeout", GMTuning.number("agents.macro_step_timeout"))):
            _macro_step_done(entity_id, false, "step %d timed out" % (int(m.index) + 1))
        return
    m.active = true
    m.started_msec = now
    var args: Dictionary = step.get("args", {}) if step.get("args", {}) is Dictionary else {}
    match str(step.do):
        "wait":
            return
        "routine":
            var result := set_routine(entity_id, args)
            if not result.ok:
                _macro_step_done(entity_id, false, result.detail)
            elif not step.has("for_seconds") and not step.has("until_event"):
                _macro_step_done(entity_id, true, result.detail)  # keep the routine and move on
        "run_macro":
            var chain := _macro_chain(entity_id)
            var child_id := str(args.get("macro_id", ""))
            if chain.size() >= max_macro_depth:
                _macro_step_done(entity_id, false, "macros nest deeper than %d" % max_macro_depth)
            elif chain.any(func(f: Dictionary) -> bool: return str(f.id) == child_id):
                _macro_step_done(entity_id, false, "circular macros: %s > %s" % [_macro_ids(entity_id), child_id])
            else:
                var child := _macro_frame(entity_id, child_id, args.get("params", {}) if args.get("params", {}) is Dictionary else {}, 0, (node as Node2D).global_position)
                if child.has("error"):
                    _macro_step_done(entity_id, false, "step %d (run_macro): %s" % [int(m.index) + 1, str(child.error)])
                else:
                    child.parent = m
                    _macros[entity_id] = child
        "stop":
            _macro_step_done(entity_id, false, "stop is not allowed inside a macro")
        _:
            var result := _execute(node, entity_id, str(step.do), args, "macro")
            if not result.ok:
                _macro_step_done(entity_id, false, "step %d (%s): %s" % [int(m.index) + 1, str(step.do), str(result.detail)])
            elif not (_moves.has(entity_id) and _moves[entity_id].source == "macro") and not (_steer.has(entity_id) and _steer[entity_id].source == "macro"):
                _macro_step_done(entity_id, true, str(result.detail))

func _macro_step_done(entity_id: String, ok: bool, detail: String) -> void:
    if not _macros.has(entity_id):
        return
    var m: Dictionary = _macros[entity_id]
    var step: Dictionary = m.steps[int(m.index)]
    m.active = false
    if str(step.do) == "routine" and (step.has("for_seconds") or step.has("until_event")):
        _routines.erase(entity_id)
        if _moves.has(entity_id) and _moves[entity_id].source == "routine":
            _moves.erase(entity_id)
    if not ok:
        var ids := _macro_ids(entity_id)
        _macros.erase(entity_id)
        _update_ai(entity_id)
        observe(entity_id, "agent_result.failed", {"action": "run_macro", "detail": "%s: %s" % [ids, detail]})
        return
    m.index = int(m.index) + 1
    if int(m.index) >= (m.steps as Array).size():
        if bool(m.loop):
            m.index = 0
            m.runs = int(m.runs) + 1
            return
        if m.parent != null:  # a nested macro finished: its run_macro step is done
            _macros[entity_id] = m.parent
            _macro_step_done(entity_id, true, "%s finished" % m.id)
            return
        _macros.erase(entity_id)
        _update_ai(entity_id)
        observe(entity_id, "agent_result.applied", {"action": "run_macro", "detail": "%s finished" % m.id})

func _finish_move(entity_id: String, job: Dictionary, done: bool, detail: String) -> void:
    _moves.erase(entity_id)
    _update_ai(entity_id)
    match str(job.source):
        "agent":
            observe(entity_id, "agent_result." + ("applied" if done else "failed"), {"action": "move", "detail": detail})
        "gm":
            if _gm.has(entity_id) and not (_gm[entity_id].queue as Array).is_empty():
                _log(entity_id, (_gm[entity_id].queue as Array).pop_front(), {"ok": done, "detail": detail})
                _advance(entity_id)
        "routine":
            _routine_arrived(entity_id, done)
        "macro":
            _macro_step_done(entity_id, done, detail)

func _execute(node: Node, entity_id: String, action: String, args: Dictionary, source: String) -> Dictionary:
    if _executors.has(action) and (_executors[action] as Callable).is_valid():
        var out: Variant = (_executors[action] as Callable).call(node, args.duplicate(true))
        return out if out is Dictionary and (out as Dictionary).has("ok") else {"ok": false, "detail": "executor returned no result"}
    match action:
        "speak":
            var text := " ".join(str(args.get("text", "")).split("\n", false)).strip_edges().left(GMTuning.integer("agents.max_say"))
            var expression := {"text": text, "vocalize": str(args.get("vocalize", "none")), "emote": str(args.get("emote", "none")),
                "voice": args.get("voice", {}) if args.get("voice", {}) is Dictionary else {}}
            if text.is_empty() and expression.vocalize == "none" and expression.emote == "none":
                return {"ok": false, "detail": "nothing to express"}
            expression["audio"] = _play_voice(node, str(args.get("audio", "")), expression.voice)
            npc_said.emit(entity_id, text, expression)
            GMEvents.publish(&"npc.said", {"entity_id": entity_id, "text": text, "vocalize": expression.vocalize, "emote": expression.emote})
            return {"ok": true, "detail": "expressed it"}
        "wait":
            return {"ok": true, "detail": "waited"}
        "move", "navigate_to":
            var target: Variant = _target_of(args)
            if target == null:
                return {"ok": false, "detail": "move needs x and y, or toward an existing entity"}
            if args.has("toward") and node is Node2D:
                var gap: Vector2 = (node as Node2D).global_position - (target as Vector2)
                var short := clampf(float(args.get("stop_distance", GMTuning.number("agents.stop_distance"))), 0.0, GMTuning.number("agents.stop_distance_max"))
                if gap.length() > short:
                    target = pathfinder.nearest_walkable((target as Vector2) + gap.normalized() * short, get_tree())
            return _goto(entity_id, node, target, source, bool(args.get("direct", false)))
        "steer":
            if _component(node, "movement") == null or not (node is Node2D):
                return {"ok": false, "detail": "this entity cannot move"}
            var dir := Vector2(clampf(float(args.get("dx", 0.0)), -1.0, 1.0), clampf(float(args.get("dy", 0.0)), -1.0, 1.0))
            if dir.length() < 0.01:
                return {"ok": false, "detail": "steer needs dx or dy"}
            var seconds := clampf(float(args.get("seconds", 0.5)), 0.1, 2.0)
            _steer[entity_id] = {"dir": dir, "until_msec": Time.get_ticks_msec() + int(seconds * 1000.0), "source": source}
            _update_ai(entity_id)
            return {"ok": true, "detail": "steering for %ss" % _num(seconds)}
        "stop":
            _steer.erase(entity_id)
            _moves.erase(entity_id)
            if source != "gm" and source != "macro":
                _routines.erase(entity_id)
                _macros.erase(entity_id)
            _update_ai(entity_id)
            return {"ok": true, "detail": "stopped"}
        "routine":
            if source == "gm":
                return {"ok": false, "detail": "routines are for agents; queue moves instead"}
            return set_routine(entity_id, args)
        "run_macro":
            if source != "agent":
                return {"ok": false, "detail": "macros are started by agents"}
            return run_macro(entity_id, str(args.get("macro_id", "")), args.get("params", {}) if args.get("params", {}) is Dictionary else {})
        "attack":
            var combat := _component(node, "combat")
            var victim := _find(str(args.get("target", "")))
            if combat == null:
                return {"ok": false, "detail": "this entity cannot fight"}
            if victim == null:
                return {"ok": false, "detail": "no such target: %s" % str(args.get("target", ""))}
            if combat.attack(victim):
                return {"ok": true, "detail": "struck %s" % str(args.target)}
            return {"ok": false, "detail": "out of range, cooling down, or not hostile"}
        "observe":
            return {"ok": true, "detail": _describe_surroundings(node)}
        "schedule":
            # follow: hand the NPC back to its suggested routine. excuse: why it cannot attend a mandatory event.
            var schedules := get_node_or_null("/root/GMSchedules")
            if schedules == null:
                return {"ok": false, "detail": "this game has no schedules"}
            match str(args.get("op", "")):
                "follow":
                    _steer.erase(entity_id)
                    _moves.erase(entity_id)
                    _routines.erase(entity_id)
                    _macros.erase(entity_id)
                    _update_ai(entity_id)
                    var plan: Dictionary = schedules.describe(entity_id).get("now", {})
                    return {"ok": true, "detail": "back to the routine: %s at %s" % [plan.get("doing", "?"), plan.get("at", "?")]}
                "excuse":
                    return schedules.excuse(entity_id, str(args.get("reason", "")))
            return {"ok": false, "detail": "schedule op must be follow or excuse"}
        "advance":
            # Spend points or experience: raise one attribute or skill by one, within the system's rules.
            var sheet := _component(node, "sheet")
            if sheet == null:
                return {"ok": false, "detail": "this character has no sheet"}
            return sheet.raise_rating(str(args.get("kind", "")), str(args.get("id", "")), "gm" if source == "gm" else "agent")
        "equip":
            var inv := _component(node, "inventory")
            return inv.equip(str(args.get("item", ""))) if inv != null else {"ok": false, "detail": "this character carries nothing"}
        "unequip":
            var inv := _component(node, "inventory")
            return inv.unequip(str(args.get("slot", ""))) if inv != null else {"ok": false, "detail": "this character carries nothing"}
        "identify":
            return GMItemDatabase.identify(node, str(args.get("item", "")))
        "repair":
            return GMItemDatabase.repair(node, str(args.get("item", "")))
        "use_item":
            return GMItemDatabase.use(node, str(args.get("item", "")), str(args.get("target", "")))
        "cast":
            # {spell, target} or {spell, x, y} (docs/MAGIC.md)
            var aim := {}
            var target := _find(str(args.get("target", ""))) if not str(args.get("target", "")).is_empty() else null
            if target != null:
                aim["target"] = target
            elif args.has("x") and args.has("y"):
                aim["point"] = Vector2(float(args.x), float(args.y))
            return GMMagic.cast(node, str(args.get("spell", "")), aim)
        "make_spell":
            # {name, effects, delivery, shape?, school?} at a spellmaker within reach
            return GMMagic.make_spell(node, args)
        "rest":
            # {hours} (docs/PROGRESSION.md): the game clock advances while the character rests
            return GMRest.rest(node, int(args.get("hours", GMRest.hours_to_recover(node)))) if node is Node2D else {"ok": false, "detail": "cannot rest"}
        "brew":
            # {ingredients: [base ids]} (docs/CRAFTING.md)
            return GMCrafting.brew(node, args.get("ingredients", []) if args.get("ingredients") is Array else [])
        "coat":
            # {item: a poison's uid}: coat the main-hand weapon
            return GMCrafting.coat(node, str(args.get("item", "")))
        "enchant":
            # {item, effect} at an enchanter
            return GMCrafting.enchant(node, str(args.get("item", "")), str(args.get("effect", "")))
        "infuse":
            # {item, potion}
            return GMCrafting.infuse(node, str(args.get("item", "")), str(args.get("potion", "")))
        "disenchant":
            # {item} at an enchanter
            return GMCrafting.disenchant(node, str(args.get("item", "")))
        "fuse":
            # {item, from}: from's crafted effects move onto item, at an enchanter
            return GMCrafting.fuse(node, str(args.get("item", "")), str(args.get("from", "")))
        "build":
            # {piece, x, y, facing?} (docs/BUILDING.md): a timed build at that spot (it snaps to the grid)
            return GMBuild.start_build(node, str(args.get("piece", "")), Vector2(float(args.get("x", 0)), float(args.get("y", 0))), str(args.get("facing", "n")))
        "work":
            # {action, target} (docs/TOOLS.md): a timed action on a world object, door, corpse, the ground, or "" (a recipe)
            return GMWork.start(node, str(args.get("action", "")), str(args.get("target", "")))
        "move_item":
            # Rearrange the pack: {item, in?, x, y, angle?}
            var inv := _component(node, "inventory")
            if inv == null:
                return {"ok": false, "detail": "this character carries nothing"}
            return inv.place(str(args.get("item", "")), str(args.get("in", "pack")), int(args.get("x", 0)), int(args.get("y", 0)), float(args.get("angle", 0)))
        "take", "put":
            # take: {from (a container's id), item | "all"}; put: {into (a container's id), item}. Within reach (64 px).
            var other := _find(str(args.get("from" if action == "take" else "into", "")))
            if other == null or not (node is Node2D) or not GMItemDatabase.containers_near(node as Node2D).has(other):
                return {"ok": false, "detail": "no such container within reach"}
            var container_inv := _component(other, "inventory")
            if action == "put":
                return GMItemDatabase.transfer(node, other, str(args.get("item", "")))
            GMItemDatabase.fill_container(other, _item_level_at(other))
            var wanted := str(args.get("item", "all"))
            var moved: Array = []
            for it in container_inv.items.duplicate():
                var uid := str(it.get("uid", it.get("id", "")))
                if wanted == "all" or uid == wanted:
                    if GMItemDatabase.transfer(other, node, uid).ok:
                        moved.append(GMItemDatabase.title_of(it))
            return {"ok": not moved.is_empty(), "detail": "took %s" % ", ".join(moved) if not moved.is_empty() else "took nothing (empty, or no room)"}
        "offer_quest":
            var quests := get_node_or_null("/root/GMQuests")
            if quests == null:
                return {"ok": false, "detail": "this game has no quests"}
            return quests.prepare_offer(entity_id, str(args.get("kind", "")), "agent")
        "interact":
            return _interact(node, str(args.get("target", "")), str(args.get("verb", "toggle")))
        "attempt":
            # The character tries something uncertain; its sheet rolls. The agent never sets the bonus.
            var sheet := _component(node, "sheet")
            if sheet == null:
                return {"ok": false, "detail": "this character has no sheet to roll against"}
            var spec := {"attribute": str(args.get("attribute", "")), "skill": str(args.get("skill", ""))}
            if args.has("dc"):
                spec["dc"] = clampf(float(args.dc), 0.0, GMTuning.number("agents.check_dc_max"))
            if args.has("difficulty"):
                spec["difficulty"] = clampi(int(args.difficulty), 0, GMTuning.integer("agents.check_difficulty_max"))
            var result: Dictionary = sheet.check(spec)
            if result.has("error"):
                return {"ok": false, "detail": str(result.error)}
            return {"ok": true, "detail": "%s (%s)" % [result.text, str(args.get("what", "attempt")).left(60)]}
    return {"ok": false, "detail": "no executor for %s in this game" % action}

## Use something in reach: a door (open, close, toggle, lock, unlock) or an entity with an interaction component.
## A container's item level, for loot made when it is first opened: its region's level in a streamed world.
func _item_level_at(node: Node) -> int:
    var regions := get_node_or_null("/root/GMRegions")
    if regions == null or str(regions.get("world_id")).is_empty() or not (node is Node2D):
        return 1
    var module := GMRules.for_system(str(GMSheetComponent.player_values().get("system_id", "")), "items")
    return GMItemDatabase.level_for_key(module, regions.key_at((node as Node2D).global_position))

func _interact(node: Node, target: String, verb: String) -> Dictionary:
    var regions := get_node_or_null("/root/GMRegions")
    if target.begins_with("door_"):
        if regions == null or not (node is Node2D):
            return {"ok": false, "detail": "there are no doors here"}
        return regions.use_door(target, verb, node)
    var other := _find(target)
    if other == null:
        return {"ok": false, "detail": "nothing called %s is here" % target}
    var interaction := _component(other, "interaction")
    if interaction == null:
        return {"ok": false, "detail": "%s cannot be used" % target}
    if node is Node2D and other is Node2D and (node as Node2D).global_position.distance_to((other as Node2D).global_position) > interact_reach:
        return {"ok": false, "detail": "too far from %s; move closer first" % target}
    interaction.interaction_requested.emit(node, str(interaction.interaction_id))
    GMEvents.publish(&"interacted", {"actor": str(node.get_meta("gm_save_id", node.name)), "target": target, "verb": verb,
        "interaction_id": str(interaction.interaction_id)})
    return {"ok": true, "detail": "used %s" % target}

## What an NPC can see around it: its region, doors, and other entities, nearest first.
func nearby(node: Node) -> Dictionary:
    var out := {"doors": [], "entities": []}
    if not (node is Node2D):
        return out
    var here := (node as Node2D).global_position
    var regions := get_node_or_null("/root/GMRegions")
    if regions != null and regions.active:
        var key: String = regions.key_at(here)
        var m: Dictionary = regions.manifest_of(key)
        out["region"] = {"key": key, "biome": str(m.get("biome", "")), "kind": str(m.get("kind", "")), "place": str(m.get("place_name", ""))}
        var building: Dictionary = regions.building_at(here)
        if not building.is_empty():
            out.region["building"] = {"id": str(building.id), "kind": str(building.kind), "name": str(building.name)}
        for d in regions.doors_near(here, sight_range * GMTuning.number("agents.near_fraction")):
            out.doors.append({"id": d.id, "open": d.open, "locked": d.locked, "key": d.key, "distance": d.distance})
        if not (m.get("landmark", {}) as Dictionary).is_empty():
            out.region["landmark"] = {"kind": str(m.landmark.kind), "name": str(m.landmark.name)}
        if int(m.get("depth", 0)) > 0:
            out.region["depth"] = int(m.depth)
        var stairs: Array = regions.stairs_near(here, sight_range * GMTuning.number("agents.near_fraction"))
        if not stairs.is_empty():
            out["stairs"] = stairs
    var seen: Array = []
    for other in get_tree().get_nodes_in_group("gm_persistent") + ([player] if is_instance_valid(player) else []):
        if other == node or not (other is Node2D) or seen.has(other):
            continue
        seen.append(other)
        var dist := here.distance_to((other as Node2D).global_position)
        if dist > sight_range:
            continue
        var context: Dictionary = other.get_meta("gm_blueprint_context", {}) if other.get_meta("gm_blueprint_context", {}) is Dictionary else {}
        var entry := {"id": str(other.get_meta("gm_save_id", other.name)), "distance": snappedf(dist, 0.1),
            "kind": "player" if other == player else str(context.get("blueprint_id", "thing"))}
        if context.has("name"):
            entry["name"] = str(context.name)
        if context.has("role"):
            entry["role"] = str(context.role)
        var faction := _component(other, "faction")
        if faction != null:
            entry["faction"] = str(faction.faction_id)
        var health := _component(other, "health")
        if health != null:
            entry["health"] = "%d%%" % int(100.0 * health.current_health / maxf(1.0, health.max_health))
        out.entities.append(entry)
    out.entities.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return a.distance < b.distance)
    out.entities = (out.entities as Array).slice(0, GMTuning.integer("agents.nearby_shown"))
    return out

func _describe_surroundings(node: Node) -> String:
    var seen := nearby(node)
    var parts: Array = []
    if seen.has("region"):
        parts.append("in %s (%s %s)" % [seen.region.place if not str(seen.region.place).is_empty() else seen.region.key, seen.region.biome, seen.region.kind])
    for d in seen.doors:
        parts.append("%s %s at %dpx" % [d.id, "locked" if d.locked else ("open" if d.open else "closed"), int(d.distance)])
    for e in seen.entities:
        parts.append("%s (%s%s) at %dpx" % [e.id, e.get("name", e.kind), ", " + str(e.faction) if e.has("faction") else "", int(e.distance)])
    return "; ".join(parts) if not parts.is_empty() else "nothing nearby"

## Open unlocked doors in the next stretch of the way. Used by every move and by component AI.
func _open_doors_ahead(node: Node2D, next_point: Vector2) -> void:
    var regions := get_node_or_null("/root/GMRegions")
    if regions == null or regions._doors.is_empty():
        return
    var ahead := node.global_position + (next_point - node.global_position).limit_length(door_lookahead)
    for id in regions.closed_doors_between(node.global_position, ahead):
        regions.use_door(id, "open", node)

## Direction for component AI walking toward `target`: along a cached path, opening doors on the way.
## A target inside a wall gets the nearest reachable point; with no path at all it returns Vector2.ZERO,
## so AI never walks through walls.
func ai_direction(entity: Node2D, target: Vector2) -> Vector2:
    var id := entity.get_instance_id()
    var now := Time.get_ticks_msec()
    var cache: Dictionary = _ai_paths.get(id, {})
    if cache.is_empty() or (cache.target as Vector2).distance_to(target) > GMTuning.number("agents.path_cache_distance") or now - int(cache.at) > int(GMTuning.number("agents.path_cache_seconds") * 1000.0) or (cache.path as Array).is_empty():
        cache = {"target": target, "path": Array(find_path(entity.global_position, target)), "at": now}
        _ai_paths[id] = cache
    var path: Array = cache.path
    while path.size() > 1 and entity.global_position.distance_to(path[0]) <= arrive_distance:
        path.pop_front()
    if path.is_empty():
        return Vector2.ZERO
    _open_doors_ahead(entity, path[0])
    return (path[0] as Vector2) - entity.global_position

# ----------------------------------------------------------------------- the loop

func _physics_process(delta: float) -> void:
    var now := Time.get_ticks_msec()
    if Engine.get_physics_frames() % maxi(1, GMTuning.integer("agents.path_cleanup_frames")) == 0:
        for id in _ai_paths.keys():
            if now - int(_ai_paths[id].at) > int(GMTuning.number("agents.path_stale_seconds") * 1000.0):
                _ai_paths.erase(id)
    # 1. Steering: direct control for a moment, then hand back.
    for entity_id in _steer.keys():
        var st: Dictionary = _steer[entity_id]
        var node := _find(entity_id)
        if node == null:
            _steer.erase(entity_id)
            continue
        if now >= int(st.until_msec):
            _steer.erase(entity_id)
            _update_ai(entity_id)
            if st.source == "agent":
                observe(entity_id, "agent_result.applied", {"action": "steer", "detail": "done"})
            elif st.source == "macro":
                _macro_step_done(entity_id, true, "done")
            elif _gm.has(entity_id) and not (_gm[entity_id].queue as Array).is_empty() and str(_gm[entity_id].queue[0].action) == "steer":
                _log(entity_id, (_gm[entity_id].queue as Array).pop_front(), {"ok": true, "detail": "done"})
                _advance(entity_id)
            continue
        var steer_move := _component(node, "movement")
        if steer_move != null:
            steer_move.move_direction(Vector3(st.dir.x, st.dir.y, 0.0), delta)
    # 2. Moves: follow waypoints, re-path when stuck, give up after the deadline.
    for entity_id in _moves.keys():
        if _steer.has(entity_id) or not _moves.has(entity_id):
            continue
        var job: Dictionary = _moves[entity_id]
        var node := _find(entity_id) as Node2D
        if node == null:
            _moves.erase(entity_id)
            continue
        var path: Array = job.path
        while not path.is_empty() and node.global_position.distance_to(path[0]) <= arrive_distance:
            path.pop_front()
        if path.is_empty():
            _finish_move(entity_id, job, true, "arrived")
            continue
        var remaining := node.global_position.distance_to(job.target)
        if remaining < float(job.best) - GMTuning.number("agents.progress_distance"):
            job.best = remaining
            job.progress_msec = now
        elif now - int(job.progress_msec) > int(GMTuning.number("agents.stuck_seconds") * 1000.0):
            if int(job.repaths) < 2 and not bool(job.direct):
                job.repaths = int(job.repaths) + 1
                job.progress_msec = now
                job.path = Array(find_path(node.global_position, job.target))
                if (job.path as Array).is_empty():
                    _finish_move(entity_id, job, false, "blocked")
                continue
            _finish_move(entity_id, job, false, "stuck")
            continue
        if now > int(job.deadline_msec):
            _finish_move(entity_id, job, false, "could not get there in time")
            continue
        _open_doors_ahead(node, path[0])
        var offset: Vector2 = (path[0] as Vector2) - node.global_position
        var movement := _component(node, "movement")
        if movement != null:
            movement.move_direction(Vector3(offset.x, offset.y, 0.0), delta)
    # 3. Macros: the autopilot. A direct agent move or steer pauses it.
    for entity_id in _macros.keys():
        if _gm.has(entity_id) or _steer.has(entity_id) or (_moves.has(entity_id) and _moves[entity_id].source == "agent"):
            continue
        _macro_tick(entity_id, now)
    # 4. Routines: standing behaviors that plan their own moves.
    for entity_id in _routines.keys():
        if _gm.has(entity_id) or _steer.has(entity_id) or (_moves.has(entity_id) and _moves[entity_id].source != "routine"):
            continue
        _routine_step(entity_id, now)
    # 5. GM queues: waits, and idle expiry.
    for entity_id in _gm.keys():
        var info: Dictionary = _gm[entity_id]
        var queue: Array = info.queue
        if not queue.is_empty() and str(queue[0].action) == "wait" and str(queue[0].status) == "in_progress":
            if now - int(queue[0].started_msec) >= int(float(queue[0].args.get("seconds", 1.0)) * 1000.0):
                _log(entity_id, queue.pop_front(), {"ok": true, "detail": "waited"})
                _advance(entity_id)
        if queue.is_empty() and now - int(info.idle_since_msec) > int(float(info.timeout_sec) * 1000.0):
            release(entity_id, "timed out")

func _process(delta: float) -> void:
    if not enabled or not auto_run:
        return
    _since_flush += delta
    _since_poll += delta
    if _since_flush >= flush_interval_sec:
        _since_flush = 0.0
        refresh_assignments()
        flush()
    if _since_poll >= poll_interval_sec:
        _since_poll = 0.0
        poll()
        _write_status()
