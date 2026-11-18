extends Node2D
class_name GMAvatar
## Draws a character from a look: layered parts from the appearance pool, colored by the look's
## channels and scaled by its morphs (height, build, head size). 2D games use it as the body of an
## entity; the character creator uses it as the preview.
##
## Avatar space matches the starter's actors: x right, y down, the head centered at (0, -12), feet
## near y = 19. Height scales around the feet, so a taller character still stands on the ground.

const FEET_Y := 19.0

var spec: Dictionary = {}
var draw_shadow := true
var hurt_time := 0.0

func set_spec(new_spec: Dictionary) -> void:
    spec = new_spec.duplicate(true)
    queue_redraw()

func play_hurt() -> void:
    hurt_time = 0.22
    queue_redraw()

func _process(delta: float) -> void:
    if hurt_time > 0.0:
        hurt_time = maxf(0.0, hurt_time - delta)
        queue_redraw()

func _draw() -> void:
    var pool := get_node_or_null("/root/GMAppearance")
    if pool == null or spec.is_empty():
        return
    var catalog: Dictionary = pool.catalog
    var morphs: Dictionary = spec.get("morphs", {})
    var sx := 1.0
    var sy := 1.0
    var head_scale := 1.0
    for m in catalog.get("morphs", []):
        var value := float(morphs.get(str(m.id), m.get("default", 1.0)))
        match str(m.get("affects", "")):
            "scale_x": sx *= value
            "scale_y": sy *= value
            "head_scale": head_scale *= value
    var pivot_raw: Array = catalog.get("head_pivot", [0, -12])
    var pivot := Vector2(float(pivot_raw[0]), float(pivot_raw[1]))
    var pivot_now := Vector2(pivot.x * sx, FEET_Y + (pivot.y - FEET_Y) * sy)
    if draw_shadow:
        draw_circle(Vector2(0, 12), 10.0 * sx, Color(0, 0, 0, 0.28))
    var tint := Color(1.0, 0.55, 0.5) if hurt_time > 0.0 else Color.WHITE
    for slot in catalog.get("slots", []):
        var part_id := str(spec.get("parts", {}).get(str(slot.id), ""))
        var part: Variant = catalog.get("parts", {}).get(part_id)
        if part_id.is_empty() or not (part is Dictionary) or str(part.get("status", "approved")) != "approved":
            continue
        var head := str(slot.get("group", "body")) == "head"
        # A point in avatar space, after the morphs.
        var place := func(p: Vector2) -> Vector2:
            if head:
                return pivot_now + (p - pivot) * head_scale
            return Vector2(p.x * sx, FEET_Y + (p.y - FEET_Y) * sy)
        var size := head_scale if head else (sx + sy) * 0.5
        for op in part.get("draw", []):
            if op is Dictionary:
                _draw_op(op, place, size, tint, pool)

func _draw_op(op: Dictionary, place: Callable, size: float, tint: Color, pool: Node) -> void:
    var color := Color.WHITE
    if op.has("channel"):
        color = pool.color_of(str(op.channel), spec.get("colors", {}).get(str(op.channel), ""))
    elif op.has("color"):
        color = Color.from_string(str(op.color), Color.WHITE)
    var shade := float(op.get("shade", 1.0))
    color = Color(clampf(color.r * shade, 0, 1), clampf(color.g * shade, 0, 1), clampf(color.b * shade, 0, 1), float(op.get("alpha", 1.0))) * tint
    if op.has("texture"):
        var tex: Texture2D = pool.texture_for(str(op.texture))
        var r: Array = op.get("rect", [])
        if tex != null and r.size() == 4:
            var a: Vector2 = place.call(Vector2(float(r[0]), float(r[1])))
            var b: Vector2 = place.call(Vector2(float(r[0]) + float(r[2]), float(r[1]) + float(r[3])))
            draw_texture_rect(tex, Rect2(a, b - a), false, color if op.has("channel") or op.has("color") else tint)
        return
    match str(op.get("shape", "")):
        "circle":
            draw_circle(place.call(_v(op.get("at"))), float(op.get("r", 1.0)) * size, color)
        "rect":
            var r: Array = op.get("rect", [0, 0, 0, 0])
            var x := float(r[0])
            var y := float(r[1])
            var w := float(r[2])
            var h := float(r[3])
            draw_colored_polygon(PackedVector2Array([place.call(Vector2(x, y)), place.call(Vector2(x + w, y)), place.call(Vector2(x + w, y + h)), place.call(Vector2(x, y + h))]), color)
        "polygon":
            var points := PackedVector2Array()
            for p in op.get("points", []):
                points.append(place.call(_v(p)))
            if points.size() >= 3:
                draw_colored_polygon(points, color)
        "line":
            draw_line(place.call(_v(op.get("from"))), place.call(_v(op.get("to"))), color, float(op.get("width", 1.0)) * size)
        "arc":
            draw_arc(place.call(_v(op.get("at"))), float(op.get("r", 1.0)) * size, deg_to_rad(float(op.get("from", 0))), deg_to_rad(float(op.get("to", 360))), 24, color, float(op.get("width", 1.0)) * size)

static func _v(value: Variant) -> Vector2:
    return Vector2(float(value[0]), float(value[1])) if value is Array and value.size() == 2 else Vector2.ZERO
