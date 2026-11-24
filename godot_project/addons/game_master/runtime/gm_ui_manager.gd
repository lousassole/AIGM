extends Node
## Builds UI from compiled blueprint manifests (content/ui/compiled/*.json).
## Manifests are data. This script is the only place that turns them into Controls, and it
## accepts only the closed primitive set in content/ui/primitives.json. Every _build_<name>
## function below must match one primitive; a Python test enforces that.

const FileUtil := preload("res://addons/game_master/runtime/gm_file_util.gd")
const UI_ROOT := "res://content/ui"

signal screen_opened(screen_id: String)
signal screen_closed(screen_id: String)
signal action_executed(action: String, args: Dictionary)
signal action_denied(action: String, reason: String)
signal asset_refused(asset_id: String, reason: String)

## Permissions that screens may use. The GM grants "checkpoint" and "profiles".
var granted: Dictionary = {"ui": true, "events": true}
var poll_interval_sec := 0.0          # ui.poll_seconds, set at start
var announcement_visible_msec := 0    # ui.announcement_seconds, set at start

var _catalog: Dictionary = {}
var _strings: Dictionary = {}
var _values: Dictionary = {}          # published provider values
var _getters: Dictionary = {}         # provider path -> Callable
var _list_cache: Dictionary = {}      # builtin list provider caches
var _handlers: Dictionary = {}        # action name -> Callable(args, selection)
var _stack: Array[Dictionary] = []    # {id, frame, paths, bindings, modal}
var _textures: Dictionary = {}        # "id@sha" -> Texture2D
var _images := {}   # asset id -> Image, or null when refused
var _accum := 0.0

func _ready() -> void:
    poll_interval_sec = GMTuning.number("ui.poll_seconds")
    announcement_visible_msec = int(GMTuning.number("ui.announcement_seconds") * 1000.0)
    _catalog = _read_json("%s/catalog.json" % UI_ROOT)
    _strings = _read_json("%s/strings/en.json" % UI_ROOT)
    _register_builtin_actions()
    _register_builtin_providers()
    set_process(false)

# ----------------------------------------------------------------- permissions

func grant(permission: String) -> void:
    granted[permission] = true

func revoke(permission: String) -> void:
    granted.erase(permission)

# ------------------------------------------------------------------- providers

func publish(path: String, value: Variant) -> void:
    ## Game code pushes a value for a provider path declared in catalog.json.
    _values[path] = value

func register_getter(path: String, getter: Callable) -> void:
    _getters[path] = getter

func invalidate(path: String = "") -> void:
    if path.is_empty():
        _list_cache.clear()
    else:
        _list_cache.erase(path)

func get_value(path: String) -> Variant:
    if _getters.has(path):
        return (_getters[path] as Callable).call()
    if _values.has(path):
        return _values[path]
    return _default_for(path)

func _default_for(path: String) -> Variant:
    var info: Dictionary = (_catalog.get("providers", {}) as Dictionary).get(path, {})
    match str(info.get("type", "")):
        "number": return 0
        "bool": return false
        "list": return []
        _: return ""

