extends Node
## GMMenu: the title screen, the pause menu, loading, settings, and controls (docs/MENUS.md).
## content/ui/menu.json names the games the title screen starts and the settings players see. Settings with
## scope "machine" (video) live in user://settings.json; the rest, like bindings (GMInput), with the active
## profile (user://profiles/<id>/settings.json), so each player keeps their own. Escape (open_menu) pauses a game
## and goes back one screen in menus. The game pauses (SceneTree.paused) while the pause menu is open; the UI,
## input, and this node keep running.

const MENU_PATH := "res://content/ui/menu.json"
const SETTINGS_PATH := "user://settings.json"
const SCENES_PATH := "user://menu_checkpoints.json"
const MENU_SCREENS := ["main_menu", "pause_menu", "load_menu", "settings", "controls"]

var config := {}
var settings := {}          # setting id -> value
var settings_path := ""     # set to use one fixed file (tests); else per scope (machine, profile)
var game_choice := ""       # game id selected on the title screen
var save_choice := ""       # checkpoint id selected on the load screen
var setting_choice := ""    # setting id selected
var action_choice := ""     # action selected on the controls screen
var capturing := {}         # {action, kind, slot, since}: waiting for a key or button
var message := ""
var _scenes := {}           # checkpoint id -> scene path it was taken in
var _pending_restore := ""

func _ready() -> void:
    process_mode = Node.PROCESS_MODE_ALWAYS
    for name in ["GMUI", "GMInput"]:
        var n := get_node_or_null("/root/%s" % name)
        if n != null:
            n.process_mode = Node.PROCESS_MODE_ALWAYS
    config = GMFileUtil.read_json(MENU_PATH) if FileAccess.file_exists(MENU_PATH) else {}
    load_settings()
    var profiles := get_node_or_null("/root/GMProfiles")
    if profiles != null:
        profiles.profile_activated.connect(func(_id: String) -> void: load_settings())
    var stored: Variant = GMFileUtil.read_json(SCENES_PATH) if FileAccess.file_exists(SCENES_PATH) else {}
    _scenes = stored if stored is Dictionary else {}
    var cps := get_node_or_null("/root/GMCheckpoints")
    if cps != null:
        cps.checkpoint_completed.connect(_on_checkpoint)
    _register_ui()

# ------------------------------------------------------------------ settings

func setting_defs() -> Array:
    return config.get("settings", []) if config.get("settings") is Array else []

func _def(id: String) -> Dictionary:
    for d in setting_defs():
        if str(d.get("id", "")) == id:
            return d
    return {}

func value(id: String) -> Variant:
    return settings.get(id, _def(id).get("default"))

## The file a scope's settings live in: machine, or the active profile's (the machine's without one).
func settings_file(scope: String) -> String:
    if not settings_path.is_empty():
        return settings_path
    var profiles := get_node_or_null("/root/GMProfiles")
    if scope != "machine" and profiles != null and not str(profiles.get_active_id()).is_empty():
        return profiles.profile_path(str(profiles.get_active_id()), "settings.json")
    return SETTINGS_PATH

static func _scope(d: Dictionary) -> String:
    return str(d.get("scope", "profile"))

func load_settings() -> void:
    settings = {}
    for scope in ["machine", "profile"]:
        var path := settings_file(scope)
        var stored: Variant = GMFileUtil.read_json(path) if FileAccess.file_exists(path) else {}
        if stored is Dictionary:
            for d in setting_defs():
                if _scope(d) == scope and (stored as Dictionary).has(str(d.id)):
                    settings[str(d.id)] = stored[str(d.id)]
    for d in setting_defs():
        apply_setting(str(d.id))

func save_settings() -> void:
    var files := {}
    for d in setting_defs():
        var path := settings_file(_scope(d))
        if not files.has(path):
            files[path] = {}
        if settings.has(str(d.id)):
            files[path][str(d.id)] = settings[str(d.id)]
    for path in files:
        DirAccess.make_dir_recursive_absolute(str(path).get_base_dir())
        var f := FileAccess.open(str(path), FileAccess.WRITE)
        if f != null:
            f.store_string(JSON.stringify(files[path], "  "))
            f.close()

