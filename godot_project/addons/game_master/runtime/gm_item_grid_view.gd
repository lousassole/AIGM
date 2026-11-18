extends Control
class_name GMItemGridView
## One inventory grid on screen (UI primitive `item_grid`, docs/INVENTORY.md): items drawn from their art at
## their angle. Mouse: click picks an item up (and selects it), click again drops it; the wheel turns a held
## item 15 degrees (Shift: 1 degree); right click puts it back. Keyboard and pad: the arrows move a cursor,
## accept picks up and drops, rotate_item_left and rotate_item_right turn, cancel puts it back.
## A held item may drop into another grid view on the same screen (pack to chest, chest to pack).
## The view only proposes: `moved` carries {uid, from, to, x, y, a} as JSON, and the game decides.

signal selected(uid: String)
signal moved(payload: String)

static var held := {}   # {uid, from, item, angle, view}: one held item across every view on screen

var data: Dictionary = {}     # {ref, width, height, module, items, selected?}
var cell_size := 0            # screen pixels per cell; 0: ui.item_grid.cell_size
var cursor := Vector2i.ZERO
var selected_uid := ""
var _hover := Vector2i(-1, -1)

func _init() -> void:
    focus_mode = Control.FOCUS_ALL
    mouse_filter = Control.MOUSE_FILTER_STOP
    clip_contents = true

func set_data(value: Dictionary) -> void:
    if cell_size <= 0:
        cell_size = GMTuning.integer("ui.item_grid.cell_size")
    data = value
    if value.has("selected"):
        selected_uid = str(value.selected)
    custom_minimum_size = Vector2(int(data.get("width", 0)) * cell_size + 1, int(data.get("height", 0)) * cell_size + 1)
    queue_redraw()

func _module() -> Dictionary:
    return GMRules.module("inventory", str(data.get("module", "")))

func _items() -> Array:
    return data.get("items", []) if data.get("items") is Array else []

func _grid_id() -> String:
    return str(data.get("ref", "|pack")).get_slice("|", 1)

func item_at(cell: Vector2i) -> Dictionary:
    var occ := GMGrid.occupancy(_items(), _grid_id(), _module())
    if not occ.has(cell):
        return {}
    for it in _items():
        if str(it.get("uid", "")) == str(occ[cell]):
            return it
    return {}

func _anchor(cell: Vector2i) -> Vector2i:
    var sh := GMGrid.shape(held.item, _module(), int(held.angle))
    return cell - Vector2i(int(sh.size.x) / 2, int(sh.size.y) / 2)

func _held_fits(cell: Vector2i) -> bool:
    var sh := GMGrid.shape(held.item, _module(), int(held.angle))
    var at := _anchor(cell)
    var ignore := str(held.uid) if str(held.from) == str(data.get("ref", "")) else ""
    return GMGrid.fits(GMGrid.occupancy(_items(), _grid_id(), _module(), ignore), Vector2i(int(data.width), int(data.height)), sh, at.x, at.y)

## Pick up or drop at a cell (a click, or accept on the cursor).
func act_at(cell: Vector2i) -> void:
    if held.is_empty():
        var it := item_at(cell)
        if it.is_empty():
            return
        held = {"uid": str(it.uid), "from": str(data.get("ref", "")), "item": it, "angle": int((it.grid as Dictionary).get("a", 0)), "view": self}
        selected_uid = str(it.uid)
        selected.emit(selected_uid)
    else:
        var at := _anchor(cell)
        var payload := {"uid": str(held.uid), "from": str(held.from), "to": str(data.get("ref", "")), "x": at.x, "y": at.y, "a": int(held.angle)}
        var source: Variant = held.get("view")
        held = {}
        moved.emit(JSON.stringify(payload))
        if is_instance_valid(source) and source != self:
            (source as Control).queue_redraw()
    queue_redraw()

func turn(by: int) -> void:
    if held.is_empty():
        return
    match str((_module().get("grid", {}) as Dictionary).get("rotation", "free")):
        "none":
            return
        "right_angles":
            by = signi(by) * 90
    held["angle"] = GMGrid.allowed_angle(_module(), int(held.angle) + by)
    queue_redraw()

func cancel() -> void:
    var source: Variant = held.get("view")
    held = {}
    if is_instance_valid(source):
        (source as Control).queue_redraw()
    queue_redraw()

func _gui_input(event: InputEvent) -> void:
    if event is InputEventMouseMotion:
        _hover = Vector2i(floori(event.position.x / cell_size), floori(event.position.y / cell_size))
        if not held.is_empty():
            queue_redraw()
    elif event is InputEventMouseButton and event.pressed:
        var cell := Vector2i(floori(event.position.x / cell_size), floori(event.position.y / cell_size))
        match event.button_index:
            MOUSE_BUTTON_LEFT:
                grab_focus()
                act_at(cell)
            MOUSE_BUTTON_RIGHT:
                cancel()
            MOUSE_BUTTON_WHEEL_UP:
                turn(-(GMTuning.integer("ui.item_grid.fine_step") if event.shift_pressed else GMTuning.integer("ui.item_grid.turn_step")))
            MOUSE_BUTTON_WHEEL_DOWN:
                turn(GMTuning.integer("ui.item_grid.fine_step") if event.shift_pressed else GMTuning.integer("ui.item_grid.turn_step"))
        accept_event()
    else:
        var moves := {"ui_left": Vector2i.LEFT, "ui_right": Vector2i.RIGHT, "ui_up": Vector2i.UP, "ui_down": Vector2i.DOWN}
        for action in moves:
            if event.is_action_pressed(action, true):
                cursor = (cursor + moves[action]).clamp(Vector2i.ZERO, Vector2i(int(data.get("width", 1)) - 1, int(data.get("height", 1)) - 1))
                _hover = cursor
                queue_redraw()
                accept_event()
                return
        if event.is_action_pressed("ui_accept"):
            act_at(cursor)
            accept_event()
        elif event.is_action_pressed("rotate_item_left"):
            turn(-GMTuning.integer("ui.item_grid.turn_step"))
            accept_event()
        elif event.is_action_pressed("rotate_item_right"):
            turn(GMTuning.integer("ui.item_grid.turn_step"))
            accept_event()
        elif event.is_action_pressed("ui_cancel") and not held.is_empty():
            cancel()
            accept_event()

