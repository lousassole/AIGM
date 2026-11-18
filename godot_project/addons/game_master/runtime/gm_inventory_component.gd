extends "gm_runtime_component.gd"
class_name GMInventoryComponent
## Carried items and worn equipment. Items are plain dictionaries (docs/ITEMS.md); generated items carry a
## `uid`, older ones only an `id`. Stackable items (`stack`) merge by module, base, and `stack_key` (brewed potions).
##
## Two modes:
## - Grid (docs/INVENTORY.md): with an inventory rules module (config `module`, else the sheet system's,
##   else the player's system's), items sit on a grid of fine cells in the shape of their art, at any
##   allowed angle: item["grid"] = {in: "pack" or a worn bag's uid, x, y, a}. Worn items leave the grid.
##   Carry weight, when the module turns it on, slows the bearer and stops it past the limit. Space is the
##   only hard limit.
## - List (module "none", or no module anywhere): slot_capacity and weight_capacity are hard limits.
## equipped: slot -> uid. Equipping and unequipping bring the wearer's "item:" effects in line (GMItems.sync).
## A container (a chest) names a `loot_table`, rolled once when first opened (`filled`).
## Events: item_added, item_removed, item_equipped, item_unequipped, item_moved (GMItems adds
## item_identified, item_used, item_repaired, item_broken, and item_effect).

signal inventory_changed(items: Array)

var slot_capacity := 0
var weight_capacity := 0.0
var can_equip := true
var items: Array = []
var equipped: Dictionary = {}
var loot_table := ""
var filled := false
var outfit: Array = []    # pieces worn on first appearance: [{base, side?, chance?, tier?}] (docs/ITEMS.md)
var dressed := false
var _module: Dictionary = {}
var _resolved := false

func initialize(owner_entity: Node, values: Dictionary) -> void:
    super.initialize(owner_entity, values)
    slot_capacity = maxi(0, int(config.get("slot_capacity", GMTuning.component_default("inventory", "slot_capacity", 0))))
    weight_capacity = maxf(0.0, float(config.get("weight_capacity", GMTuning.component_default("inventory", "weight_capacity", 0.0))))
    can_equip = bool(config.get("can_equip", GMTuning.component_default("inventory", "can_equip", true)))
    items = (config.get("items", []) as Array).duplicate(true)
    equipped = (config.get("equipped", {}) as Dictionary).duplicate(true) if config.get("equipped") is Dictionary else {}
    _resolved = false  # the module may have changed (reconfigure)
    loot_table = str(config.get("loot_table", ""))
    filled = bool(config.get("filled", false))
    outfit = (config.get("outfit", []) as Array).duplicate(true) if config.get("outfit") is Array else []
    dressed = bool(config.get("dressed", false))
    if not outfit.is_empty() and not dressed:
        _dress.call_deferred()
    _settle.call_deferred()
    if not equipped.is_empty():
        GMItems.sync.call_deferred(owner_entity)

# ------------------------------------------------------------------ the module

## The inventory rules module this inventory follows, or {} for a plain list.
func inv_module() -> Dictionary:
    if _resolved:
        return _module
    var id := str(config.get("module", ""))
    if id.is_empty():
        var sheet := GMItems._comp(entity, "sheet") as GMSheetComponent
        if sheet != null and not sheet.initialized:
            return {}  # not known yet: ask again later
        var system_id := sheet.system_id if sheet != null else str(GMSheetComponent.player_values().get("system_id", ""))
        var mods: Variant = GMSheetComponent.load_system(system_id).get("modules", {})
        id = str(mods.get("inventory", "")) if mods is Dictionary else ""
    _module = GMRules.module("inventory", id) if id != "none" and not id.is_empty() else {}
    _resolved = true
    return _module

func is_grid() -> bool:
    return not inv_module().is_empty()

func pack_size() -> Vector2i:
    var g: Variant = config.get("grid", [])
    if g is Array and (g as Array).size() == 2:
        return Vector2i(int(g[0]), int(g[1]))
    var grid: Dictionary = inv_module().get("grid", {})
    var fallback := GMTuning.ints("inventory.fallback_pack")
    return Vector2i(int(grid.get("width", fallback[0])), int(grid.get("height", fallback[1])))