## Change a setting: percent and choice step up or down (direction 1 or -1); toggles flip.
func step_setting(id: String, direction: int) -> bool:
    var d := _def(id)
    if d.is_empty():
        return false
    match str(d.get("kind", "")):
        "percent":
            settings[id] = clampi(int(value(id)) + direction * int(d.get("step", 10)), 0, 100)
        "toggle":
            settings[id] = not bool(value(id))
        "choice":
            var options: Array = d.get("options", [])
            var i := maxi(0, options.find(value(id)))
            settings[id] = options[clampi(i + direction, 0, options.size() - 1)]
        _:
            return false
    apply_setting(id)
    save_settings()
    return true

func reset_settings() -> void:
    settings.clear()
    for d in setting_defs():
        apply_setting(str(d.id))
    save_settings()

func apply_setting(id: String) -> void:
    var d := _def(id)
    var v: Variant = value(id)
    if str(d.get("kind", "")) == "percent" and d.has("bus"):
        var bus := AudioServer.get_bus_index(str(d.bus))
        if bus >= 0:
            AudioServer.set_bus_volume_db(bus, linear_to_db(maxf(0.0001, float(v) / 100.0)))
            AudioServer.set_bus_mute(bus, int(v) == 0)
        return
    var headless := DisplayServer.get_name() == "headless"
    match str(d.get("apply", "")):
        "fullscreen":
            if not headless:
                DisplayServer.window_set_mode(DisplayServer.WINDOW_MODE_FULLSCREEN if bool(v) else DisplayServer.WINDOW_MODE_WINDOWED)
        "vsync":
            if not headless:
                DisplayServer.window_set_vsync_mode(DisplayServer.VSYNC_ENABLED if bool(v) else DisplayServer.VSYNC_DISABLED)
        "ui_scale":
            get_tree().root.content_scale_factor = float(v)

func setting_text(d: Dictionary) -> String:
    var v: Variant = value(str(d.id))
    match str(d.get("kind", "")):
        "percent":
            return "%s   %d%%" % [str(d.name), int(v)]
        "toggle":
            return "%s   %s" % [str(d.name), "on" if bool(v) else "off"]
        "choice":
            return "%s   %s" % [str(d.name), str(v)]
    return str(d.get("name", d.get("id", "")))

# ------------------------------------------------------------------ games, saves, pausing

func title_scene() -> String:
    return str(config.get("title_scene", "res://scenes/main_menu.tscn"))

## In a game: a scene other than the title screen, with a player.
func in_game() -> bool:
    var scene := get_tree().current_scene
    var agents := get_node_or_null("/root/GMAgents")
    return scene != null and scene.scene_file_path != title_scene() and agents != null and is_instance_valid(agents.get("player"))

func _game(id: String) -> Dictionary:
    for g in config.get("games", []):
        if str(g.get("id", "")) == id:
            return g
    return {}

func start_game(id: String) -> bool:
    var g := _game(id)
    if g.is_empty() or not ResourceLoader.exists(str(g.get("scene", ""))):
        message = "No such game."
        return false
    _leave_menus()
    get_tree().change_scene_to_file(str(g.scene))
    return true

func _on_checkpoint(info: Dictionary) -> void:
    var scene := get_tree().current_scene
    if scene != null and not scene.scene_file_path.is_empty():
        _scenes[str(info.get("id", ""))] = scene.scene_file_path
        var f := FileAccess.open(SCENES_PATH, FileAccess.WRITE)
        if f != null:
            f.store_string(JSON.stringify(_scenes))
            f.close()

## The active profile's checkpoints, newest first: [{id, label, created_unix, scene}].
func saves() -> Array:
    var cps := get_node_or_null("/root/GMCheckpoints")
    if cps == null:
        return []
    var out: Array = []
    for e in cps.list_checkpoints():
        out.append({"id": str(e.get("id", "")), "label": str(e.get("label", "")), "created_unix": int(e.get("created_unix", 0)),
            "scene": str(_scenes.get(str(e.get("id", "")), ""))})
    out.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return int(a.created_unix) > int(b.created_unix))
    return out