func _register_builtin_providers() -> void:
    register_getter("director.announcement", func() -> Variant:
        var last := _last_announcement()
        return str(last.get("message", "")))
    register_getter("director.announcement.visible", func() -> Variant:
        var last := _last_announcement()
        if last.is_empty():
            return false
        return Time.get_ticks_msec() - int(last.get("created_at_msec", 0)) < announcement_visible_msec)
    register_getter("profiles.list", func() -> Variant:
        if not _list_cache.has("profiles.list"):
            var items: Array = []
            var profiles := get_node_or_null("/root/GMProfiles")
            if profiles != null:
                for entry in profiles.list_profiles():
                    items.append({"id": str(entry.profile_id), "text": str(entry.display_name)})
            _list_cache["profiles.list"] = items
        return _list_cache["profiles.list"])
    register_getter("checkpoints.list", func() -> Variant:
        if not _list_cache.has("checkpoints.list"):
            var items: Array = []
            var cps := get_node_or_null("/root/GMCheckpoints")
            if cps != null:
                var entries: Array = cps.list_checkpoints()
                entries.reverse()
                for entry in entries:
                    var stamp := Time.get_datetime_string_from_unix_time(int(entry.created_unix), true)
                    var label := str(entry.label)
                    items.append({"id": str(entry.id), "text": "%s  %s%s" % [stamp, str(entry.source), ("  " + label) if not label.is_empty() else ""]})
            _list_cache["checkpoints.list"] = items
        return _list_cache["checkpoints.list"])
    var cps_node := get_node_or_null("/root/GMCheckpoints")
    if cps_node != null:
        cps_node.checkpoint_completed.connect(func(_i: Dictionary) -> void: invalidate("checkpoints.list"))
        cps_node.checkpoint_restored.connect(func(_i: Dictionary) -> void: invalidate("checkpoints.list"))
    var prof_node := get_node_or_null("/root/GMProfiles")
    if prof_node != null:
        for sig in [prof_node.profile_created, prof_node.profile_activated, prof_node.profile_deleted]:
            (sig as Signal).connect(func(_id: String) -> void: invalidate())

func _last_announcement() -> Dictionary:
    var director := get_node_or_null("/root/GMDirector")
    if director == null or director.announcements.is_empty():
        return {}
    return director.announcements[director.announcements.size() - 1]

# --------------------------------------------------------------------- actions

func register_action(action: String, handler: Callable) -> void:
    ## Coding agents add actions here in reviewed code, then add them to catalog.json.
    _handlers[action] = handler

func _register_builtin_actions() -> void:
    register_action("open_screen", func(args: Dictionary, _sel: String) -> bool: return open_screen(str(args.get("screen", ""))))
    register_action("sheet_ability_pick", func(_args: Dictionary, sel: String) -> bool:
        var sheet := get_node_or_null("/root/GMSheetComponent")
        if sheet == null or sel.is_empty():
            return false
        return sheet.raise_rating("skill", sel)
    )
    register_action("close_screen", func(_args: Dictionary, _sel: String) -> bool: return close_screen())
    register_action("emit_event", func(args: Dictionary, _sel: String) -> bool:
        var bus := get_node_or_null("/root/GMEvents")
        if bus == null:
            return false
        bus.publish(StringName("ui.%s" % str(args.get("event", ""))), {})
        return true)
    register_action("request_checkpoint", func(args: Dictionary, _sel: String) -> bool:
        var cps := get_node_or_null("/root/GMCheckpoints")
        return cps != null and cps.request_checkpoint("pc", str(args.get("label", ""))))
    register_action("restore_checkpoint", func(_args: Dictionary, sel: String) -> bool:
        var cps := get_node_or_null("/root/GMCheckpoints")
        return cps != null and not sel.is_empty() and cps.restore_checkpoint(sel))
    register_action("activate_profile", func(_args: Dictionary, sel: String) -> bool:
        var profiles := get_node_or_null("/root/GMProfiles")
        return profiles != null and not sel.is_empty() and profiles.set_active(sel))

func dispatch(action_def: Dictionary, selection: String = "") -> bool:
    var action := str(action_def.get("action", ""))
    var args: Dictionary = action_def.get("args", {})
    var info: Variant = (_catalog.get("actions", {}) as Dictionary).get(action)
    if info == null or not _handlers.has(action):
        action_denied.emit(action, "unknown action")
        return false
    var permission := str((info as Dictionary).get("permission", ""))
    if not bool(granted.get(permission, false)):
        action_denied.emit(action, "permission '%s' not granted" % permission)
        return false
    var ok: bool = (_handlers[action] as Callable).call(args, selection)
    if ok:
        action_executed.emit(action, args)
    return ok

# --------------------------------------------------------------------- screens

func is_open(screen_id: String) -> bool:
    for entry in _stack:
        if entry.id == screen_id:
            return true
    return false

## Whether a modal screen is open (gameplay keys such as casting wait while one is).
func has_modal() -> bool:
    for entry in _stack:
        if bool(entry.get("modal", false)):
            return true
    return false

