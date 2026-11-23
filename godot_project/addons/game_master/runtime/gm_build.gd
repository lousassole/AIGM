extends Node
## GMBuild: building on the region grid (docs/BUILDING.md). A sheet system's `construction` rules module lists
## pieces. Building one is a timed action (GMWork, action "build:<piece>", target "cell:<x>,<y>,<facing>"):
## materials, tool functions, skill, and time come from the piece. A built piece is a world object (GMRegions)
## with hit points; blocking pieces stop bodies and paths, doors become doors (open, lock, barricade), crates
## hold items, beds and fires help rest, workbenches and enchanting tables serve as stations.
## G opens the build list; choosing a piece starts build mode: a ghost follows the mouse, green where the piece
## fits and red (with the reason) where it does not; X turns it; the left button builds; the right button or
## Escape leaves build mode.

const FACINGS := ["n", "e", "s", "w"]

var choice := ""      # piece selected on the build screen
var building := ""    # piece in build mode, or ""
var facing := "n"
var message := ""
var _ghost: ColorRect

func _ready() -> void:
    var ui := get_node_or_null("/root/GMUI")
    if ui == null:
        return
    ui.register_getter("build.pieces", func() -> Variant: return piece_rows())
    ui.register_getter("build.detail", func() -> Variant: return detail_text())
    ui.register_action("build_choose", func(_args: Dictionary, sel: String) -> bool:
        choice = sel
        return true)
    ui.register_action("build_place", func(_args: Dictionary, _sel: String) -> bool:
        if choice.is_empty():
            message = "Choose a piece."
            return false
        building = choice
        ui.close_screen("build")
        return true)

func player() -> Node:
    var agents := get_node_or_null("/root/GMAgents")
    var p: Variant = agents.get("player") if agents != null else null
    return p if is_instance_valid(p) else null

static func _regions() -> Node:
    return (Engine.get_main_loop() as SceneTree).root.get_node_or_null("GMRegions")

## The construction module of a character's sheet system, or {} (absent or switched off).
static func module_for(node: Node) -> Dictionary:
    var sheet := GMItemDatabase._comp(node, "sheet") as GMSheetComponent if is_instance_valid(node) else null
    var m := GMRules.for_system(sheet.system_id, "construction") if sheet != null else {}
    return m if not m.is_empty() and bool(m.get("enabled", true)) else {}

static func piece_def(node: Node, id: String) -> Dictionary:
    return (module_for(node).get("pieces", {}) as Dictionary).get(id, {})

## Building a piece as a GMWork action.
static func action_for(node: Node, id: String) -> Dictionary:
    var def := piece_def(node, id)
    if def.is_empty():
        return {}
    return {"id": "build:%s" % id, "name": "Build %s" % str(def.get("name", id)).to_lower(), "target": "cell", "build": id,
        "tools": def.get("tools", {}), "consume": def.get("materials", []), "skill": str(def.get("skill", "")),
        "seconds": str(def.get("seconds", "1")), "check": def.get("check") if def.get("check") is Dictionary else null}

## The center a piece snaps to near p: its cells on the world cell grid.
static func snap(node: Node, id: String, p: Vector2, turn := "n") -> Vector2:
    var regions := _regions()
    var def := piece_def(node, id)
    if regions == null or def.is_empty():
        return p
    var cell := float((regions.get("rules") as Dictionary).get("cell", 32))
    var r: Rect2 = regions.piece_rect(def, p, turn)
    var tl := Vector2(roundf(r.position.x / cell) * cell, roundf(r.position.y / cell) * cell)
    return tl + r.size / 2.0

