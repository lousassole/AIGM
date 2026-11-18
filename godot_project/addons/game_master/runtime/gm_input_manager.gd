extends Node
## Input layer. Steam Input is the primary backend; Godot's own Input is the fallback.
## content/input/actions.json defines every action once. The same file generates the Steam
## Input manifest (steam_input/game_actions_<appid>.vdf) and the InputMap fallback bindings.
##
## Steam state is injected into Godot as InputEventAction events, so existing code that calls
## Input.is_action_pressed / get_vector, and Control focus navigation, works unchanged.
##
## GodotSteam is a GDExtension that may be absent, so this script never names the `Steam`
## class. It reaches the singleton through Engine and calls methods by name, trying both
## camelCase and snake_case spellings because GodotSteam builds differ.
##
## Rebinding (docs/MENUS.md): the player's bindings override the file's per action and live with the active
## profile (user://profiles/<id>/input_bindings.json; user://input_bindings.json without one), as
## {action: {keys: [...], pad: [...]}} in the same specs as actions.json: key:<name> with optional modifiers
## (key:Ctrl+Shift+S), mouse:<n>, button:<n>, axis:<n>:<+-1>. A combination wins over the same key alone: Ctrl+S
## does not also move down. Under Steam Input, Steam owns controller bindings.

const ACTIONS_PATH := "res://content/input/actions.json"
const DIRECTIONS := ["left", "right", "up", "down"]
const BINDINGS_PATH := "user://input_bindings.json"
const PAD_NAMES := ["A", "B", "X", "Y", "Back", "Guide", "Start", "Left stick", "Right stick", "Left shoulder", "Right shoulder",
    "D-pad up", "D-pad down", "D-pad left", "D-pad right", "Misc", "Paddle 1", "Paddle 2", "Paddle 3", "Paddle 4", "Touchpad"]
const MODIFIERS := ["Ctrl", "Shift", "Alt", "Meta"]
const MODIFIER_KEYS := [KEY_CTRL, KEY_SHIFT, KEY_ALT, KEY_META]
const AXIS_NAMES := ["Left stick X", "Left stick Y", "Right stick X", "Right stick Y", "Left trigger", "Right trigger"]

signal backend_changed(backend: String)
signal device_changed(type_name: String)
signal action_set_changed(set_id: String)
signal bindings_changed

## Initialise Steam here at startup. Turn off if the game boots Steam itself, then call attach_steam().
var auto_init_steam := true
## Steam Input reports stick Y as positive-up. Flip if the probe scene shows otherwise.
var steam_y_up := true
var poll_controllers_sec := 0.0  # input.poll_controllers_seconds, set at start

var backend := "godot"
var _steam: Object = null
var _doc: Dictionary = {}
var _set_handles: Dictionary = {}       # set id -> handle
var _digital_handles: Dictionary = {}   # action -> handle
var _analog_handles: Dictionary = {}    # action -> handle
var _controllers: Array = []
var _active := 0                        # active controller handle, 0 when none
var _device_type := -1
var _set_id := ""
var _menu_depth := 0
var _held: Dictionary = {}              # godot action -> strength last sent
var _rumble_until_msec := 0
var _poll_accum := 0.0
var _missing: Dictionary = {}
var overrides: Dictionary = {}          # godot action -> {keys, pad}: the player's bindings
var bindings_path := ""                 # set to use a fixed file (tests); else the active profile's
var _combos: Dictionary = {}            # physical keycode -> [modifier masks] bound as combinations
var _project_events: Dictionary = {}    # actions the file leaves to Godot (ui_*) -> their project events

func _ready() -> void:
    poll_controllers_sec = GMTuning.number("input.poll_controllers_seconds")
    _doc = _read_json(ACTIONS_PATH)
    _set_id = str(_doc.get("default_set", ""))
    overrides = _read_json(current_bindings_path())
    var profiles := get_node_or_null("/root/GMProfiles")
    if profiles != null:
        profiles.profile_activated.connect(func(_id: String) -> void: reload_bindings())
    set_process(false)
    if auto_init_steam and Engine.has_singleton("Steam"):
        var singleton := Engine.get_singleton("Steam")
        for init_name in ["steamInitEx", "steamInit"]:
            if singleton.has_method(init_name):
                singleton.call(init_name)
                break
        use_steam(singleton)
    else:
        rebuild_input_map()

# ------------------------------------------------------------------- backends

