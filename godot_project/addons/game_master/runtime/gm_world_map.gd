extends Control
class_name GMWorldMap
## The world map: one square per visited surface region around the player, colored by its ground, with
## sea, coasts, rivers, roads, settlements (named), landmarks, and stairs. Unvisited regions stay dark.
## Yellow rings mark where active quests point.
## Data comes from GMRegions.map_data(radius).


var radius := 0   # regions shown each way; 0: ui.world_map.radius
var data := {}

func _shown() -> int:
    return radius if radius > 0 else GMTuning.integer("ui.world_map.radius")

func refresh() -> void:
    var regions := get_node_or_null("/root/GMRegions")
    data = regions.map_data(_shown()) if regions != null else {}
    queue_redraw()

func _draw() -> void:
    draw_rect(Rect2(Vector2.ZERO, size), GMTuning.color("ui.world_map.unknown"))
    if data.is_empty():
        return
    var shown := _shown()
    var span := shown * 2 + 1
    var side := floorf(minf(size.x, size.y) / span)
    var here := Vector2i(int(data.here[0]), int(data.here[1]))
    var offset := (size - Vector2(side, side) * span) * 0.5
    var at := func(x: int, y: int) -> Vector2: return offset + Vector2(x - here.x + shown, y - here.y + shown) * side
    var font := get_theme_default_font()
    var labels: Array = []
    for cell in data.cells:
        var p: Vector2 = at.call(int(cell.x), int(cell.y))
        var mid := p + Vector2(side, side) * 0.5
        var sea := str(cell.kind) == "sea"
        draw_rect(Rect2(p, Vector2(side, side)), GMTuning.color("ui.world_map.water") if sea else Color.from_string(str(cell.ground), GMTuning.color("ui.world_map.ground")))
        if sea:
            continue
        if str(cell.kind) == "dungeon":
            draw_rect(Rect2(p + Vector2(side, side) * 0.2, Vector2(side, side) * 0.6), GMTuning.color("ui.world_map.dungeon"))
        for d in cell.coast:
            var edge := {"n": Rect2(p, Vector2(side, side * 0.18)), "s": Rect2(p + Vector2(0, side * 0.82), Vector2(side, side * 0.18)),
                "w": Rect2(p, Vector2(side * 0.18, side)), "e": Rect2(p + Vector2(side * 0.82, 0), Vector2(side * 0.18, side))}[d] as Rect2
            draw_rect(edge, GMTuning.color("ui.world_map.water"))
        var ends := {"n": Vector2(0, -0.5), "s": Vector2(0, 0.5), "w": Vector2(-0.5, 0), "e": Vector2(0.5, 0)}
        for d in cell.rivers:
            draw_line(mid + Vector2(side, side) * 0.08, mid + Vector2(side, side) * 0.08 + ends[d] * side, GMTuning.color("ui.world_map.water"), maxf(2.0, side * 0.12))
        for d in cell.roads:
            draw_line(mid, mid + ends[d] * side, GMTuning.color("ui.world_map.road"), maxf(1.5, side * 0.1))
        if bool(cell.settlement):
            draw_rect(Rect2(mid - Vector2(side, side) * 0.18, Vector2(side, side) * 0.36), GMTuning.color("ui.world_map.town"))
            labels.append([mid, str(cell.place)])
        elif not str(cell.landmark).is_empty():
            draw_circle(mid + Vector2(-side, -side) * 0.2, maxf(2.0, side * 0.1), GMTuning.color("ui.world_map.landmark"))
        if bool(cell.stairs):
            draw_rect(Rect2(mid + Vector2(side * 0.12, side * 0.12), Vector2(side, side) * 0.18), GMTuning.color("ui.world_map.stairs"))
    for target in data.get("targets", []):  # quest targets, visited or not
        var tp: Vector2 = at.call(int(target.x), int(target.y)) + Vector2(side, side) * 0.5
        if Rect2(Vector2.ZERO, size).has_point(tp):
            draw_arc(tp, maxf(4.0, side * 0.42), 0, TAU, 20, GMTuning.color("ui.world_map.target"), 2.0)
    var me: Vector2 = at.call(here.x, here.y) + Vector2(side, side) * 0.5
    draw_circle(me, maxf(3.0, side * 0.16), GMTuning.color("ui.world_map.player"))
    draw_arc(me, maxf(3.0, side * 0.16), 0, TAU, 16, GMTuning.color("ui.world_map.player_outline"), 1.5)
    for item in labels:  # names last, so roads and rivers never cover them
        if font != null and not str(item[1]).is_empty():
            var text_size := font.get_string_size(str(item[1]), HORIZONTAL_ALIGNMENT_LEFT, -1, GMTuning.integer("ui.world_map.label_size"))
            draw_string(font, item[0] + Vector2(-text_size.x * 0.5, -side * 0.26), str(item[1]), HORIZONTAL_ALIGNMENT_LEFT, -1, GMTuning.integer("ui.world_map.label_size"), GMTuning.color("ui.world_map.label_color"))
