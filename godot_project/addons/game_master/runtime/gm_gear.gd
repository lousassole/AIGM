extends Node
## The player's gear on screen (docs/INVENTORY.md, docs/ITEMS.md).
## - inventory (I): worn items, the pack grid and a worn bag's grid, the selected item's properties, and
##   equip, identify, repair, and use.
## - container (interact near a chest or corpse): the pack beside the container; drag between them, or
##   Take all. A chest fills from its loot table the first time it is opened.
## Grids reach the screen as {ref: "player|<grid>" or "container|<grid>", width, height, module, items}.
## The rules live in GMInventoryComponent and GMItemDatabase; agents reach them through their own actions.

var selected := ""      # uid of the selected item (the player's or the container's)
var pending_use := ""   # an item used on another item waits here until that item is chosen
var message := ""
var _container: WeakRef = null

func _ready() -> void:
    var ui := get_node_or_null("/root/GMUI")
    if ui == null:
        return
    ui.register_getter("gear.pack", func() -> Variant: return grid_data("player", "pack"))
    ui.register_getter("gear.bag", func() -> Variant: return grid_data("player", _bag_id()))
    ui.register_getter("gear.has_bag", func() -> Variant: return not _bag_id().is_empty())
    ui.register_getter("gear.worn", func() -> Variant: return worn_items())
    ui.register_getter("gear.container", func() -> Variant: return grid_data("container", "pack"))
    ui.register_getter("gear.container.title", func() -> Variant: return container_title())
    ui.register_getter("gear.detail", func() -> Variant: return detail_text())
    ui.register_getter("gear.message", func() -> Variant: return message)
    ui.register_getter("gear.weight", func() -> Variant: return weight_text())
    ui.register_action("gear_select", func(_args: Dictionary, sel: String) -> bool:
        selected = sel
        return not _item(sel).is_empty())
    ui.register_action("gear_move", func(_args: Dictionary, payload: String) -> bool: return _say(move(payload)))
    ui.register_action("gear_take_all", func(_args: Dictionary, _sel: String) -> bool: return _say(take_all()))
    ui.register_action("gear_equip", func(_args: Dictionary, _sel: String) -> bool: return _say(toggle_equip()))
    ui.register_action("gear_identify", func(_args: Dictionary, _sel: String) -> bool: return _say(GMItemDatabase.identify(player(), selected)))
    ui.register_action("gear_repair", func(_args: Dictionary, _sel: String) -> bool: return _say(GMItemDatabase.repair(player(), selected)))
    ui.register_action("gear_use", func(_args: Dictionary, _sel: String) -> bool: return _say(use_selected()))

func player() -> Node:
    var agents := get_node_or_null("/root/GMAgents")
    return agents.player if agents != null else null

func container() -> Node:
    var node: Variant = _container.get_ref() if _container != null else null
    return node if is_instance_valid(node) else null

func _owner(name: String) -> Node:
    return player() if name == "player" else container() if name == "container" else null

func _inventory(owner_node: Node = null) -> GMInventoryComponent:
    return GMItemDatabase._comp(owner_node if owner_node != null else player(), "inventory") as GMInventoryComponent

func _item(uid: String) -> Dictionary:
    for who: Variant in [player(), container()]:
        var inv := _inventory(who) if who != null else null
        if inv != null and not uid.is_empty() and not inv.find_item(uid).is_empty():
            return inv.find_item(uid)
    return {}

func _say(result: Dictionary) -> bool:
    message = str(result.get("detail", ""))
    return bool(result.get("ok", false))

func _bag_id() -> String:
    var inv := _inventory()
    if inv == null or not inv.is_grid():
        return ""
    for gid: Variant in inv.grids():
        if gid != "pack":
            return str(gid)
    return ""

## A grid for the screen. Empty when the owner or the grid is missing.
func grid_data(owner_name: String, grid_id: String) -> Dictionary:
    var who := _owner(owner_name)
    var inv := _inventory(who) if who != null else null
    if inv == null or not inv.is_grid() or not inv.grids().has(grid_id):
        return {}
    var size: Vector2i = inv.grids()[grid_id]
    var shown: Array = []
    for item: Variant in inv.items:
        if item is Dictionary and item.get("grid") is Dictionary and str(item.grid.get("in", "")) == grid_id:
            var tier := GMItemDatabase._tier(GMItemDatabase._module_of(item), str(item.get("tier", "")))
            shown.append(item.merged({"color": str(tier.get("color", "#c8c8c8")), "broken": GMItemDatabase.is_broken(item)}, true))
    return {"ref": "%s|%s" % [owner_name, grid_id], "width": size.x, "height": size.y, "module": str(inv.inv_module().get("module_id", "")), "items": shown,
        "selected": selected}