func use_steam(steam: Object) -> bool:
    ## Switches to Steam Input. Returns false and stays on Godot input when Steam cannot start.
    if steam == null:
        return false
    _steam = steam
    if _call("inputInit") != true:
        _steam = null
        rebuild_input_map()
        return false
    _call("enableDeviceCallbacks")
    for sig in ["input_device_connected", "input_device_disconnected"]:
        if _steam.has_signal(sig):
            _steam.connect(sig, _on_device_event.unbind(1))
    _cache_handles()
    _set_backend("steam")
    _refresh_controllers()
    set_process(true)
    return true

func use_godot() -> void:
    _release_all()
    _steam = null
    _active = 0
    _controllers.clear()
    set_process(false)
    _set_backend("godot")

func attach_steam() -> bool:
    ## For games that initialise Steam themselves: call this after Steam is up.
    return Engine.has_singleton("Steam") and use_steam(Engine.get_singleton("Steam"))

func _set_backend(name: String) -> void:
    backend = name
    rebuild_input_map()
    backend_changed.emit(name)

# --------------------------------------------------------------- Godot InputMap

func rebuild_input_map() -> void:
    ## Registers every action. Joypad bindings are fallback-only: under Steam Input they would
    ## fight the injected events, so they are removed.
    _release_all()  # rebinding resets action state; held Steam actions are sent again on the next poll
    _combos.clear()
    for set_id in _doc.get("action_sets", {}):
        var aset: Dictionary = _doc.action_sets[set_id]
        for stick_name in aset.get("sticks", {}):
            var stick: Dictionary = aset.sticks[stick_name]
            for dir in DIRECTIONS:
                _register(str(stick.godot[dir]), (stick.get("keys", {}) as Dictionary).get(dir, []), (stick.get("pad", {}) as Dictionary).get(dir, []), GMTuning.number("input.stick_deadzone"))
        for section in ["triggers", "buttons"]:
            for name in aset.get(section, {}):
                var action: Dictionary = aset[section][name]
                _register(str(action.get("godot", name)), action.get("keys", []), action.get("pad", []), GMTuning.number("input.button_deadzone"))

## Where the bindings live: bindings_path when set, else the active profile's file, else the machine's.
func current_bindings_path() -> String:
    if not bindings_path.is_empty():
        return bindings_path
    var profiles := get_node_or_null("/root/GMProfiles")
    if profiles != null and not str(profiles.get_active_id()).is_empty():
        return profiles.profile_path(str(profiles.get_active_id()), "input_bindings.json")
    return BINDINGS_PATH

## Read the bindings again (the active profile changed).
func reload_bindings() -> void:
    overrides = _read_json(current_bindings_path())
    rebuild_input_map()
    bindings_changed.emit()

func _register(action: String, keys: Array, pad: Array, deadzone: float) -> void:
    if not InputMap.has_action(action):
        InputMap.add_action(action, deadzone)
    if keys.is_empty() and pad.is_empty() and not _project_events.has(action):
        _project_events[action] = InputMap.action_get_events(action).duplicate()
    InputMap.action_erase_events(action)
    var mine: Dictionary = overrides.get(action, {}) if overrides.get(action) is Dictionary else {}
    if not mine.is_empty():
        keys = mine.get("keys", [])
        pad = mine.get("pad", [])
    elif keys.is_empty() and pad.is_empty():
        for event in _project_events.get(action, []):
            if not (backend == "steam" and (event is InputEventJoypadButton or event is InputEventJoypadMotion)):
                InputMap.action_add_event(action, event)
        return
    for spec in keys:
        _add_event(action, str(spec))
    if backend == "steam":
        for event in InputMap.action_get_events(action):
            if event is InputEventJoypadButton or event is InputEventJoypadMotion:
                InputMap.action_erase_event(action, event)
    else:
        for spec in pad:
            _add_event(action, str(spec))

func _add_event(action: String, spec: String) -> void:
    var event := _event_from(spec)
    if event != null and not InputMap.action_has_event(action, event):
        InputMap.action_add_event(action, event)
    if event is InputEventKey and (event as InputEventKey).get_modifiers_mask() != 0:
        var code := (event as InputEventKey).physical_keycode
        if not _combos.has(code):
            _combos[code] = []
        (_combos[code] as Array).append((event as InputEventKey).get_modifiers_mask())

