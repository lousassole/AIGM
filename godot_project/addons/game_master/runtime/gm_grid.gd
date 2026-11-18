extends RefCounted
class_name GMGrid
## Item shapes on an inventory grid (docs/INVENTORY.md). An item's shape is its art's alpha channel: each
## pixel at or above inventory.alpha_threshold marks the cells its corners fall in, after turning the art about its
## center and anchoring the turned art's bounding box on the cell grid. mcp_server/inventory.py computes
## the same unturned shapes; tests/fixtures/item_shapes.json checks them. Items without approved art take
## the module's default_cells rectangle. Shapes are cached per art, cell size, and angle.

static var _pixels := {}   # art id -> {w, h, px: PackedInt32Array of x, y pairs}
static var _shapes := {}   # "art|cell|angle" -> shape

## The angle the module allows nearest to `angle`: any whole degree, right angles, or none.
static func allowed_angle(module: Dictionary, angle: float) -> int:
    var a := posmod(int(round(angle)), 360)
    match str((module.get("grid", {}) as Dictionary).get("rotation", "free")):
        "none":
            return 0
        "right_angles":
            return posmod(int(round(a / 90.0)) * 90, 360)
    return a

## Angles tried when an item is put away without a place: unturned, then the right angles.
static func auto_angles(module: Dictionary) -> Array:
    return [0] if str((module.get("grid", {}) as Dictionary).get("rotation", "free")) == "none" else GMTuning.ints("inventory.auto_angles")

static func _art_pixels(art: String) -> Dictionary:
    if _pixels.has(art):
        return _pixels[art]
    var out := {}
    var ui: Node = (Engine.get_main_loop() as SceneTree).root.get_node_or_null("GMUI") if Engine.get_main_loop() is SceneTree else null
    var image: Image = ui.call("approved_image", art) if ui != null and not art.is_empty() else null
    if image != null:
        var px := PackedInt32Array()
        var threshold := GMTuning.integer("inventory.alpha_threshold")
        for y in image.get_height():
            for x in image.get_width():
                if image.get_pixel(x, y).a8 >= threshold:
                    px.append(x)
                    px.append(y)
        out = {"w": image.get_width(), "h": image.get_height(), "px": px}
    _pixels[art] = out
    return out

## {cells: Array of Vector2i, size: Vector2i, center: Vector2 (the art's center from the shape's origin,
## in art pixels), angle}. The item's art or, without one, the default rectangle.
static func shape(item: Dictionary, module: Dictionary, angle: int) -> Dictionary:
    var grid: Dictionary = module.get("grid", {})
    var cell := maxi(1, int(grid.get("cell_px", 8)))
    var art := str(item.get("art", ""))
    var data := _art_pixels(art) if not art.is_empty() else {}
    var key := "%s|%d|%d" % [art if not data.is_empty() else "rect%s" % str(grid.get("default_cells", GMTuning.ints("inventory.default_cells"))), cell, angle]
    if _shapes.has(key):
        return _shapes[key]
    if data.is_empty():
        var d: Array = grid.get("default_cells", GMTuning.ints("inventory.default_cells"))
        var px := PackedInt32Array()
        for y in int(d[1]) * cell:
            for x in int(d[0]) * cell:
                px.append(x)
                px.append(y)
        data = {"w": int(d[0]) * cell, "h": int(d[1]) * cell, "px": px}
    var out := raster(int(data.w), int(data.h), data.px, cell, angle)
    _shapes[key] = out
    return out

static func raster(w: int, h: int, px: PackedInt32Array, cell: int, angle: int) -> Dictionary:
    var c := cos(deg_to_rad(angle))
    var s := sin(deg_to_rad(angle))
    var exact := {0: Vector2(1, 0), 90: Vector2(0, 1), 180: Vector2(-1, 0), 270: Vector2(0, -1)}
    if exact.has(posmod(angle, 360)):  # exact at right angles, so straight items tile cleanly
        c = exact[posmod(angle, 360)].x
        s = exact[posmod(angle, 360)].y
    var bw := absf(w * c) + absf(h * s)
    var bh := absf(w * s) + absf(h * c)
    var hit := {}
    var inset := GMTuning.number("inventory.corner_inset")
    var corners := [Vector2(inset, inset), Vector2(1.0 - inset, inset), Vector2(inset, 1.0 - inset), Vector2(1.0 - inset, 1.0 - inset)]
    for i in range(0, px.size(), 2):
        for e in corners:
            var vx: float = px[i] + e.x - w / 2.0
            var vy: float = px[i + 1] + e.y - h / 2.0
            hit[Vector2i(floori((vx * c - vy * s + bw / 2.0) / cell), floori((vx * s + vy * c + bh / 2.0) / cell))] = true
    if hit.is_empty():
        return {"cells": [Vector2i.ZERO], "size": Vector2i.ONE, "center": Vector2(cell / 2.0, cell / 2.0), "angle": angle}
    var lo := Vector2i(1 << 30, 1 << 30)
    var hi := Vector2i(-(1 << 30), -(1 << 30))
    for k in hit:
        lo = Vector2i(mini(lo.x, k.x), mini(lo.y, k.y))
        hi = Vector2i(maxi(hi.x, k.x), maxi(hi.y, k.y))
    var cells: Array = []
    for k in hit:
        cells.append(k - lo)
    return {"cells": cells, "size": hi - lo + Vector2i.ONE, "center": Vector2(bw / 2.0 - lo.x * cell, bh / 2.0 - lo.y * cell), "angle": angle}

## Rows of "#" and "." for a shape (tests and agent descriptions).
static func rows(shape_data: Dictionary) -> Array:
    var size: Vector2i = shape_data.size
    var on := {}
    for c in shape_data.cells:
        on[c] = true
    var out: Array = []
    for y in size.y:
        var line := ""
        for x in size.x:
            line += "#" if on.has(Vector2i(x, y)) else "."
        out.append(line)
    return out

## Cell -> uid for the items placed in one grid, leaving out `ignore`.
static func occupancy(items: Array, grid_id: String, module: Dictionary, ignore := "") -> Dictionary:
    var occ := {}
    for item in items:
        if not (item is Dictionary) or not (item.get("grid") is Dictionary) or str(item.grid.get("in", "")) != grid_id or str(item.get("uid", "")) == ignore:
            continue
        var sh := shape(item, module, int(item.grid.get("a", 0)))
        var at := Vector2i(int(item.grid.get("x", 0)), int(item.grid.get("y", 0)))
        for c in sh.cells:
            occ[at + (c as Vector2i)] = str(item.get("uid", ""))
    return occ

static func fits(occ: Dictionary, size: Vector2i, shape_data: Dictionary, x: int, y: int) -> bool:
    if x < 0 or y < 0 or x + int(shape_data.size.x) > size.x or y + int(shape_data.size.y) > size.y:
        return false
    for c in shape_data.cells:
        if occ.has(Vector2i(x, y) + (c as Vector2i)):
            return false
    return true

## The first place an item fits, top row first: {x, y, a}, or {}.
static func find_spot(occ: Dictionary, size: Vector2i, item: Dictionary, module: Dictionary) -> Dictionary:
    for a in auto_angles(module):
        var sh := shape(item, module, a)
        for y in range(0, size.y - int(sh.size.y) + 1):
            for x in range(0, size.x - int(sh.size.x) + 1):
                if fits(occ, size, sh, x, y):
                    return {"x": x, "y": y, "a": a}
    return {}

## Forget cached art and shapes (after new art is approved).
static func clear_cache() -> void:
    _pixels.clear()
    _shapes.clear()