## Load a checkpoint: the scene it was taken in first (when it differs), then the checkpoint.
func load_save(id: String) -> bool:
    var entry := {}
    for s in saves():
        if str(s.id) == id:
            entry = s
    if entry.is_empty():
        message = "No such save."
        return false
    var scene := str(entry.scene)
    var current := get_tree().current_scene
    _leave_menus()
    if not scene.is_empty() and (current == null or current.scene_file_path != scene) and ResourceLoader.exists(scene):
        _pending_restore = id
        get_tree().change_scene_to_file(scene)
        _restore_after_load.call_deferred()
        return true
    return get_node("/root/GMCheckpoints").restore_checkpoint(id)

func _restore_after_load() -> void:
    for i in 3:
        await get_tree().process_frame
    if not _pending_restore.is_empty():
        var id := _pending_restore
        _pending_restore = ""
        get_node("/root/GMCheckpoints").restore_checkpoint(id)

func continue_game() -> bool:
    var list := saves()
    if list.is_empty():
        message = "Nothing to continue yet."
        return false
    return load_save(str(list[0].id))

func pause(on: bool) -> void:
    var ui := get_node_or_null("/root/GMUI")
    get_tree().paused = on
    if on:
        ui.open_screen("pause_menu")
    else:
        for id in ["pause_menu", "load_menu", "settings", "controls"]:
            ui.close_screen(id)

func _leave_menus() -> void:
    get_tree().paused = false
    capturing = {}
    var ui := get_node_or_null("/root/GMUI")
    for id in MENU_SCREENS:
        ui.close_screen(id)

func to_title() -> void:
    _leave_menus()
    get_node("/root/GMUI").close_all()
    get_tree().change_scene_to_file(title_scene())

## Escape: back out of the top menu screen, or pause a game.
func back() -> void:
    var ui := get_node_or_null("/root/GMUI")
    var top: String = ui.top_screen()
    if top == "pause_menu":
        pause(false)
    elif top == "main_menu":
        return
    elif not top.is_empty() and ui.has_modal():
        ui.close_screen(top)
    elif in_game():
        pause(true)

func _unhandled_input(event: InputEvent) -> void:
    if not capturing.is_empty() or not event.is_action_pressed("open_menu"):
        return
    var build := get_node_or_null("/root/GMBuild")
    if build != null and not str(build.get("building")).is_empty():
        return
    back()
    get_viewport().set_input_as_handled()

# ------------------------------------------------------------------ controls

func start_capture(kind: String, slot: int) -> bool:
    if action_choice.is_empty():
        message = "Choose an action."
        return false
    capturing = {"action": action_choice, "kind": kind, "slot": slot, "since": Time.get_ticks_msec()}
    message = "Press a %s for %s (Escape cancels)." % ["key or mouse button" if kind == "keys" else "controller button or stick", str(get_node("/root/GMInput").binding_of(action_choice).get("title", action_choice))]
    return true

func _process(_delta: float) -> void:
    if not capturing.is_empty() and Time.get_ticks_msec() - int(capturing.since) > int(GMTuning.number("input.rebind_timeout") * 1000.0):
        capturing = {}
        message = "No input; nothing changed."

func _input(event: InputEvent) -> void:
    if capturing.is_empty() or event.is_echo():
        return
    if Time.get_ticks_msec() - int(capturing.since) < GMTuning.integer("menu.capture_grace_ms"):
        return  # the click that started the capture
    capture(event)
    get_viewport().set_input_as_handled()