func top_screen() -> String:
    return str(_stack[_stack.size() - 1].id) if not _stack.is_empty() else ""

func open_screen(screen_id: String, host: Control = null) -> bool:
    ## With a host Control, the screen fills that Control instead of the viewport (tests, previews).
    if is_open(screen_id):
        return true
    var manifest := _read_json("%s/compiled/%s.json" % [UI_ROOT, screen_id])
    if manifest.is_empty() or str(manifest.get("kind", "")) != "compiled_screen":
        push_warning("GMUI: no compiled screen '%s'" % screen_id)
        return false
    invalidate()
    var entry := {"id": screen_id, "paths": {}, "bindings": [], "modal": bool(manifest.get("modal", false))}
    var textures := _load_assets(manifest)
    var frame := Control.new()
    frame.name = "GMUI_%s" % screen_id
    frame.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
    frame.mouse_filter = Control.MOUSE_FILTER_STOP if entry.modal else Control.MOUSE_FILTER_IGNORE
    var root := _build_node(manifest.root, entry, textures)
    frame.add_child(root)
    if host != null:
        host.add_child(frame)
        entry["layer_node"] = null
    else:
        var layer := CanvasLayer.new()
        layer.layer = int(manifest.get("layer", GMTuning.integer("ui.default_layer")))
        layer.add_child(frame)
        add_child(layer)
        entry["layer_node"] = layer
    frame.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
    entry["frame"] = frame
    _apply_anchor(root, str((manifest.root.get("layout", {}) as Dictionary).get("anchors", "")))
    _stack.append(entry)
    if entry.modal:
        _menu_mode(true)
    _refresh_entry(entry, true)
    var focus_path := str(manifest.get("initial_focus", ""))
    if not focus_path.is_empty() and (entry.paths as Dictionary).has(focus_path):
        ((entry.paths as Dictionary)[focus_path] as Control).call_deferred("grab_focus")
    set_process(true)
    screen_opened.emit(screen_id)
    return true

func close_screen(screen_id: String = "") -> bool:
    var index := _stack.size() - 1
    if not screen_id.is_empty():
        index = -1
        for i in _stack.size():
            if _stack[i].id == screen_id:
                index = i
    if index < 0:
        return false
    var entry: Dictionary = _stack[index]
    _stack.remove_at(index)
    if entry.modal:
        _menu_mode(false)
    var holder: Node = entry.get("layer_node") if entry.get("layer_node") != null else entry.frame
    holder.queue_free()
    set_process(not _stack.is_empty())
    screen_closed.emit(str(entry.id))
    return true

func _menu_mode(on: bool) -> void:
    ## Modal screens switch the input layer to the menu action set.
    var input := get_node_or_null("/root/GMInput")
    if input != null:
        input.push_menu() if on else input.pop_menu()

func close_all() -> void:
    while not _stack.is_empty():
        close_screen()

func dump_layout(screen_id: String) -> Array[Dictionary]:
    var out: Array[Dictionary] = []
    for entry in _stack:
        if entry.id == screen_id:
            for path in entry.paths:
                var control: Control = entry.paths[path]
                out.append({"path": path, "rect": control.get_global_rect(), "visible": control.is_visible_in_tree()})
    return out

func get_control(screen_id: String, path: String) -> Control:
    for entry in _stack:
        if entry.id == screen_id and (entry.paths as Dictionary).has(path):
            return entry.paths[path]
    return null

func refresh() -> void:
    for entry in _stack:
        _refresh_entry(entry, false)

func _process(delta: float) -> void:
    _accum += delta
    if _accum >= poll_interval_sec:
        _accum = 0.0
        refresh()

# -------------------------------------------------------------------- building

func _build_node(def: Dictionary, entry: Dictionary, textures: Dictionary) -> Control:
    var kind := str(def.type)
    var builder := "_build_%s" % kind
    if not has_method(builder):
        push_error("GMUI: unknown primitive '%s'" % kind)
        return Control.new()
    var props: Dictionary = def.get("props", {})
    var style: Dictionary = def.get("style", {})
    var control: Control = call(builder, props, style, textures)
    control.name = str(def.path).get_file()
    (entry.paths as Dictionary)[str(def.path)] = control
    _apply_layout(control, def.get("layout", {}))
    for child_def in def.get("children", []):
        control.add_child(_build_node(child_def, entry, textures))
    _register_bindings(control, def, entry)
    return control