func _notification(what: int) -> void:
    if what == NOTIFICATION_MOUSE_EXIT:
        _hover = Vector2i(-1, -1)
        queue_redraw()

func _draw() -> void:
    var w := int(data.get("width", 0))
    var h := int(data.get("height", 0))
    if w <= 0 or h <= 0:
        return
    draw_rect(Rect2(0, 0, w * cell_size, h * cell_size), GMTuning.color("ui.item_grid.background"))
    var every := maxi(1, GMTuning.integer("ui.item_grid.major_every"))  # fine cells faint; stronger lines mark the classic square
    var major := GMTuning.color("ui.item_grid.line_major")
    var minor := GMTuning.color("ui.item_grid.line_minor")
    for x in w + 1:
        draw_line(Vector2(x * cell_size, 0), Vector2(x * cell_size, h * cell_size), major if x % every == 0 else minor)
    for y in h + 1:
        draw_line(Vector2(0, y * cell_size), Vector2(w * cell_size, y * cell_size), major if y % every == 0 else minor)
    var module := _module()
    var cell_px := float((module.get("grid", {}) as Dictionary).get("cell_px", 8))
    for it in _items():
        if not (it.get("grid") is Dictionary) or str(it.grid.get("in", "")) != _grid_id():
            continue
        var lifted: bool = not held.is_empty() and str(held.uid) == str(it.uid) and str(held.from) == str(data.get("ref", ""))
        _draw_item(it, Vector2i(int(it.grid.x), int(it.grid.y)), int(it.grid.get("a", 0)), cell_px, Color(1, 1, 1, GMTuning.number("ui.item_grid.lifted_alpha") if lifted else 1.0), module)
        if str(it.uid) == selected_uid and not lifted:
            _outline(GMGrid.shape(it, module, int(it.grid.get("a", 0))), Vector2i(int(it.grid.x), int(it.grid.y)), Color(str(it.get("color", "#ffffff"))) if Color.html_is_valid(str(it.get("color", ""))) else Color.WHITE)
    var at := _hover if _hover.x >= 0 else cursor
    if not held.is_empty() and at.x >= 0:
        var ok := _held_fits(at)
        var sh := GMGrid.shape(held.item, module, int(held.angle))
        var origin := _anchor(at)
        for c in sh.cells:
            var r := Rect2(Vector2(origin + (c as Vector2i)) * cell_size, Vector2(cell_size, cell_size))
            draw_rect(r, GMTuning.color("ui.item_grid.fits") if ok else GMTuning.color("ui.item_grid.blocked"))
        _draw_item(held.item, origin, int(held.angle), cell_px, Color(1, 1, 1, GMTuning.number("ui.item_grid.held_alpha")), module)
    if has_focus():
        draw_rect(Rect2(Vector2(cursor) * cell_size, Vector2(cell_size, cell_size)), GMTuning.color("ui.item_grid.cursor"), false, 1.0)

func _draw_item(it: Dictionary, origin: Vector2i, angle: int, cell_px: float, tint: Color, module: Dictionary) -> void:
    var sh := GMGrid.shape(it, module, angle)
    var scale := cell_size / cell_px
    var ui := get_node_or_null("/root/GMUI")
    var tex: Texture2D = ui.call("approved_texture", str(it.get("art", ""))) if ui != null and not str(it.get("art", "")).is_empty() else null
    if bool(it.get("broken", false)):
        tint = tint * GMTuning.color("ui.item_grid.broken_tint")
    if tex == null:
        for c in sh.cells:
            var fill := GMTuning.color("ui.item_grid.empty_item")
            fill.a = tint.a
            draw_rect(Rect2(Vector2(origin + (c as Vector2i)) * cell_size, Vector2(cell_size, cell_size)).grow(-0.5), fill)
        return
    var center := Vector2(origin) * cell_size + (sh.center as Vector2) * scale
    draw_set_transform(center, deg_to_rad(angle), Vector2(scale, scale))
    draw_texture(tex, -tex.get_size() / 2.0, tint)
    draw_set_transform(Vector2.ZERO, 0.0, Vector2.ONE)
    if int(it.get("count", 1)) > 1:
        var size := GMTuning.integer("ui.item_grid.count_font_size")
        draw_string(get_theme_default_font(), Vector2(origin) * cell_size + Vector2(1, size), str(int(it.count)), HORIZONTAL_ALIGNMENT_LEFT, -1, size)

func _outline(sh: Dictionary, origin: Vector2i, color: Color) -> void:
    var on := {}
    for c in sh.cells:
        on[origin + (c as Vector2i)] = true
    for c in on:
        var p := Vector2(c) * cell_size
        if not on.has(c + Vector2i.UP):
            draw_line(p, p + Vector2(cell_size, 0), color, 1.0)
        if not on.has(c + Vector2i.DOWN):
            draw_line(p + Vector2(0, cell_size), p + Vector2(cell_size, cell_size), color, 1.0)
        if not on.has(c + Vector2i.LEFT):
            draw_line(p, p + Vector2(0, cell_size), color, 1.0)
        if not on.has(c + Vector2i.RIGHT):
            draw_line(p + Vector2(cell_size, 0), p + Vector2(cell_size, cell_size), color, 1.0)