## Grid id -> size: the pack, then each worn bag (by its uid).
func grids() -> Dictionary:
    var out := {"pack": pack_size()}
    var bags: Dictionary = inv_module().get("bags", {}) if inv_module().get("bags") is Dictionary else {}
    if bool(bags.get("enabled", false)):
        for slot in equipped:
            if str(slot) == str(bags.get("slot", "bag")):
                var bag := find_item(str(equipped[slot]))
                if bag.get("bag") is Array:
                    out[str(bag.uid)] = Vector2i(int(bag.bag[0]), int(bag.bag[1]))
    return out

func _spot(item: Dictionary, skip := "") -> Dictionary:
    var all := grids()
    for gid in all:
        if gid == skip or gid == str(item.get("uid", "")):
            continue
        var spot := GMGrid.find_spot(GMGrid.occupancy(items, gid, inv_module(), str(item.get("uid", ""))), all[gid], item, inv_module())
        if not spot.is_empty():
            spot["in"] = gid
            return spot
    return {}

## Give a place to carried items that have none (from config, or a grid that went away).
func _settle() -> void:
    if not initialized or not is_grid():
        return
    var moved := false
    for item in items:
        if item is Dictionary and not (item.get("grid") is Dictionary) and not equipped.values().has(str(item.get("uid", ""))):
            if str(item.get("uid", "")).is_empty():
                item["uid"] = _fresh_uid(str(item.get("id", "item")))
            var spot := _spot(item)
            if not spot.is_empty():
                item["grid"] = spot
                moved = true
    if moved:
        touch()

# ------------------------------------------------------------------ adding and removing

func _fresh_uid(base: String) -> String:
    var n := 1
    while not find_item("plain_%s_%d" % [base, n]).is_empty():
        n += 1
    return "plain_%s_%d" % [base, n]

static func _weight_of(item: Dictionary) -> float:
    var w := maxf(0.0, float(item.get("weight", 0.0)))
    return w * maxi(1, int(item.get("count", 1))) if bool(item.get("stack", false)) else w

func add_item(item: Dictionary) -> bool:
    if not initialized:
        return false
    var grid := is_grid()
    if not grid and current_weight() + _weight_of(item) > weight_capacity:
        return false
    if bool(item.get("stack", false)):
        for have in items:
            if have is Dictionary and bool(have.get("stack", false)) and str(have.get("module", "")) == str(item.get("module", "")) \
                    and str(have.get("base", have.get("id", ""))) == str(item.get("base", item.get("id", ""))) \
                    and str(have.get("stack_key", "")) == str(item.get("stack_key", "")):
                have["count"] = int(have.get("count", 1)) + maxi(1, int(item.get("count", 1)))
                touch()
                emit_event(&"item_added", {"item": item})
                return true
    var it := item.duplicate(true)
    if grid:
        it.erase("grid")
        if str(it.get("uid", "")).is_empty():  # a plain item (a key) needs a uid to have a place
            it["uid"] = _fresh_uid(str(it.get("id", "item")))
        var spot := _spot(it)
        if spot.is_empty():
            return false
        it["grid"] = spot
    elif items.size() >= slot_capacity:
        return false
    items.append(it)
    touch()
    emit_event(&"item_added", {"item": item})
    return true

## Whether an item would fit somewhere now (grid mode), without adding it.
func has_room_for(item: Dictionary) -> bool:
    if not is_grid():
        return items.size() < slot_capacity and current_weight() + _weight_of(item) <= weight_capacity
    if bool(item.get("stack", false)) and items.any(func(h: Variant) -> bool: return h is Dictionary and bool(h.get("stack", false)) \
            and str(h.get("module", "")) == str(item.get("module", "")) and str(h.get("base", h.get("id", ""))) == str(item.get("base", item.get("id", ""))) \
            and str(h.get("stack_key", "")) == str(item.get("stack_key", ""))):
        return true
    return not _spot(item.duplicate(true)).is_empty()

## The carried item with this uid, or else this id; {} when none. The dictionary is the stored one.
func find_item(key: String) -> Dictionary:
    for item in items:
        if item is Dictionary and str(item.get("uid", "")) == key:
            return item
    for item in items:
        if item is Dictionary and str(item.get("id", "")) == key:
            return item
    return {}