func _build_panel(props: Dictionary, style: Dictionary, textures: Dictionary) -> Control:
    var panel := PanelContainer.new()
    var box: StyleBox
    var skin := str(props.get("skin", ""))
    if not skin.is_empty() and textures.has(skin):
        var tex := StyleBoxTexture.new()
        tex.texture = textures[skin]
        box = tex
    else:
        box = _flat(style)
    var pad := float(props.get("padding", 0))
    box.content_margin_left = pad
    box.content_margin_right = pad
    box.content_margin_top = pad
    box.content_margin_bottom = pad
    panel.add_theme_stylebox_override("panel", box)
    return panel

func _build_vbox(props: Dictionary, _style: Dictionary, _textures: Dictionary) -> Control:
    var box := VBoxContainer.new()
    _box_props(box, props)
    return box

func _build_hbox(props: Dictionary, _style: Dictionary, _textures: Dictionary) -> Control:
    var box := HBoxContainer.new()
    _box_props(box, props)
    return box

func _box_props(box: BoxContainer, props: Dictionary) -> void:
    box.add_theme_constant_override("separation", int(props.get("separation", GMTuning.integer("ui.default_separation"))))
    match str(props.get("align", "begin")):
        "center": box.alignment = BoxContainer.ALIGNMENT_CENTER
        "end": box.alignment = BoxContainer.ALIGNMENT_END
        _: box.alignment = BoxContainer.ALIGNMENT_BEGIN

func _build_grid(props: Dictionary, _style: Dictionary, _textures: Dictionary) -> Control:
    var grid := GridContainer.new()
    grid.columns = int(props.get("columns", GMTuning.integer("ui.default_columns")))
    var sep := int(props.get("separation", GMTuning.integer("ui.default_separation")))
    grid.add_theme_constant_override("h_separation", sep)
    grid.add_theme_constant_override("v_separation", sep)
    return grid

func _build_margin(props: Dictionary, _style: Dictionary, _textures: Dictionary) -> Control:
    var margin := MarginContainer.new()
    for side in ["left", "right", "top", "bottom"]:
        margin.add_theme_constant_override("margin_%s" % side, int(props.get("margin", 0)))
    return margin

func _build_scroll(_props: Dictionary, _style: Dictionary, _textures: Dictionary) -> Control:
    return ScrollContainer.new()

func _build_label(props: Dictionary, style: Dictionary, _textures: Dictionary) -> Control:
    var label := Label.new()
    label.text = text_for(str(props.get("text_key", "")), {})
    label.set_meta("gm_text_key", str(props.get("text_key", "")))
    match str(props.get("align", "left")):
        "center": label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
        "right": label.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
    if bool(props.get("wrap", false)):
        label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
    _font(label, style)
    return label

func _build_button(props: Dictionary, style: Dictionary, textures: Dictionary) -> Control:
    var button := Button.new()
    button.text = text_for(str(props.get("text_key", "")), {})
    var icon := str(props.get("icon", ""))
    if not icon.is_empty() and textures.has(icon):
        button.icon = textures[icon]
    button.focus_mode = Control.FOCUS_ALL
    var normal := _flat(style)
    var pad := GMTuning.pair("ui.button_padding")
    normal.content_margin_left = pad.x
    normal.content_margin_right = pad.x
    normal.content_margin_top = pad.y
    normal.content_margin_bottom = pad.y
    button.add_theme_stylebox_override("normal", normal)
    var hover := normal.duplicate() as StyleBoxFlat
    hover.bg_color = hover.bg_color.lightened(GMTuning.number("ui.button_hover_lighten"))
    button.add_theme_stylebox_override("hover", hover)
    var pressed := normal.duplicate() as StyleBoxFlat
    pressed.bg_color = pressed.bg_color.darkened(GMTuning.number("ui.button_pressed_darken"))
    button.add_theme_stylebox_override("pressed", pressed)
    var focus := normal.duplicate() as StyleBoxFlat
    focus.border_color = _color(style.get("color", "#ffffff"))
    focus.set_border_width_all(maxi(GMTuning.integer("ui.focus_border"), int(style.get("border_width", 0))))
    button.add_theme_stylebox_override("focus", focus)
    _font(button, style)
    return button