## Bind the captured event (tests call this directly). Escape cancels a keyboard capture.
func capture(event: InputEvent) -> Dictionary:
    var input := get_node("/root/GMInput")
    if event is InputEventKey and str(capturing.get("kind", "")) == "keys" and [KEY_CTRL, KEY_SHIFT, KEY_ALT, KEY_META].has((event as InputEventKey).physical_keycode):
        # A modifier waits for the key it goes with; released alone, the modifier itself is the binding.
        if event.is_pressed():
            capturing["modifier"] = input.spec_of(event)
            message = "%s+... (release it to bind %s alone)" % [str(capturing.modifier).substr(4), str(capturing.modifier).substr(4)]
            return {"ok": false, "detail": message}
        if capturing.has("modifier"):
            var lone: Dictionary = input.bind(str(capturing.action), "keys", int(capturing.slot), str(capturing.modifier))
            capturing = {}
            message = str(lone.detail)
            return lone
        return {"ok": false, "detail": ""}
    if not event.is_pressed():
        return {"ok": false, "detail": ""}
    if event is InputEventKey and (event as InputEventKey).physical_keycode == KEY_ESCAPE:
        capturing = {}
        message = "Cancelled."
        return {"ok": false, "detail": message}
    var spec: String = input.spec_of(event)
    if spec.is_empty():
        return {"ok": false, "detail": ""}
    var wants_keys := str(capturing.kind) == "keys"
    if (spec.begins_with("key:") or spec.begins_with("mouse:")) != wants_keys:
        return {"ok": false, "detail": ""}  # keep waiting for the right kind of input
    var r: Dictionary = input.bind(str(capturing.action), str(capturing.kind), int(capturing.slot), spec)
    capturing = {}
    message = str(r.detail)
    return r

func control_rows() -> Array:
    var input := get_node("/root/GMInput")
    var steam: bool = str(input.backend) == "steam"
    var out: Array = []
    for row in input.bindable():
        var keys: Array = (row.keys as Array).map(func(x: Variant) -> String: return input.spec_text(str(x)))
        var pad: Array = (row.pad as Array).map(func(x: Variant) -> String: return input.spec_text(str(x)))
        out.append({"id": str(row.action), "text": "%s%s   %s   |   %s" % ["* " if bool(row.changed) else "", str(row.title),
            ", ".join(keys) if not keys.is_empty() else "unbound", "Steam" if steam else (", ".join(pad) if not pad.is_empty() else "no pad")],
            "color": "#f0c060" if bool(row.changed) else ""})
    return out

func control_detail() -> String:
    if not capturing.is_empty():
        return message
    var input := get_node("/root/GMInput")
    var row: Dictionary = input.binding_of(action_choice)
    var steam_note := "  Controller bindings are set in Steam (Steam binding panel)." if str(input.backend) == "steam" else ""
    if row.is_empty():
        return "Choose an action, then set a key or pad binding. Taking a key from another action unbinds it there.%s" % steam_note
    return "%s (%s): keys %s; pad %s.%s%s" % [str(row.title), str(row.set), ", ".join((row.keys as Array).map(func(x: Variant) -> String: return input.spec_text(str(x)))),
        ", ".join((row.pad as Array).map(func(x: Variant) -> String: return input.spec_text(str(x)))), steam_note, "  " + message if not message.is_empty() else ""]

# ------------------------------------------------------------------ screens