## A combination (Ctrl+S) releases the actions bound to the same key alone (S), so only the combination acts.
func _input(event: InputEvent) -> void:
    if not (event is InputEventKey) or not event.is_pressed() or event.is_echo():
        return
    var key := event as InputEventKey
    var mask := key.get_modifiers_mask()
    if mask == 0 or not _combos.has(key.physical_keycode) or not (_combos[key.physical_keycode] as Array).has(mask):
        return
    for action in InputMap.get_actions():
        for e in InputMap.action_get_events(action):
            if e is InputEventKey and (e as InputEventKey).physical_keycode == key.physical_keycode and (e as InputEventKey).get_modifiers_mask() == 0:
                Input.action_release(action)

# ------------------------------------------------------------------- rebinding

## Every action the player may rebind: [{action, title, set, keys, pad, default_keys, default_pad}].
func bindable() -> Array:
    var out: Array = []
    for set_id in _doc.get("action_sets", {}):
        var aset: Dictionary = _doc.action_sets[set_id]
        for stick_name in aset.get("sticks", {}):
            var stick: Dictionary = aset.sticks[stick_name]
            for dir in DIRECTIONS:
                out.append(_row(str(stick.godot[dir]), "%s %s" % [str(stick.get("title", stick_name)), dir], str(set_id),
                    (stick.get("keys", {}) as Dictionary).get(dir, []), (stick.get("pad", {}) as Dictionary).get(dir, [])))
        for section in ["triggers", "buttons"]:
            for name in aset.get(section, {}):
                var a: Dictionary = aset[section][name]
                out.append(_row(str(a.get("godot", name)), str(a.get("title", name)), str(set_id), a.get("keys", []), a.get("pad", [])))
    return out

func _row(action: String, title: String, set_id: String, keys: Array, pad: Array) -> Dictionary:
    var dk: Array = keys.duplicate()
    var dp: Array = pad.duplicate()
    if dk.is_empty() and dp.is_empty():
        for e in _project_events.get(action, InputMap.action_get_events(action) if InputMap.has_action(action) else []):
            var spec := spec_of(e)
            if spec.is_empty():
                continue
            if spec.begins_with("key:") or spec.begins_with("mouse:"):
                dk.append(spec)
            else:
                dp.append(spec)
    var mine: Dictionary = overrides.get(action, {}) if overrides.get(action) is Dictionary else {}
    return {"action": action, "title": title, "set": set_id, "keys": (mine.get("keys", dk) as Array).duplicate(), "pad": (mine.get("pad", dp) as Array).duplicate(),
        "default_keys": dk, "default_pad": dp, "changed": not mine.is_empty()}

func binding_of(action: String) -> Dictionary:
    for row in bindable():
        if str(row.action) == action:
            return row
    return {}

## The spec ("key:Space", "mouse:1", "button:0", "axis:1:-1") for an input event, or "".
func spec_of(event: InputEvent) -> String:
    if event is InputEventKey:
        var k := event as InputEventKey
        var code := k.physical_keycode
        if code == KEY_NONE:
            code = k.keycode
        if code == KEY_NONE:
            return ""
        var mods: Array = []
        if not MODIFIER_KEYS.has(code):
            for pair in [[k.ctrl_pressed, "Ctrl"], [k.shift_pressed, "Shift"], [k.alt_pressed, "Alt"], [k.meta_pressed, "Meta"]]:
                if bool(pair[0]):
                    mods.append(pair[1])
        mods.append(OS.get_keycode_string(code))
        return "key:%s" % "+".join(mods)
    if event is InputEventMouseButton:
        return "mouse:%d" % (event as InputEventMouseButton).button_index
    if event is InputEventJoypadButton:
        return "button:%d" % (event as InputEventJoypadButton).button_index
    if event is InputEventJoypadMotion and absf((event as InputEventJoypadMotion).axis_value) >= GMTuning.number("input.rebind_axis_threshold"):
        return "axis:%d:%d" % [(event as InputEventJoypadMotion).axis, 1 if (event as InputEventJoypadMotion).axis_value > 0.0 else -1]
    return ""

## People's words for a spec: "Space", "Mouse 1", "Pad A", "Left stick Y-".
static func spec_text(spec: String) -> String:
    var parts := spec.split(":")
    match parts[0]:
        "key":
            return parts[1] if parts.size() > 1 else spec
        "mouse":
            return "Mouse %s" % parts[1]
        "button":
            var i := int(parts[1])
            return "Pad %s" % (PAD_NAMES[i] if i >= 0 and i < PAD_NAMES.size() else parts[1])
        "axis":
            var a := int(parts[1])
            return "%s%s" % [AXIS_NAMES[a] if a >= 0 and a < AXIS_NAMES.size() else "Axis %d" % a, "+" if parts.size() > 2 and float(parts[2]) > 0.0 else "-"]
    return spec