func _build_text_input(props: Dictionary, style: Dictionary, _textures: Dictionary) -> Control:
    var line := LineEdit.new()
    line.placeholder_text = text_for(str(props.get("placeholder_key", "")), {}) if props.has("placeholder_key") else ""
    line.max_length = int(props.get("max_length", GMTuning.integer("ui.text_max_length")))
    line.focus_mode = Control.FOCUS_ALL
    line.custom_minimum_size = Vector2(GMTuning.integer("ui.text_min_width"), 0)
    line.add_theme_stylebox_override("normal", _flat(style))
    _font(line, style)
    return line

func _build_progress(_props: Dictionary, style: Dictionary, _textures: Dictionary) -> Control:
    var bar := ProgressBar.new()
    bar.show_percentage = false
    bar.max_value = 1.0
    bar.add_theme_stylebox_override("background", _flat({"background": style.get("background", "#000000"), "radius": style.get("radius", 0)}))
    bar.add_theme_stylebox_override("fill", _flat({"background": style.get("color", "#ffffff"), "radius": style.get("radius", 0)}))
    return bar

func _build_texture(props: Dictionary, _style: Dictionary, textures: Dictionary) -> Control:
    var rect := TextureRect.new()
    var id := str(props.get("texture", ""))
    if textures.has(id):
        rect.texture = textures[id]
    var fit := str(props.get("fit", "keep"))
    rect.expand_mode = TextureRect.EXPAND_KEEP_SIZE if fit == "keep" else TextureRect.EXPAND_IGNORE_SIZE
    match fit:
        "stretch": rect.stretch_mode = TextureRect.STRETCH_SCALE
        "aspect": rect.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT
        _: rect.stretch_mode = TextureRect.STRETCH_KEEP
    return rect

func _build_item_list(_props: Dictionary, style: Dictionary, _textures: Dictionary) -> Control:
    var list := ItemList.new()
    list.focus_mode = Control.FOCUS_ALL
    return list

func _build_item_grid(props: Dictionary, _style: Dictionary, _textures: Dictionary) -> Control:
    ## One inventory grid: items drawn from their art; pick up, turn, and drop with mouse, keys, or pad.
    var view := GMItemGridView.new()
    view.cell_size = maxi(1, int(props.get("cell_size", GMTuning.integer("ui.item_grid.cell_size"))))  # primitives.json limits the prop
    return view

func _build_avatar(props: Dictionary, _style: Dictionary, _textures: Dictionary) -> Control:
    ## A character drawn from a look: the creator's working copy, or the player's saved character.
    var box := Control.new()
    box.custom_minimum_size = GMTuning.pair("ui.avatar_box")
    box.mouse_filter = Control.MOUSE_FILTER_IGNORE
    var avatar := GMAvatar.new()
    avatar.name = "Avatar"
    avatar.scale = Vector2.ONE * float(maxi(1, int(props.get("scale", GMTuning.integer("ui.avatar_scale")))))  # primitives.json limits the prop
    box.add_child(avatar)
    var looks := get_node_or_null("/root/GMAppearance")
    if looks == null:
        return box
    var from_creator := str(props.get("source", "creator")) == "creator"
    var show := func() -> void:
        if is_instance_valid(avatar):
            avatar.position = box.size * GMTuning.pair("ui.avatar_anchor")
            avatar.set_spec(looks.creator_spec if from_creator else looks.player_character().spec)
    box.resized.connect(show)
    # Disconnect when the screen closes: a signal that outlives the freed avatar reports an error on every emit.
    if from_creator:
        looks.creator_changed.connect(show)
        box.tree_exiting.connect(func() -> void: looks.creator_changed.disconnect(show))
    else:
        var on_changed := func(_c: Dictionary) -> void: show.call()
        looks.player_character_changed.connect(on_changed)
        box.tree_exiting.connect(func() -> void: looks.player_character_changed.disconnect(on_changed))
    show.call_deferred()
    return box