func remove_item(item_id: String) -> Dictionary:
    var found := find_item(item_id)
    if found.is_empty():
        return {}
    var removed: Dictionary = items.pop_at(items.find(found))
    var uid := str(removed.get("uid", ""))
    for slot in equipped.keys():
        if str(equipped[slot]) == uid:
            equipped.erase(slot)
            GMItems.sync(entity)
    for item in items:  # what sat in a bag that left goes back into the pack, where there is room
        if item is Dictionary and item.get("grid") is Dictionary and str(item.grid.get("in", "")) == uid:
            item.erase("grid")
    _settle()
    removed.erase("grid")
    touch()
    emit_event(&"item_removed", {"item": removed})
    return removed

## Use up one of a stack, or the item itself.
func consume(key: String) -> void:
    var item := find_item(key)
    if item.is_empty():
        return
    if int(item.get("count", 1)) > 1:
        item["count"] = int(item.count) - 1
        touch()
    else:
        remove_item(key)

# ------------------------------------------------------------------ the grid

## Move a carried item to a place in one of the grids, turned to `angle` (the module decides which angles
## are allowed). Returns {ok, detail}.
func place(key: String, grid_id: String, x: int, y: int, angle: float = 0.0) -> Dictionary:
    var item := find_item(key)
    if item.is_empty():
        return {"ok": false, "detail": "no such item: %s" % key}
    if not is_grid():
        return {"ok": false, "detail": "this inventory has no grid"}
    if equipped.values().has(str(item.get("uid", ""))):
        return {"ok": false, "detail": "%s is worn; take it off first" % GMItems.title_of(item)}
    var all := grids()
    if not all.has(grid_id) or grid_id == str(item.get("uid", "")):
        return {"ok": false, "detail": "no such place: %s" % grid_id}
    var a := GMGrid.allowed_angle(inv_module(), angle)
    var sh := GMGrid.shape(item, inv_module(), a)
    if not GMGrid.fits(GMGrid.occupancy(items, grid_id, inv_module(), str(item.get("uid", ""))), all[grid_id], sh, x, y):
        return {"ok": false, "detail": "%s does not fit there" % GMItems.title_of(item)}
    item["grid"] = {"in": grid_id, "x": x, "y": y, "a": a}
    touch()
    emit_event(&"item_moved", {"uid": str(item.get("uid", "")), "in": grid_id, "x": x, "y": y, "a": a})
    return {"ok": true, "detail": "moved %s" % GMItems.title_of(item)}

## Share of grid cells in use, pack and bags together, 0 to 1.
func fullness() -> float:
    if not is_grid():
        return float(items.size()) / maxf(1.0, float(slot_capacity))
    var used := 0
    var total := 0
    var all := grids()
    for gid in all:
        used += GMGrid.occupancy(items, gid, inv_module()).size()
        total += int(all[gid].x) * int(all[gid].y)
    return float(used) / maxf(1.0, float(total))

# ------------------------------------------------------------------ equipment

func equipped_item(slot: String) -> Dictionary:
    return find_item(str(equipped[slot])) if equipped.has(slot) else {}

## The key a worn piece is kept under: "<layer>:<first region>" for layered pieces, else its slot.
static func wear_key(item: Dictionary) -> String:
    if not str(item.get("layer", "")).is_empty() and not (item.get("covers", []) as Array).is_empty():
        return "%s:%s" % [str(item.layer), str(item.covers[0])]
    return str(item.get("slot", ""))

## Worn pieces covering a body region, outermost layer first.
func worn_on(region: String) -> Array:
    var order := GMItems.layers(GMItems.body_module(entity))
    var out: Array = []
    for key in equipped:
        var it := find_item(str(equipped[key]))
        if (it.get("covers", []) as Array).has(region):
            out.append(it)
    out.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return order.find(str(a.get("layer", ""))) > order.find(str(b.get("layer", ""))))
    return out

## Worn pieces that share a layer and a region with this piece (they come off when it goes on).
func _overlaps(item: Dictionary) -> Array:
    var out: Array = []
    for key in equipped:
        var it := find_item(str(equipped[key]))
        if str(it.get("uid", "")) != str(item.get("uid", "")) and str(it.get("layer", "")) == str(item.get("layer", "")) \
                and (it.get("covers", []) as Array).any(func(c: Variant) -> bool: return (item.get("covers", []) as Array).has(c)):
            out.append(str(key))
    return out