func worn_items() -> Array:
    var inv := _inventory()
    if inv == null:
        return []
    var out: Array = []
    for slot: Variant in inv.equipped:
        var item := inv.find_item(str(inv.equipped[slot]))
        var tier := GMItemDatabase._tier(GMItemDatabase._module_of(item), str(item.get("tier", "")))
        out.append({"id": str(inv.equipped[slot]), "text": "%s: %s%s" % [GMItemDatabase.worn_place(item, str(slot)), GMItemDatabase.title_of(item), " (broken)" if GMItemDatabase.is_broken(item) else ""],
            "color": str(tier.get("color", ""))})
    return out

func container_title() -> String:
    var node := container()
    if node == null:
        return ""
    var context: Dictionary = node.get_meta("gm_blueprint_context", {})
    return str(context.get("name", "a cache" if str(context.get("blueprint_id", "")) == "loot_cache" else "a container")).capitalize()

func detail_text() -> String:
    var item := _item(selected)
    if item.is_empty():
        return "Select an item."
    var lines = GMItemDatabase.describe(item)
    if item.get("value") != null:
        lines.append("Worth %d" % int(item.value))
    if not pending_use.is_empty():
        lines.append("")
        lines.append("Using %s: select its target and press Use." % GMItemDatabase.title_of(_item(pending_use)))
    return "\n".join(lines)

func weight_text() -> String:
    var inv := _inventory()
    if inv == null:
        return ""
    var enc := inv.encumbrance()
    var note := ""
    if float(enc.speed) <= 0.0:
        note = "  Overloaded: you cannot move."
    elif float(enc.speed) < 0.999:
        note = "  Encumbered: %d%% speed." % int(round(float(enc.speed) * 100.0))
    return "Carrying %s of %s.%s" % [GMItemDatabase._num(snappedf(inv.current_weight(), 0.1)), GMItemDatabase._num(snappedf(inv.capacity(), 0.1)), note]

## Open a chest or corpse beside the pack. A chest fills from its loot table on first opening.
func open_container(node: Node, item_level := 1, seed_text := "") -> bool:
    if node == null or GMItemDatabase._comp(node, "inventory") == null:
        return false
    GMItemDatabase.fill_container(node, item_level, seed_text)
    _container = weakref(node)
    selected = ""
    message = ""
    var ui := get_node_or_null("/root/GMUI")
    return ui != null and ui.open_screen("container")

## A drop from a grid view: {uid, from, to, x, y, a}, refs "<owner>|<grid>".
func move(payload: String) -> Dictionary:
    var p: Variant = JSON.parse_string(payload)
    if not (p is Dictionary):
        return {"ok": false, "detail": "bad move"}
    var from := str(p.get("from", "")).get_slice("|", 0)
    var to_ref := str(p.get("to", ""))
    var to := to_ref.get_slice("|", 0)
    var grid_id := to_ref.get_slice("|", 1)
    var src := _owner(from)
    var dst := _owner(to)
    if src == null or dst == null:
        return {"ok": false, "detail": "that container is gone"}
    selected = str(p.get("uid", ""))
    if src == dst:
        return _inventory(src).place(str(p.uid), grid_id, int(p.get("x", 0)), int(p.get("y", 0)), float(p.get("a", 0)))
    var done := GMItemDatabase.transfer(src, dst, str(p.uid), {"in": grid_id, "x": int(p.get("x", 0)), "y": int(p.get("y", 0)), "a": int(p.get("a", 0))})
    if done.ok:
        selected = str(done.uid)
    return done

func take_all() -> Dictionary:
    var node := container()
    if node == null:
        return {"ok": false, "detail": "no container is open"}
    var taken: Array = []
    var left := 0
    for item: Variant in _inventory(node).items.duplicate():
        if GMItemDatabase.transfer(node, player(), str(item.get("uid", item.get("id", "")))).ok:
            taken.append(GMItemDatabase.title_of(item))
        else:
            left += 1
    if taken.is_empty():
        return {"ok": false, "detail": "nothing taken" + (" (no room)" if left > 0 else "")}
    return {"ok": true, "detail": "took %s%s" % [", ".join(taken), "; %d left for want of room" % left if left > 0 else ""]}

func toggle_equip() -> Dictionary:
    var inv := _inventory()
    if inv == null or inv.find_item(selected).is_empty():
        return {"ok": false, "detail": "select one of your items first"}
    for slot: Variant in inv.equipped:
        if str(inv.equipped[slot]) == selected:
            return inv.unequip(str(slot))
    return inv.equip(selected)

## Use the selected item; an item used on another item (a scroll) waits for its target.
func use_selected() -> Dictionary:
    var inv := _inventory()
    if not pending_use.is_empty():
        var source := pending_use
        pending_use = ""
        if source == selected or inv == null or inv.find_item(source).is_empty():
            return {"ok": false, "detail": "cancelled"}
        return GMItemDatabase.use(player(), source, selected)
    var item: Dictionary = inv.find_item(selected) if inv != null else {}
    if item.is_empty():
        return {"ok": false, "detail": "select one of your items first"}
    if item.get("use") is Dictionary and str(item.use.get("target", "")) == "item":
        pending_use = selected
        return {"ok": true, "detail": "select the item to use %s on, then press Use" % GMItemDatabase.title_of(item)}
    return GMItemDatabase.use(player(), selected)