func _build_world_map(props: Dictionary, _style: Dictionary, _textures: Dictionary) -> Control:
    ## The world map around the player: visited regions, towns, roads, rivers, coasts, landmarks, stairs.
    var view := GMWorldMap.new()
    view.radius = maxi(1, int(props.get("radius", GMTuning.integer("ui.world_map.radius"))))  # primitives.json limits the prop
    view.custom_minimum_size = GMTuning.pair("ui.world_map.min_size")
    view.mouse_filter = Control.MOUSE_FILTER_IGNORE
    view.resized.connect(view.queue_redraw)
    view.refresh.call_deferred()
    return view

func _build_color_picker(_props: Dictionary, _style: Dictionary, _textures: Dictionary) -> Control:
    ## A button that opens a color picker. Changing the color sends "#rrggbb" as the selection.
    var button := ColorPickerButton.new()
    button.edit_alpha = false
    button.custom_minimum_size = GMTuning.pair("ui.button_min_size")
    button.focus_mode = Control.FOCUS_ALL
    return button

func _build_spacer(_props: Dictionary, _style: Dictionary, _textures: Dictionary) -> Control:
    return Control.new()

func _build_separator(_props: Dictionary, _style: Dictionary, _textures: Dictionary) -> Control:
    return HSeparator.new()

# ------------------------------------------------------------------ style, layout

func _color(value: Variant) -> Color:
    return Color.html(str(value)) if str(value).begins_with("#") else Color.WHITE

func _flat(style: Dictionary) -> StyleBoxFlat:
    var box := StyleBoxFlat.new()
    box.bg_color = _color(style.get("background", "#00000000")) if style.has("background") else Color(0, 0, 0, 0)
    if style.has("border_color"):
        box.border_color = _color(style.border_color)
    box.set_border_width_all(int(style.get("border_width", 0)))
    box.set_corner_radius_all(int(style.get("radius", 0)))
    return box

func _font(control: Control, style: Dictionary) -> void:
    ## Theme fonts are not applied in v29: every screen uses the engine default font.
    if style.has("color"):
        control.add_theme_color_override("font_color", _color(style.color))
        control.add_theme_color_override("font_hover_color", _color(style.color))
        control.add_theme_color_override("font_pressed_color", _color(style.color))
        control.add_theme_color_override("font_focus_color", _color(style.color))
    if style.has("font_size"):
        control.add_theme_font_size_override("font_size", int(style.font_size))

func _apply_layout(control: Control, layout: Dictionary) -> void:
    if layout.has("min_size"):
        var size: Array = layout.min_size
        control.custom_minimum_size = Vector2(float(size[0]), float(size[1]))
    if bool(layout.get("expand_h", false)):
        control.size_flags_horizontal = Control.SIZE_EXPAND_FILL
    if bool(layout.get("expand_v", false)):
        control.size_flags_vertical = Control.SIZE_EXPAND_FILL

const ANCHOR_PRESETS := {
    "full": Control.PRESET_FULL_RECT, "top_left": Control.PRESET_TOP_LEFT,
    "top_center": Control.PRESET_CENTER_TOP, "top_right": Control.PRESET_TOP_RIGHT,
    "center": Control.PRESET_CENTER, "bottom_left": Control.PRESET_BOTTOM_LEFT,
    "bottom_center": Control.PRESET_CENTER_BOTTOM, "bottom_right": Control.PRESET_BOTTOM_RIGHT,
}

func _apply_anchor(root: Control, anchors: String) -> void:
    if anchors.is_empty() or not ANCHOR_PRESETS.has(anchors):
        return
    var mode := Control.PRESET_MODE_MINSIZE if anchors != "full" else Control.PRESET_MODE_KEEP_SIZE
    root.set_anchors_and_offsets_preset(ANCHOR_PRESETS[anchors], mode)

# -------------------------------------------------------------------------- text