## A line of hints for actions: "Move W/A/S/D   Attack Space / Mouse 1" ([[label, action...]]), unbound ones left out.
func hints(pairs: Array) -> String:
    var out: Array = []
    for pair in pairs:
        var keys: Array = []
        for action in (pair as Array).slice(1):
            var t := key_text(str(action)).get_slice(" / ", 0)
            if not t.is_empty():
                keys.append(t)
        if not keys.is_empty():
            out.append("%s %s" % ["/".join(keys), str(pair[0])])
    return "     ".join(out)

## What the player presses for an action now ("E", "Space / Mouse 1"); "" when unbound.
func key_text(action: String) -> String:
    var row := binding_of(action)
    var specs: Array = (row.get("keys", []) as Array) + ([] if backend == "steam" else row.get("pad", []))
    return " / ".join(specs.map(func(x: Variant) -> String: return spec_text(str(x))))

## Bind a spec to an action in a slot: kind "keys" (keyboard and mouse) or "pad", slot index (appends past the
## end). The same spec leaves any other action of the same action set. Returns {ok, detail, moved_from}.
func bind(action: String, kind: String, slot: int, spec: String) -> Dictionary:
    var row := binding_of(action)
    if row.is_empty() or not kind in ["keys", "pad"] or spec.is_empty() or _event_from(spec) == null:
        return {"ok": false, "detail": "That cannot be bound."}
    if (spec.begins_with("key:") or spec.begins_with("mouse:")) != (kind == "keys"):
        return {"ok": false, "detail": "Keyboard and mouse go in key slots; controller input in the pad slot."}
    var moved := ""
    for other in bindable():
        if str(other.action) != action and str(other.set) == str(row.set) and ((other[kind] as Array).has(spec)):
            var left: Array = (other[kind] as Array).filter(func(x: Variant) -> bool: return str(x) != spec)
            _store(str(other.action), kind, left, other)
            moved = str(other.title)
    var list: Array = (binding_of(action)[kind] as Array).filter(func(x: Variant) -> bool: return str(x) != spec)
    if slot < list.size():
        list.insert(slot, spec)
        if slot + 1 < list.size():
            list.remove_at(slot + 1)
    else:
        list.append(spec)
    _store(action, kind, list.slice(0, GMTuning.integer("input.max_bindings")), binding_of(action))
    _commit()
    return {"ok": true, "detail": "%s: %s%s" % [str(row.title), spec_text(spec), " (taken from %s)" % moved if not moved.is_empty() else ""], "moved_from": moved}

## Remove a binding slot, or every binding of a kind (slot -1).
func unbind(action: String, kind: String, slot := -1) -> void:
    var row := binding_of(action)
    if row.is_empty():
        return
    var list: Array = (row[kind] as Array).duplicate()
    if slot < 0:
        list.clear()
    elif slot < list.size():
        list.remove_at(slot)
    _store(action, kind, list, row)
    _commit()

## Back to the file's bindings: one action, or all ("").
func reset_bindings(action := "") -> void:
    if action.is_empty():
        overrides.clear()
    else:
        overrides.erase(action)
    _commit()

func _store(action: String, kind: String, list: Array, row: Dictionary) -> void:
    var mine: Dictionary = overrides.get(action, {"keys": (row.get("keys", []) as Array).duplicate(), "pad": (row.get("pad", []) as Array).duplicate()})
    mine[kind] = list
    if mine.get("keys", []) == row.get("default_keys", []) and mine.get("pad", []) == row.get("default_pad", []):
        overrides.erase(action)
    else:
        overrides[action] = mine

func _commit() -> void:
    var path := current_bindings_path()
    DirAccess.make_dir_recursive_absolute(path.get_base_dir())
    var f := FileAccess.open(path, FileAccess.WRITE)
    if f != null:
        f.store_string(JSON.stringify(overrides, "  "))
        f.close()
    rebuild_input_map()
    bindings_changed.emit()