## Wear a carried item in its slot, taking off what was there. Returns {ok, detail}.
func equip(key: String) -> Dictionary:
    var item := find_item(key)
    if item.is_empty():
        return {"ok": false, "detail": "no such item: %s" % key}
    var slot := wear_key(item)
    if not can_equip or slot.is_empty() or str(item.get("uid", "")).is_empty():
        return {"ok": false, "detail": "%s cannot be worn" % GMItems.title_of(item)}
    if not str(item.get("layer", "")).is_empty():
        return _equip_layered(item, slot)
    var before := str(equipped.get(slot, ""))
    if before == str(item.uid):
        return {"ok": true, "detail": "already wearing %s" % GMItems.title_of(item)}
    if is_grid() and item.get("bag") is Array and GMGrid.occupancy(items, str(item.uid), inv_module()).size() > 0:
        return {"ok": false, "detail": "empty %s first" % GMItems.title_of(item)}
    var was: Variant = item.get("grid")
    if is_grid():
        item.erase("grid")
        if not before.is_empty():
            var old := find_item(before)
            if old.get("bag") is Array and GMGrid.occupancy(items, before, inv_module()).size() > 0:
                item["grid"] = was
                return {"ok": false, "detail": "empty %s before changing bags" % GMItems.title_of(old)}
            equipped.erase(slot)
            var spot := _spot(old)
            if spot.is_empty():
                equipped[slot] = before
                item["grid"] = was
                return {"ok": false, "detail": "no room in the pack for %s" % GMItems.title_of(old)}
            old["grid"] = spot
    equipped[slot] = str(item.uid)
    touch()
    GMItems.sync(entity)
    emit_event(&"item_equipped", {"uid": str(item.uid), "slot": slot, "name": str(item.get("name", ""))})
    var note := " (broken: it does nothing until repaired)" if GMItems.is_broken(item) else ""
    return {"ok": true, "detail": "equipped %s%s" % [GMItems.title_of(item), note]}

## Wear a layered piece: pieces on the same layer over the same regions come off into the pack first.
func _equip_layered(item: Dictionary, key: String) -> Dictionary:
    if equipped.values().has(str(item.uid)):
        return {"ok": true, "detail": "already wearing %s" % GMItems.title_of(item)}
    var off: Array = []
    for k in _overlaps(item):
        var r := unequip(str(k))
        if not r.ok:
            for back in off:
                equip(str(back))
            return {"ok": false, "detail": "cannot take off what is in the way: %s" % str(r.detail)}
        off.append(str(r.get("uid", "")))
    if is_grid():
        item.erase("grid")
    equipped[key] = str(item.uid)
    touch()
    GMItems.sync(entity)
    emit_event(&"item_equipped", {"uid": str(item.uid), "slot": key, "name": str(item.get("name", ""))})
    var note := " (broken: it does nothing until repaired)" if GMItems.is_broken(item) else ""
    var swapped := " (took off %d)" % off.size() if not off.is_empty() else ""
    return {"ok": true, "detail": "equipped %s%s%s" % [GMItems.title_of(item), swapped, note]}

## Take off what is worn under a key, or the worn item with this uid.
func unequip(slot: String) -> Dictionary:
    if not equipped.has(slot):
        for k in equipped:
            if str(equipped[k]) == slot:
                slot = str(k)
                break
    if not equipped.has(slot):
        return {"ok": false, "detail": "nothing worn in %s" % slot}
    var uid := str(equipped[slot])
    var item := find_item(uid)
    if is_grid():
        if GMGrid.occupancy(items, uid, inv_module()).size() > 0:
            return {"ok": false, "detail": "empty %s first" % GMItems.title_of(item)}
        var spot := _spot(item, uid)
        if spot.is_empty():
            return {"ok": false, "detail": "no room in the pack for %s" % GMItems.title_of(item)}
        item["grid"] = spot
    equipped.erase(slot)
    touch()
    GMItems.sync(entity)
    emit_event(&"item_unequipped", {"uid": uid, "slot": slot})
    return {"ok": true, "detail": "took off %s" % GMItems.title_of(item), "uid": uid}