func text_for(key: String, values: Dictionary) -> String:
    var text := str(_strings.get(key, key))
    for name in values:
        text = text.replace("{%s}" % name, _scalar_text(values[name]))
    return text

func _scalar_text(value: Variant) -> String:
    if value is float and is_equal_approx(value, roundf(value)):
        return str(int(value))
    return str(value)

# ---------------------------------------------------------------------- bindings

func _register_bindings(control: Control, def: Dictionary, entry: Dictionary) -> void:
    var bindings: Array = entry.bindings
    if def.has("bind"):
        bindings.append({"kind": "bind", "control": control, "type": str(def.type), "bind": def.bind, "last": null})
    if def.has("visible_when"):
        bindings.append({"kind": "visible", "control": control, "cond": def.visible_when, "last": null})
    var handlers: Dictionary = def.get("on", {})
    if handlers.has("pressed") and control is Button:
        var action: Dictionary = handlers.pressed
        (control as Button).pressed.connect(func() -> void: dispatch(action))
    if handlers.has("submitted") and control is LineEdit:
        var submit_action: Dictionary = handlers.submitted
        (control as LineEdit).text_submitted.connect(func(text: String) -> void:
            (control as LineEdit).clear()
            dispatch(submit_action, text))
    if handlers.has("changed") and control is ColorPickerButton:
        var color_action: Dictionary = handlers.changed
        (control as ColorPickerButton).color_changed.connect(func(color: Color) -> void: dispatch(color_action, "#" + color.to_html(false)))
    if control is GMItemGridView:
        if handlers.has("selected"):
            var grid_sel: Dictionary = handlers.selected
            (control as GMItemGridView).selected.connect(func(uid: String) -> void: dispatch(grid_sel, uid))
        if handlers.has("moved"):
            var grid_move: Dictionary = handlers.moved
            (control as GMItemGridView).moved.connect(func(payload: String) -> void: dispatch(grid_move, payload))
    if handlers.has("selected") and control is ItemList:
        var sel_action: Dictionary = handlers.selected
        (control as ItemList).item_selected.connect(func(index: int) -> void:
            var list := control as ItemList
            dispatch(sel_action, str(list.get_item_metadata(index))))

func _refresh_entry(entry: Dictionary, force: bool) -> void:
    for binding in entry.bindings:
        if not is_instance_valid(binding.control):
            continue
        if binding.kind == "visible":
            var shown := _condition(binding.cond)
            if force or shown != binding.last:
                (binding.control as Control).visible = shown
                binding["last"] = shown
        else:
            var values := {}
            for key in binding.bind:
                values[key] = get_value(str(binding.bind[key]))
            if force or values != binding.last:
                _apply_bind(binding.control, str(binding.type), values)
                binding["last"] = values

func _apply_bind(control: Control, type: String, values: Dictionary) -> void:
    match type:
        "label":
            (control as Label).text = text_for(str(control.get_meta("gm_text_key", "")), values)
        "progress":
            var bar := control as ProgressBar
            bar.max_value = maxf(1.0, float(values.get("max", 1)))
            bar.value = clampf(float(values.get("value", 0)), 0.0, bar.max_value)
        "color_picker":
            var hex := str(values.get("color", ""))
            if Color.html_is_valid(hex):
                (control as ColorPickerButton).color = Color.html(hex)  # setting the color sends no signal
        "item_grid":
            (control as GMItemGridView).set_data(values.get("grid", {}) if values.get("grid") is Dictionary else {})
        "item_list":
            var list := control as ItemList
            var kept := str(list.get_item_metadata(list.get_selected_items()[0])) if list.get_selected_items().size() > 0 else ""
            list.clear()
            var items: Array = values.get("items", []) if values.get("items") is Array else []
            for item in items:
                var index := list.add_item(str((item as Dictionary).get("text", "")))
                list.set_item_metadata(index, str((item as Dictionary).get("id", "")))
                var color := str((item as Dictionary).get("color", ""))
                if Color.html_is_valid(color):
                    list.set_item_custom_fg_color(index, Color.html(color))
                if not kept.is_empty() and str(item.get("id", "")) == kept:
                    list.select(index)  # a refresh keeps the selection; select() sends no signal
            if list.item_count > 0 and not list.get_selected_items().size() > 0:
                list.deselect_all()