## Why a piece cannot stand at center (facing) for this character ("" when it can). Snapped centers only.
static func problem(node: Node, id: String, center: Vector2, turn: String) -> String:
    var regions := _regions()
    var def := piece_def(node, id)
    if def.is_empty():
        return "no such piece"
    if not FACINGS.has(turn):
        return "facing is n, e, s, or w"
    if regions == null or not bool(regions.get("active")):
        return "nothing to build on"
    var key: String = regions.key_at(center)
    var loaded: Dictionary = regions.get("_loaded")
    if not loaded.has(key):
        return "too far"
    if node is Node2D and (node as Node2D).global_position.distance_to(center) > GMTuning.number("build.reach"):
        return "too far"
    var r: Rect2 = regions.piece_rect(def, center, turn)
    var inner := r.grow(-1.0)
    var manifest: Dictionary = loaded[key].manifest
    var cell := float(manifest.get("cell", 32))
    var origin := Vector2(float(manifest.origin[0]), float(manifest.origin[1]))
    var rows: Array = manifest.get("grid", [])
    var y := r.position.y + cell / 2.0
    while y < r.end.y:
        var x := r.position.x + cell / 2.0
        while x < r.end.x:
            var c := Vector2i(floori((x - origin.x) / cell), floori((y - origin.y) / cell))
            if regions.key_at(Vector2(x, y)) != key or c.y < 0 or c.y >= rows.size() or c.x < 0 or c.x >= str(rows[c.y]).length() or str(rows[c.y])[c.x] != ".":
                return "the ground is blocked"
            x += cell
        y += cell
    for w in manifest.get("walls", []):
        var wr: Array = w.rect
        if Rect2(float(wr[0]), float(wr[1]), float(wr[2]), float(wr[3])).intersects(inner):
            return "the ground is blocked"
    var floor_layer := str(def.get("layer", "solid")) == "floor"
    for o in regions.objects_near(center, r.size.length() + GMTuning.number("build.reach")):
        if bool(o.get("piece", false)):
            if Rect2(float(o.rect[0]), float(o.rect[1]), float(o.rect[2]), float(o.rect[3])).intersects(inner) \
                    and (str(o.def.get("layer", "solid")) == "floor") == floor_layer:
                return "something is built there"
        elif inner.has_point(Vector2(float(o.position[0]), float(o.position[1]))) and not floor_layer:
            return "%s is in the way" % str(o.name).to_lower()
    for d in regions.doors_near(center, r.size.length()):
        var dr: Array = d.rect
        if Rect2(float(dr[0]), float(dr[1]), float(dr[2]), float(dr[3])).intersects(inner):
            return "a door is in the way"
    if bool(def.get("blocks", true)):
        for other in node.get_tree().get_nodes_in_group("actors") + node.get_tree().get_nodes_in_group("gm_persistent"):
            if other is Node2D and inner.has_point((other as Node2D).global_position) and GMItemDatabase._comp(other, "health") != null:
                return "someone stands there"
    return ""

## Start building a piece (a timed GMWork action). Returns {ok, detail, seconds}.
static func start_build(node: Node, id: String, at: Vector2, turn := "n", instant := false) -> Dictionary:
    var center := snap(node, id, at, turn)
    var work := (Engine.get_main_loop() as SceneTree).root.get_node_or_null("GMWork")
    return work.start(node, "build:%s" % id, "cell:%s,%s,%s" % [str(center.x), str(center.y), turn], instant)

## A finished build: the piece stands, and a crate gets its container.
static func built(node: Node, id: String, center: Vector2, turn: String) -> void:
    var regions := _regions()
    var def := piece_def(node, id)
    var oid: String = regions.create_object(id, center, turn)
    if def.get("container") is Array:
        var world := (Engine.get_main_loop() as SceneTree).root.get_node_or_null("GMWorld")
        var crate := world.spawn_entity("res://scenes/crate.tscn", regions.get("container"), "crate_%s" % oid,
            {"components": [{"type": "inventory", "component_id": "inventory", "values": {"grid": def.container, "can_equip": false}}]},
            {"blueprint_id": "crate", "region": regions.key_at(center), "piece": oid, "name": str(def.get("name", "Crate"))}, {}) as Node2D
        if crate != null:
            crate.global_position = center
    var sheet := GMItemDatabase._comp(node, "sheet") as GMSheetComponent
    if sheet != null:
        sheet.emit_event(&"piece_built", {"piece": id, "object": oid, "x": center.x, "y": center.y, "facing": turn})

static func _crate_of(info: Dictionary) -> Node:
    for n in (Engine.get_main_loop() as SceneTree).get_nodes_in_group("gm_persistent"):
        if str((n.get_meta("gm_blueprint_context", {}) as Dictionary).get("piece", "")) == str(info.get("id", "")):
            return n
    return null

static func crate_empty(info: Dictionary) -> bool:
    var crate := _crate_of(info)
    var inv := GMItemDatabase._comp(crate, "inventory") if crate != null else null
    return inv == null or inv.items.is_empty()

## Take a piece down: part of its materials come back (salvage percent), and the piece goes.
static func dismantle(node: Node, info: Dictionary) -> void:
    var regions := _regions()
    var module := module_for(node)
    var share := float(info.def.get("salvage", module.get("salvage", 50))) / 100.0 * float(info.hp) / maxf(1.0, float(info.max_hp))
    for m in info.def.get("materials", []):
        var n := int(floor(float(m.count) * share))
        if n > 0:
            var item := GMItemDatabase.generate(GMCrafting.items_module_for(node), GMTuning.integer("items.max_level"), "salvage:%s" % str(m.base), str(m.base), [], "common")
            if not item.is_empty():
                item["count"] = n
                GMItemDatabase.receive(node, item)
    var crate := _crate_of(info)
    if crate != null:
        (Engine.get_main_loop() as SceneTree).root.get_node("GMWorld").despawn_entity(crate)
    regions.change_object(str(info.id), {"type": ""})
    var events := (Engine.get_main_loop() as SceneTree).root.get_node_or_null("GMEvents")
    if events != null:
        events.publish(&"piece_dismantled", {"object": str(info.id), "piece": str(info.type), "by": str(node.get_meta("gm_save_id", node.name))})