func _event_from(spec: String) -> InputEvent:
    var parts := spec.split(":")
    match parts[0]:
        "key":
            var names := parts[1].split("+")
            var code := OS.find_keycode_from_string(names[-1])
            if code == KEY_NONE:
                push_warning("GMInput: unknown key '%s'" % parts[1])
                return null
            var key := InputEventKey.new()
            key.physical_keycode = code
            for m in names.slice(0, names.size() - 1):
                match str(m):
                    "Ctrl":
                        key.ctrl_pressed = true
                    "Shift":
                        key.shift_pressed = true
                    "Alt":
                        key.alt_pressed = true
                    "Meta":
                        key.meta_pressed = true
                    _:
                        push_warning("GMInput: unknown modifier '%s'" % m)
                        return null
            return key
        "mouse":
            var mouse := InputEventMouseButton.new()
            mouse.button_index = int(parts[1])
            return mouse
        "button":
            var button := InputEventJoypadButton.new()
            button.device = -1
            button.button_index = int(parts[1])
            return button
        "axis":
            var motion := InputEventJoypadMotion.new()
            motion.device = -1
            motion.axis = int(parts[1])
            motion.axis_value = float(parts[2])
            return motion
    return null

# ---------------------------------------------------------------- action sets

func set_action_set(set_id: String) -> bool:
    if not (_doc.get("action_sets", {}) as Dictionary).has(set_id):
        return false
    if set_id == _set_id:
        return true
    _release_all()
    _set_id = set_id
    action_set_changed.emit(set_id)
    return true

func current_action_set() -> String:
    return _set_id

func push_menu() -> void:
    ## Modal UI calls this so Steam switches to the menu set and gameplay input stops.
    _menu_depth += 1
    set_action_set(str(_doc.get("menu_set", "menu")))

func pop_menu() -> void:
    _menu_depth = maxi(0, _menu_depth - 1)
    if _menu_depth == 0:
        set_action_set(str(_doc.get("default_set", "gameplay")))

# --------------------------------------------------------------------- polling

func _process(delta: float) -> void:
    _poll_accum += delta
    if _poll_accum >= poll_controllers_sec:
        _poll_accum = 0.0
        _refresh_controllers()
    poll_now()

func poll_now() -> void:
    ## One Steam Input frame. Public so tests can step it without waiting for _process.
    if _steam == null:
        return
    _call("runFrame")
    if _active == 0:
        return
    var set_handle: Variant = _set_handles.get(_set_id)
    if set_handle != null:
        _call("activateActionSet", [_active, set_handle])
    var aset: Dictionary = (_doc.get("action_sets", {}) as Dictionary).get(_set_id, {})
    for name in aset.get("buttons", {}):
        var data: Variant = _call("getDigitalActionData", [_active, _digital_handles.get(name, 0)])
        _send(str((aset.buttons[name] as Dictionary).get("godot", name)), 1.0 if bool(_field(data, "state", false)) else 0.0)
    for name in aset.get("triggers", {}):
        var tdata: Variant = _call("getAnalogActionData", [_active, _analog_handles.get(name, 0)])
        var trigger: Dictionary = aset.triggers[name]
        _send(str(trigger.get("godot", name)), clampf(float(_field(tdata, "x", 0.0)), 0.0, 1.0))
    for name in aset.get("sticks", {}):
        var sdata: Variant = _call("getAnalogActionData", [_active, _analog_handles.get(name, 0)])
        var x := clampf(float(_field(sdata, "x", 0.0)), -1.0, 1.0)
        var y := clampf(float(_field(sdata, "y", 0.0)), -1.0, 1.0)
        if not steam_y_up:
            y = -y
        var names: Dictionary = aset.sticks[name].godot
        _send(str(names.right), maxf(x, 0.0))
        _send(str(names.left), maxf(-x, 0.0))
        _send(str(names.up), maxf(y, 0.0))
        _send(str(names.down), maxf(-y, 0.0))
    if _rumble_until_msec > 0 and Time.get_ticks_msec() >= _rumble_until_msec:
        _rumble_until_msec = 0
        _call("triggerVibration", [_active, 0, 0])
    # parse_input_event buffers until frame end. Flushing here removes one frame of latency.
    Input.flush_buffered_events()

func _send(action: String, strength: float) -> void:
    if not InputMap.has_action(action):
        return
    var previous := float(_held.get(action, 0.0))
    if absf(strength - previous) < 0.001:
        return
    var event := InputEventAction.new()
    event.action = action
    event.pressed = strength > 0.0
    event.strength = strength
    Input.parse_input_event(event)
    if strength > 0.0:
        _held[action] = strength
    else:
        _held.erase(action)

func _release_all() -> void:
    for action in _held.keys():
        var event := InputEventAction.new()
        event.action = action
        event.pressed = false
        Input.parse_input_event(event)
    _held.clear()
    Input.flush_buffered_events()

# ----------------------------------------------------------------- controllers

func _on_device_event() -> void:
    _refresh_controllers()

