extends RefCounted
class_name GMPathfinder
## Grid pathfinding for NPC movement when a scene has no navigation regions.
## Obstacles are rectangles in world coordinates: registered with add_obstacle, or taken from nodes
## in the "gm_obstacle" group that carry a "gm_obstacle_rect" meta (Rect2, world coordinates).
## Paths avoid obstacles grown by `clearance`, and corners that add nothing are dropped.

var bounds := Rect2(0, 0, 1280, 720)
var cell := 0.0        # pathfinder.cell, set when made
var clearance := 0.0   # pathfinder.clearance, set when made

func _init() -> void:
    cell = GMTuning.number("pathfinder.cell")
    clearance = GMTuning.number("pathfinder.clearance")
var _grid := AStarGrid2D.new()
var _obstacles: Array[Rect2] = []
var _dirty := true

func set_bounds(rect: Rect2) -> void:
    bounds = rect
    _dirty = true

func add_obstacle(rect: Rect2) -> void:
    _obstacles.append(rect)
    _dirty = true

func remove_obstacle(rect: Rect2) -> void:
    _obstacles.erase(rect)
    _dirty = true

func clear_obstacles() -> void:
    _obstacles.clear()
    _dirty = true

func mark_dirty() -> void:
    _dirty = true

func _build(tree: SceneTree) -> void:
    var size := Vector2i(ceili(bounds.size.x / cell), ceili(bounds.size.y / cell))
    _grid = AStarGrid2D.new()
    _grid.region = Rect2i(Vector2i.ZERO, size)
    _grid.cell_size = Vector2(cell, cell)
    _grid.offset = bounds.position + Vector2(cell, cell) * 0.5
    _grid.diagonal_mode = AStarGrid2D.DIAGONAL_MODE_ONLY_IF_NO_OBSTACLES
    _grid.update()
    var rects: Array[Rect2] = _obstacles.duplicate()
    if tree != null:
        for node in tree.get_nodes_in_group("gm_obstacle"):
            var r: Variant = node.get_meta("gm_obstacle_rect", null)
            if r is Rect2:
                rects.append(r)
    for rect in rects:
        var grown: Rect2 = rect.grow(clearance)
        var c0 := _cell_of(grown.position)
        var c1 := _cell_of(grown.end)
        for x in range(c0.x, c1.x + 1):
            for y in range(c0.y, c1.y + 1):
                _grid.set_point_solid(Vector2i(x, y), true)
    _dirty = false

func _cell_of(p: Vector2) -> Vector2i:
    var c := Vector2i(floori((p.x - bounds.position.x) / cell), floori((p.y - bounds.position.y) / cell))
    return c.clamp(Vector2i.ZERO, _grid.region.size - Vector2i.ONE)

func _center(c: Vector2i) -> Vector2:
    return bounds.position + (Vector2(c) + Vector2(0.5, 0.5)) * cell

func is_walkable(p: Vector2, tree: SceneTree = null) -> bool:
    if _dirty:
        _build(tree)
    return bounds.has_point(p) and not _grid.is_point_solid(_cell_of(p))

func _nearest_open(c: Vector2i) -> Vector2i:
    if not _grid.is_point_solid(c):
        return c
    for radius in range(1, GMTuning.integer("pathfinder.search_rings")):
        for dx in range(-radius, radius + 1):
            for dy in [-radius, radius]:
                var a := c + Vector2i(dx, dy)
                if _grid.is_in_boundsv(a) and not _grid.is_point_solid(a):
                    return a
                var b := c + Vector2i(dy, dx)
                if _grid.is_in_boundsv(b) and not _grid.is_point_solid(b):
                    return b
    return c

## Nearest walkable point to p (p itself when it is open).
func nearest_walkable(p: Vector2, tree: SceneTree = null) -> Vector2:
    if _dirty:
        _build(tree)
    var c := _cell_of(p)
    return p if bounds.has_point(p) and not _grid.is_point_solid(c) else _center(_nearest_open(c))

## Waypoints from `from` to `to`, excluding the start. Empty when no path exists.
func find_path(from: Vector2, to: Vector2, tree: SceneTree = null) -> PackedVector2Array:
    if _dirty:
        _build(tree)
    var start := _nearest_open(_cell_of(from))
    var goal_cell := _cell_of(to)
    var goal_open := bounds.has_point(to) and not _grid.is_point_solid(goal_cell)
    var goal := _nearest_open(goal_cell)
    if _grid.is_point_solid(start) or _grid.is_point_solid(goal):
        return PackedVector2Array()
    var cells := _grid.get_id_path(start, goal)
    if cells.is_empty():
        return PackedVector2Array()
    var points := PackedVector2Array()
    for i in range(1, cells.size()):
        points.append(_center(cells[i]))
    if goal_open:
        if points.is_empty():
            points.append(to)
        else:
            points[points.size() - 1] = to
    return _simplify(from, points)

## Drop waypoints that a straight walk already passes through (same direction as the previous step).
func _simplify(from: Vector2, points: PackedVector2Array) -> PackedVector2Array:
    if points.size() < 3:
        return points
    var out := PackedVector2Array()
    var prev := from
    for i in points.size() - 1:
        var a := (points[i] - prev).normalized()
        var b := (points[i + 1] - points[i]).normalized()
        if a.distance_to(b) > 0.01:
            out.append(points[i])
        prev = points[i]
    out.append(points[points.size() - 1])
    return out