## Put on the outfit once, on first appearance: each piece by its chance; a sided piece without a side rolls
## each side on its own, so a character may wear one boot. Items come from the sheet system's items module.
func _dress() -> void:
    if dressed or not is_instance_valid(entity):
        return
    dressed = true
    var module := GMItems.body_module(entity)
    var sheet := GMItems._comp(entity, "sheet") as GMSheetComponent
    var level := maxi(1, int(config.get("outfit_level", sheet.level if sheet != null else 1)))
    var seed_text := "outfit:%s" % str(entity.get_meta("gm_save_id", entity.name))
    for i in outfit.size():
        var entry: Dictionary = outfit[i] if outfit[i] is Dictionary else {}
        var base := GMItems._base(module, str(entry.get("base", "")))
        if base.is_empty():
            continue
        var sides: Array = [str(entry.side)] if entry.has("side") else (["l", "r"] if bool(base.get("sided", false)) else [""])
        for s in sides:
            var r := GMItems.Rng.new("%s:%d:%s" % [seed_text, i, s])
            if r.next() % 10000 >= int(float(entry.get("chance", 1.0)) * 10000.0):
                continue
            var item := GMItems.generate(module, level, "%s:%d:%s:item" % [seed_text, i, s], str(entry.base), [], str(entry.get("tier", "")))
            if item.is_empty():
                continue
            if not s.is_empty():
                GMItems.set_side(item, s, base)
            if GMItems.receive(entity, item).ok:
                equip(str(item.uid))
    mark_changed()

# ------------------------------------------------------------------ weight

func current_weight() -> float:
    var total := 0.0
    for item in items:
        if item is Dictionary:
            total += _weight_of(item)
    return total

func _weight_rules() -> Dictionary:
    var w: Variant = inv_module().get("weight", {})
    return w if w is Dictionary and bool(w.get("enabled", false)) else {}

## How much the bearer carries before slowing all the way: the module's capacity formula, or weight_capacity.
func capacity() -> float:
    var w := _weight_rules()
    if w.is_empty():
        return weight_capacity
    return maxf(1.0, GMAdvancement.evaluate(str(w.get("capacity", "100")), GMItems._names(entity, {})))

## {load (carried / capacity), speed (movement multiplier)}; speed is 1 when weight is off.
func encumbrance() -> Dictionary:
    var w := _weight_rules()
    if w.is_empty():
        return {"load": 0.0, "speed": 1.0}
    var load := current_weight() / capacity()
    var speed := clampf(GMAdvancement.evaluate(str(w.get("slow", "1")), {"load": load}), 0.0, 1.0)
    if load > float(w.get("stop_at", 1.0)):
        speed = 0.0
    return {"load": load, "speed": speed}

## Keep the "encumbrance" effect in line with the load. Changes nothing when it already matches.
func update_encumbrance() -> void:
    var fx := GMItems._comp(entity, "effects") as GMEffectsComponent
    if fx == null:
        return
    var speed := float(encumbrance().speed)
    var have: Dictionary = {}
    for e in fx.effects:
        if str(e.id) == "encumbrance":
            have = e
    if speed >= GMTuning.number("inventory.full_speed"):
        if not have.is_empty():
            fx.remove_effect("encumbrance")
        return
    var now := float((have.get("modifiers", {}) as Dictionary).get("movement.speed", {}).get("mul", 1.0)) if not have.is_empty() else -1.0
    if absf(now - speed) > 0.005:
        fx.add_effect({"id": "encumbrance", "name": "Overloaded" if speed <= 0.0 else "Encumbered", "kind": "status", "duration": 0.0,
            "source": "weight", "modifiers": {"movement.speed": {"mul": speed}}})

# ------------------------------------------------------------------ state

## Record a change made to a stored item in place (identified, durability, count, place).
func touch() -> void:
    mark_changed()
    inventory_changed.emit(items.duplicate(true))
    if initialized and is_grid():
        update_encumbrance()

func capture_state() -> Dictionary:
    return {"items": items.duplicate(true), "equipped": equipped.duplicate(true), "filled": filled, "dressed": dressed}

func restore_state(state: Dictionary) -> void:
    items = (state.get("items", items) as Array).duplicate(true)
    equipped = (state.get("equipped", {}) as Dictionary).duplicate(true) if state.get("equipped") is Dictionary else {}
    filled = bool(state.get("filled", filled))
    dressed = bool(state.get("dressed", dressed))
    mark_changed()
    inventory_changed.emit(items.duplicate(true))