# ------------------------------------------------------------------ build mode

func _process(_delta: float) -> void:
    var who := player()
    if building.is_empty() or not (who is Node2D):
        if _ghost != null and is_instance_valid(_ghost):
            _ghost.visible = false
        return
    var regions := _regions()
    var def := piece_def(who, building)
    if regions == null or def.is_empty():
        building = ""
        return
    if _ghost == null or not is_instance_valid(_ghost):
        _ghost = ColorRect.new()
        _ghost.mouse_filter = Control.MOUSE_FILTER_IGNORE
        _ghost.z_index = 10
        (who as Node2D).get_parent().add_child(_ghost)
    var center := snap(who, building, (who as Node2D).get_global_mouse_position(), facing)
    var r: Rect2 = regions.piece_rect(def, center, facing)
    _ghost.position = r.position
    _ghost.size = r.size
    _ghost.visible = true
    var why := problem(who, building, center, facing)
    _ghost.color = Color(0.3, 0.9, 0.4, 0.45) if why.is_empty() else Color(0.95, 0.3, 0.25, 0.45)
    message = "Building %s (%s turns, right button stops)%s" % [str(def.get("name", building)).to_lower(), str(get_node("/root/GMInput").key_text("rotate_piece")), "" if why.is_empty() else ": %s" % why]

func _unhandled_input(event: InputEvent) -> void:
    if building.is_empty():
        return
    var ui := get_node_or_null("/root/GMUI")
    if ui != null and ui.has_modal():
        return
    if event.is_action_pressed("rotate_piece"):
        facing = FACINGS[(FACINGS.find(facing) + 1) % FACINGS.size()]
        get_viewport().set_input_as_handled()
    elif event is InputEventMouseButton and (event as InputEventMouseButton).pressed:
        var who := player()
        if (event as InputEventMouseButton).button_index == MOUSE_BUTTON_LEFT and who is Node2D:
            message = str(start_build(who, building, (who as Node2D).get_global_mouse_position(), facing).detail)
        elif (event as InputEventMouseButton).button_index == MOUSE_BUTTON_RIGHT:
            building = ""
        get_viewport().set_input_as_handled()
    elif event.is_action_pressed("ui_cancel"):
        building = ""
        get_viewport().set_input_as_handled()

# ------------------------------------------------------------------ the screen and agents

func _lacks(who: Node, id: String) -> String:
    var work := get_node_or_null("/root/GMWork")
    var a := action_for(who, id)
    return work.why_not(who, a, {"kind": "", "id": ""}) if work != null else ""

func piece_rows() -> Array:
    var who := player()
    var out: Array = []
    if who == null:
        return out
    var items_module := GMCrafting.items_module_for(who)
    var pieces: Dictionary = module_for(who).get("pieces", {})
    for id in pieces:
        var def: Dictionary = pieces[id]
        var cost: Array = (def.get("materials", []) as Array).map(func(m: Dictionary) -> String:
            return "%d %s" % [int(m.count), str(GMItemDatabase._base(items_module, str(m.base)).get("name", m.base))])
        var why := _lacks(who, str(id))
        out.append({"id": str(id), "text": "%s   %s%s" % [str(def.get("name", id)), ", ".join(cost), "" if why.is_empty() else "   (%s)" % why],
            "color": "" if why.is_empty() else "#8a8a8a"})
    return out

func detail_text() -> String:
    var who := player()
    var def := piece_def(who, choice) if who != null else {}
    if def.is_empty():
        return message if not message.is_empty() else "Choose a piece, then Place: the ghost shows where it fits."
    var bits: Array = ["%s: %d hit points" % [str(def.get("name", choice)), int(def.get("hp", 0))], "blocks the way" if bool(def.get("blocks", true)) else "can be walked over"]
    if bool(def.get("door", false)):
        bits.append("a door")
    if def.get("container") is Array:
        bits.append("holds items")
    if not (def.get("tags", []) as Array).is_empty():
        bits.append(", ".join(def.tags))
    return ", ".join(bits)

## What an agent sees: pieces it has the materials and tools for.
static func summary(node: Node) -> Dictionary:
    var work := (Engine.get_main_loop() as SceneTree).root.get_node_or_null("GMWork")
    var ok: Array = []
    for id in (module_for(node).get("pieces", {}) as Dictionary):
        if work != null and str(work.why_not(node, action_for(node, str(id)), {"kind": "", "id": ""})).is_empty():
            ok.append(str(id))
    return {"can_build": ok}
