extends CanvasLayer
## Hardware probe for Steam Input. Run it windowed, launched through Steam, with a controller.
##   Space/F: rumble   M: toggle menu action set   B: binding panel   Y: flip stick Y   Q: quit
## It prints the same report to the console every second. Paste that report back if anything is off.

var _label := Label.new()
var _accum := 0.0
var _menu := false

func _ready() -> void:
    _label.position = Vector2(16, 16)
    _label.add_theme_font_size_override("font_size", 16)
    add_child(_label)
    if DisplayServer.get_name() == "headless":
        print(_report())
        get_tree().quit()

func _unhandled_key_input(event: InputEvent) -> void:
    if not event.is_pressed() or event.is_echo():
        return
    match (event as InputEventKey).keycode:
        KEY_SPACE, KEY_F: GMInput.rumble(0.6, 0.6, 0.4)
        KEY_M:
            _menu = not _menu
            if _menu:
                GMInput.push_menu()
            else:
                GMInput.pop_menu()
        KEY_B: GMInput.show_binding_panel()
        KEY_Y: GMInput.steam_y_up = not GMInput.steam_y_up
        KEY_Q: get_tree().quit()

func _process(delta: float) -> void:
    _label.text = _report()
    _accum += delta
    if _accum >= 1.0:
        _accum = 0.0
        print(_report())

func _report() -> String:
    var lines: Array[String] = []
    lines.append("backend=%s  set=%s  controllers=%d  device=%s  sc2026=%s" % [
        GMInput.backend, GMInput.current_action_set(), GMInput.controller_count(),
        GMInput.device_type_name(), GMInput.is_steam_controller_2026()])
    lines.append("steam_y_up=%s  Engine.has_singleton(Steam)=%s  missing_methods=%s" % [
        GMInput.steam_y_up, Engine.has_singleton("Steam"), GMInput.missing_methods()])
    lines.append("godot joypads=%s" % [Input.get_connected_joypads()])
    var v := Input.get_vector("move_left", "move_right", "move_up", "move_down")
    lines.append("move=(%.2f, %.2f)" % [v.x, v.y])
    for action in ["attack", "interact", "save_game", "load_game", "open_menu", "ui_accept", "ui_cancel"]:
        lines.append("%-10s %s  glyph=%s" % [action, "DOWN" if Input.is_action_pressed(action) else "up", GMInput.glyph_path(action)])
    return "\n".join(lines)