func _condition(cond: Dictionary) -> bool:
    var value: Variant = get_value(str(cond.path))
    var target: Variant = cond.get("value")
    match str(cond.op):
        "truthy": return bool(value)
        "eq": return value == target
        "ne": return value != target
        "gt": return float(value) > float(target)
        "lt": return float(value) < float(target)
        "ge": return float(value) >= float(target)
        "le": return float(value) <= float(target)
    return false

# ------------------------------------------------------------------------ assets

func _load_assets(manifest: Dictionary) -> Dictionary:
    ## A texture loads only if its record is approved and the bytes match the pinned hash.
    var out := {}
    for asset in manifest.get("assets", []):
        var id := str(asset.id)
        var reason := _asset_problem(asset)
        if reason.is_empty():
            var tex := _texture_for(asset)
            if tex != null:
                out[id] = tex
                continue
            reason = "could not decode"
        asset_refused.emit(id, reason)
    return out

func _asset_problem(asset: Dictionary) -> String:
    var record := _read_json("%s/assets/%s.json" % [UI_ROOT, str(asset.id)])
    if record.is_empty():
        return "no asset record"
    if str(record.get("status", "")) != "approved":
        return "status is %s" % str(record.get("status", "unknown"))
    if str(record.get("sha256", "")) != str(asset.sha256):
        return "manifest hash differs from approved hash"
    var bytes := FileAccess.get_file_as_bytes("res://%s" % str(asset.file))
    if bytes.is_empty() or FileUtil.sha256_hex(bytes) != str(asset.sha256):
        return "file does not match approved hash"
    return ""

## An approved asset's image by id (item art, for one): the record must be approved, of this kind, and the
## file must match its pinned hash. null otherwise, with asset_refused sent once per id.
func approved_image(asset_id: String, kind := "item_art") -> Image:
    if _images.has(asset_id):
        return _images[asset_id]
    var record := _read_json("%s/assets/%s.json" % [UI_ROOT, asset_id]) if not asset_id.contains("/") else {}
    var image: Image = null
    var reason := ""
    if record.is_empty():
        reason = "no asset record"
    elif str(record.get("status", "")) != "approved" or str(record.get("kind", "")) != kind:
        reason = "not an approved %s" % kind
    else:
        var bytes := FileAccess.get_file_as_bytes("res://%s" % str(record.file))
        if bytes.is_empty() or FileUtil.sha256_hex(bytes) != str(record.get("sha256", "")):
            reason = "file does not match approved hash"
        else:
            image = Image.new()
            if image.load_png_from_buffer(bytes) != OK:
                image = null
                reason = "could not decode"
    if image == null:
        asset_refused.emit(asset_id, reason)
    _images[asset_id] = image
    return image

func approved_texture(asset_id: String, kind := "item_art") -> Texture2D:
    var key := "img:" + asset_id
    if not _textures.has(key):
        var image := approved_image(asset_id, kind)
        _textures[key] = ImageTexture.create_from_image(image) if image != null else null
    return _textures[key]

func _texture_for(asset: Dictionary) -> Texture2D:
    var key := "%s@%s" % [str(asset.id), str(asset.sha256)]
    if _textures.has(key):
        return _textures[key]
    var bytes := FileAccess.get_file_as_bytes("res://%s" % str(asset.file))
    var image := Image.new()
    var err := ERR_FILE_UNRECOGNIZED
    match str(asset.format):
        "png": err = image.load_png_from_buffer(bytes)
        "webp": err = image.load_webp_from_buffer(bytes)
        "jpg": err = image.load_jpg_from_buffer(bytes)
    if err != OK:
        return null
    var tex := ImageTexture.create_from_image(image)
    _textures[key] = tex
    return tex

func _read_json(path: String) -> Dictionary:
    if not FileAccess.file_exists(path):
        return {}
    var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(path))
    return parsed if parsed is Dictionary else {}