func _register_ui() -> void:
    var ui := get_node_or_null("/root/GMUI")
    if ui == null:
        return
    ui.register_getter("menu.title", func() -> Variant: return str(config.get("title", "")))
    ui.register_getter("menu.subtitle", func() -> Variant: return str(config.get("subtitle", "")))
    ui.register_getter("menu.games", func() -> Variant:
        return (config.get("games", []) as Array).map(func(g: Dictionary) -> Dictionary: return {"id": str(g.id), "text": str(g.get("name", g.id))}))
    ui.register_getter("menu.message", func() -> Variant: return message)
    ui.register_getter("menu.saves", func() -> Variant:
        return saves().map(func(s: Dictionary) -> Dictionary:
            return {"id": str(s.id), "text": "%s   %s%s" % [Time.get_datetime_string_from_unix_time(int(s.created_unix), true), str(s.label) if not str(s.label).is_empty() else str(s.id),
                "" if str(s.scene).is_empty() else "   (%s)" % str(s.scene).get_file().get_basename()]}))
    ui.register_getter("settings.rows", func() -> Variant:
        return setting_defs().map(func(d: Dictionary) -> Dictionary: return {"id": str(d.id), "text": setting_text(d)}))
    ui.register_getter("controls.rows", func() -> Variant: return control_rows())
    ui.register_getter("controls.detail", func() -> Variant: return control_detail())
    ui.register_action("menu_game", func(_a: Dictionary, sel: String) -> bool:
            game_choice = sel
            return true)
    ui.register_action("menu_start", func(_a: Dictionary, _s: String) -> bool: return start_game(game_choice if not game_choice.is_empty() else str((config.get("games", [{}]) as Array)[0].get("id", ""))))
    ui.register_action("menu_continue", func(_a: Dictionary, _s: String) -> bool: return continue_game())
    ui.register_action("menu_load", func(_a: Dictionary, _s: String) -> bool: return ui.open_screen("load_menu"))
    ui.register_action("menu_settings", func(_a: Dictionary, _s: String) -> bool: return ui.open_screen("settings"))
    ui.register_action("menu_controls", func(_a: Dictionary, _s: String) -> bool:
            message = ""
            return ui.open_screen("controls"))
    ui.register_action("menu_profiles", func(_a: Dictionary, _s: String) -> bool: return ui.open_screen("profile_menu"))
    ui.register_action("menu_quit", func(_a: Dictionary, _s: String) -> bool:
            get_tree().quit()
            return true)
    ui.register_action("menu_resume", func(_a: Dictionary, _s: String) -> bool:
            pause(false)
            return true)
    ui.register_action("menu_save", func(_a: Dictionary, _s: String) -> bool:
            var ok: bool = get_node("/root/GMCheckpoints").request_checkpoint("pc", "saved from the menu")
            message = "Saving..." if ok else "Cannot save now."
            return ok)
    ui.register_action("menu_title", func(_a: Dictionary, _s: String) -> bool:
            to_title()
            return true)
    ui.register_action("menu_back", func(_a: Dictionary, _s: String) -> bool:
            back()
            return true)
    ui.register_action("menu_save_pick", func(_a: Dictionary, sel: String) -> bool:
            save_choice = sel
            return true)
    ui.register_action("menu_load_go", func(_a: Dictionary, _s: String) -> bool: return load_save(save_choice))
    ui.register_action("settings_pick", func(_a: Dictionary, sel: String) -> bool:
            setting_choice = sel
            return true)
    ui.register_action("settings_lower", func(_a: Dictionary, _s: String) -> bool: return step_setting(setting_choice, -1))
    ui.register_action("settings_raise", func(_a: Dictionary, _s: String) -> bool: return step_setting(setting_choice, 1))
    ui.register_action("settings_reset", func(_a: Dictionary, _s: String) -> bool:
            reset_settings()
            return true)
    ui.register_action("controls_pick", func(_a: Dictionary, sel: String) -> bool:
            action_choice = sel
            message = ""
            return true)
    ui.register_action("controls_key_one", func(_a: Dictionary, _s: String) -> bool: return start_capture("keys", 0))
    ui.register_action("controls_key_two", func(_a: Dictionary, _s: String) -> bool: return start_capture("keys", 1))
    ui.register_action("controls_pad", func(_a: Dictionary, _s: String) -> bool: return start_capture("pad", 0))
    ui.register_action("controls_clear", func(_a: Dictionary, _s: String) -> bool:
            if action_choice.is_empty():
                return false
            get_node("/root/GMInput").unbind(action_choice, "keys")
            get_node("/root/GMInput").unbind(action_choice, "pad")
            return true)
    ui.register_action("controls_reset_one", func(_a: Dictionary, _s: String) -> bool:
            get_node("/root/GMInput").reset_bindings(action_choice)
            return not action_choice.is_empty())
    ui.register_action("controls_reset_all", func(_a: Dictionary, _s: String) -> bool:
            get_node("/root/GMInput").reset_bindings()
            message = "All controls are back to their defaults."
            return true)
    ui.register_action("controls_steam", func(_a: Dictionary, _s: String) -> bool: return get_node("/root/GMInput").show_binding_panel())