func _refresh_controllers() -> void:
    var list: Variant = _call("getConnectedControllers")
    _controllers = (list as Array).duplicate() if list is Array else []
    var next := int(_controllers[0]) if not _controllers.is_empty() else 0
    if next == _active:
        return
    _release_all()
    _active = next
    _device_type = int(_call("getInputTypeForHandle", [_active])) if _active != 0 else -1
    device_changed.emit(device_type_name())

func controller_count() -> int:
    return _controllers.size()

func device_type_name() -> String:
    ## Resolved from GodotSteam's own INPUT_TYPE_* constants, so it needs no hard-coded enum.
    if _active == 0:
        return "none"
    if ClassDB.class_exists("Steam"):
        for constant in ClassDB.class_get_integer_constant_list("Steam", true):
            if constant.begins_with("INPUT_TYPE_") and ClassDB.class_get_integer_constant("Steam", constant) == _device_type:
                return constant.trim_prefix("INPUT_TYPE_").to_lower()
    return "type_%d" % _device_type

func is_steam_controller_2026() -> bool:
    return device_type_name().contains("2026")

# --------------------------------------------------------------------- feedback

func rumble(left: float, right: float, seconds: float = 0.2) -> void:
    ## Steam converts rumble to haptics on Steam Controller and Steam Deck.
    if backend == "steam" and _active != 0:
        _call("triggerVibration", [_active, int(clampf(left, 0.0, 1.0) * 65535.0), int(clampf(right, 0.0, 1.0) * 65535.0)])
        _rumble_until_msec = Time.get_ticks_msec() + int(seconds * 1000.0)
    elif backend == "godot":
        Input.start_joy_vibration(0, clampf(right, 0.0, 1.0), clampf(left, 0.0, 1.0), seconds)

func show_binding_panel() -> bool:
    return backend == "steam" and _active != 0 and _call("showBindingPanel", [_active]) == true

func glyph_path(action: String) -> String:
    ## Path to the PNG glyph for the first binding of an action under the current set, or "".
    if backend != "steam" or _active == 0 or not _set_handles.has(_set_id):
        return ""
    var origins: Variant = null
    if _digital_handles.has(action):
        origins = _call("getDigitalActionOrigins", [_active, _set_handles[_set_id], _digital_handles[action]])
    elif _analog_handles.has(action):
        origins = _call("getAnalogActionOrigins", [_active, _set_handles[_set_id], _analog_handles[action]])
    if not origins is Array or (origins as Array).is_empty():
        return ""
    var size := _const("INPUT_GLYPH_SIZE_LARGE", 1)
    var path: Variant = _call("getGlyphPNGForActionOrigin", [origins[0], size, 0])
    return str(path) if path != null else ""

# --------------------------------------------------------------------- helpers

func _cache_handles() -> void:
    _set_handles.clear()
    _digital_handles.clear()
    _analog_handles.clear()
    for set_id in _doc.get("action_sets", {}):
        _set_handles[set_id] = _call("getActionSetHandle", [set_id])
        var aset: Dictionary = _doc.action_sets[set_id]
        for name in aset.get("buttons", {}):
            _digital_handles[name] = _call("getDigitalActionHandle", [name])
        for section in ["triggers", "sticks"]:
            for name in aset.get(section, {}):
                _analog_handles[name] = _call("getAnalogActionHandle", [name])

func _call(method: String, args: Array = []) -> Variant:
    if _steam == null:
        return null
    for candidate in [method, _snake(method)]:
        if _steam.has_method(candidate):
            return _steam.callv(candidate, args)
    _missing[method] = true
    return null

func missing_methods() -> Array:
    return _missing.keys()

func _snake(name: String) -> String:
    var out := ""
    for i in name.length():
        var c := name[i]
        if c != c.to_lower() and i > 0:
            out += "_"
        out += c.to_lower()
    return out

func _field(data: Variant, key: String, fallback: Variant) -> Variant:
    if data is Dictionary:
        return (data as Dictionary).get(key, fallback)
    if data is Object:
        var value: Variant = (data as Object).get(key)
        return fallback if value == null else value
    return fallback

func _const(name: String, fallback: int) -> int:
    if ClassDB.class_exists("Steam") and ClassDB.class_has_integer_constant("Steam", name):
        return ClassDB.class_get_integer_constant("Steam", name)
    return fallback

func _read_json(path: String) -> Dictionary:
    if not FileAccess.file_exists(path):
        return {}
    var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(path))
    return parsed if parsed is Dictionary else {}
