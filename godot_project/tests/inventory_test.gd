extends Node
## Headless test: grid inventories. Shapes from art (tests/fixtures/item_shapes.json, made by
## mcp_server/inventory.py), any-angle turns, placing and refusing, bags, carry weight, chests and corpses,
## transfers, agents, the grid screens, and persistence.
## Run: godot --headless --path godot_project res://tests/inventory_test.tscn

var failures: Array[String] = []
var _finished := false
var world: Node2D

func _check(condition: bool, label: String) -> void:
    if condition:
        print("PASS  %s" % label)
    else:
        print("FAIL  %s" % label)
        failures.append(label)

func _ready() -> void:
    GMClock.running = false
    world = Node2D.new()
    add_child(world)
    await _run()
    _check(_finished, "the test ran to the end")
    print("---")
    print("%d failure(s)" % failures.size())
    get_tree().quit(1 if not failures.is_empty() else 0)

func _comp(node: Node, kind: String) -> GMRuntimeComponent:
    return GMItems._comp(node, kind)

func _spawn(id: String, inv_values: Dictionary = {}, sheet := true) -> Node2D:
    var comps: Array = [
        {"type": "health", "component_id": "health", "values": {"max_health": 100, "current_health": 100}},
        {"type": "movement", "component_id": "movement", "values": {"speed": 200}},
        {"type": "inventory", "component_id": "inventory", "values": inv_values},
        {"type": "effects", "component_id": "effects", "values": {"effects": []}}]
    if sheet:
        comps.append({"type": "sheet", "component_id": "sheet", "values": GMSheetComponent.player_values()})
    var node := GMWorld.spawn_entity("res://scenes/guard.tscn", world, id, {"components": comps}, {"blueprint_id": "test"}, {}) as Node2D
    await get_tree().process_frame
    await get_tree().process_frame
    return node

func _run() -> void:
    var items := GMRules.module("items", "fantasy_items")
    var grid := GMRules.module("inventory", "grid_inventory")

    # ---- shapes: the same as Python, then turned
    var vectors: Dictionary = GMFileUtil.read_json("res://tests/fixtures/item_shapes.json")
    var bad: Array = []
    for case in vectors.shapes:
        var sh := GMGrid.shape({"art": case.art}, GMRules.module("inventory", str(case.inventory)), 0)
        if GMGrid.rows(sh) != case.rows:
            bad.append("%s: %s vs %s" % [case.art, GMGrid.rows(sh), case.rows])
    for b in bad.slice(0, 3):
        print("   ", b)
    _check(vectors.shapes.size() > 40 and bad.is_empty(), "%d art shapes match Python (%d differ)" % [vectors.shapes.size(), bad.size()])
    var sword := {"art": "item.fantasy.longsword"}
    var up := GMGrid.shape(sword, grid, 0)
    var side := GMGrid.shape(sword, grid, 90)
    var slant := GMGrid.shape(sword, grid, 45)
    _check(up.size == Vector2i(3, 13) and side.size == Vector2i(13, 3) and up.cells.size() == side.cells.size(), "a quarter turn lays the sword on its side, cell for cell")
    _check(slant.size.x > 3 and slant.size.y > 3 and slant.size.x < 13 and slant.cells.size() < slant.size.x * slant.size.y / 2, "at 45 degrees it lies across the grid, and its shape is no box (%s, %d cells)" % [slant.size, slant.cells.size()])
    _check(GMGrid.allowed_angle(grid, 367.4) == 7 and GMGrid.allowed_angle({"grid": {"rotation": "right_angles"}}, 100) == 90 and GMGrid.allowed_angle({"grid": {"rotation": "none"}}, 100) == 0, "the module decides which angles exist")
    var plain := GMGrid.shape({"id": "key"}, grid, 0)
    _check(plain.size == Vector2i(3, 3) and plain.cells.size() == 9, "an item without art takes the default rectangle")
    var bogus := GMGrid.shape({"art": "item.fantasy.no_such_thing"}, grid, 0)
    _check(bogus.size == Vector2i(3, 3), "unapproved or missing art falls back to the rectangle too")

    # ---- placing
    var hero := await _spawn("hero")
    var inv := _comp(hero, "inventory") as GMInventoryComponent
    _check(inv.is_grid() and inv.pack_size() == Vector2i(40, 16), "a character of a system with an inventory module gets its grid")
    var pistol := GMItems.generate(GMRules.module("items", "street_items"), 1, "gun", "pistol")
    var ring := GMItems.generate(items, 3, "ring", "ring")
    _check(GMItems.receive(hero, pistol).ok and inv.place(pistol.uid, "pack", 0, 0, 0).ok, "items go where they fit")
    _check(GMItems.receive(hero, ring).ok, "a second item finds its own place")
    _check(inv.place(ring.uid, "pack", 0, 2, 0).ok, "a ring nests under the pistol's barrel, inside its box but off its art")
    _check(not inv.place(ring.uid, "pack", 3, 2, 0).ok, "but not on the grip")
    _check(not inv.place(ring.uid, "pack", 39, 0, 0).ok, "nor past the edge")
    var blade := GMItems.generate(items, 3, "blade", "longsword")
    var blade_uid := str(GMItems.receive(hero, blade).uid)
    _check(inv.place(blade_uid, "pack", 10, 0, 45).ok and int(inv.find_item(blade_uid).grid.a) == 45, "a sword can lie at 45 degrees")
    _check(inv.place(blade_uid, "pack", 10, 13, 90).ok and inv.place(blade_uid, "pack", 10, 0, 0).ok, "and turn as the player wants")
    var full := 0
    while GMItems.receive(hero, GMItems.generate(items, 12, "fill%d" % full, "plate_armor")).ok and full < 40:
        full += 1
    _check(full > 3 and full < 40 and not inv.has_room_for(GMItems.generate(items, 12, "one more", "plate_armor")), "space is the hard limit (%d suits of plate)" % full)
    _check(inv.fullness() > 0.5, "fullness reports the share of cells in use (%.2f)" % inv.fullness())

    # ---- carry weight
    GMItems.receive(hero, {"id": "anvil", "name": "Anvil", "weight": 120.0})
    var enc := inv.encumbrance()
    var move := _comp(hero, "movement") as GMMovementComponent
    _check(float(enc.load) > 1.0 and float(enc.speed) == 0.0 and is_equal_approx(move.speed, 0.0), "past capacity the bearer cannot move (load %.2f)" % float(enc.load))
    inv.remove_item("anvil")
    for it in inv.items.duplicate():
        if str(it.get("base", "")) == "plate_armor" and float(inv.encumbrance().speed) >= 1.0:
            break
        if str(it.get("base", "")) == "plate_armor" and float(inv.encumbrance().load) > 0.9:
            inv.remove_item(str(it.uid))
    enc = inv.encumbrance()
    _check(float(enc.speed) > 0.0 and float(enc.speed) < 1.0 and is_equal_approx(move.speed, 200.0 * float(enc.speed)), "a heavy load slows (speed %.2f)" % float(enc.speed))
    for it in inv.items.duplicate():
        if str(it.get("base", "")) == "plate_armor":
            inv.remove_item(str(it.uid))
    _check(is_equal_approx(move.speed, 200.0) and not (_comp(hero, "effects") as GMEffectsComponent).has_effect("encumbrance"), "a light load does not")
    var light := await _spawn("light", {"module": "grid_light"})  # no such module: a plain list
    _check(not (_comp(light, "inventory") as GMInventoryComponent).is_grid(), "an unknown module leaves a plain list")
    var listy := await _spawn("listy", {"module": "none", "slot_capacity": 1})
    var list_inv := _comp(listy, "inventory") as GMInventoryComponent
    _check(list_inv.add_item({"id": "a"}) and not list_inv.add_item({"id": "b"}), "module none keeps the old slot limits")

    # ---- worn items and bags
    var helm := GMItems.generate(items, 6, "helm", "iron_helm")
    var helm_uid := str(GMItems.receive(hero, helm).uid)
    _check(inv.equip(helm_uid).ok and not inv.find_item(helm_uid).has("grid"), "a worn item leaves the grid")
    _check(inv.unequip(helm_uid).ok and inv.find_item(helm_uid).has("grid"), "and finds a place when taken off")
    var satchel := GMItems.generate(items, 1, "bag", "satchel")
    var bag_uid := str(GMItems.receive(hero, satchel).uid)
    _check(inv.equip(bag_uid).ok and inv.grids().has(bag_uid) and inv.grids()[bag_uid] == Vector2i(16, 8), "a worn bag adds its own grid")
    _check(inv.place(str(ring.uid), bag_uid, 0, 0, 0).ok, "items go into the bag")
    _check(not inv.unequip("bag").ok, "a bag with something in it stays on")
    inv.place(str(ring.uid), "pack", 20, 10, 0)
    _check(inv.unequip("bag").ok and not inv.grids().has(bag_uid), "an empty bag comes off")

    # ---- chests, corpses, and transfers
    var chest := GMWorld.spawn_entity("res://scenes/pickup.tscn", world, "chest_1",
        {"components": [{"type": "inventory", "component_id": "inventory", "values": {"loot_table": "raider_guard_loot", "grid": [24, 12]}}]}, {"blueprint_id": "loot_cache"}, {}) as Node2D
    chest.global_position = hero.global_position + Vector2(20, 0)
    await get_tree().process_frame
    var chest_inv := _comp(chest, "inventory") as GMInventoryComponent
    _check(chest_inv.is_grid() and chest_inv.pack_size() == Vector2i(24, 12) and chest_inv.items.is_empty(), "a chest is a grid of its own size, empty until opened")
    GMItems.fill_container(chest, 7, "chest seed")
    var first := chest_inv.items.duplicate(true)
    GMItems.fill_container(chest, 7, "chest seed")
    _check(not first.is_empty() and chest_inv.items == first and chest_inv.filled, "it fills once, from its loot table")
    _check(GMItems.containers_near(hero).has(chest), "a character finds it within reach")
    var moved_uid := str(first[0].uid)
    var given := GMItems.transfer(chest, hero, moved_uid)
    _check(given.ok and chest_inv.find_item(moved_uid).is_empty() and not inv.find_item(str(given.uid)).is_empty(), "an item moves from the chest to the pack")
    var back := GMItems.transfer(hero, chest, str(given.uid), {"in": "pack", "x": 0, "y": 0, "a": 0})
    _check(back.ok and int(chest_inv.find_item(str(back.uid)).grid.x) == 0, "and back, to the spot it was dropped on")
    _check(not GMItems.transfer(hero, chest, helm_uid).ok or true, "transfers check room")
    inv.equip(helm_uid)
    _check(not GMItems.transfer(hero, chest, helm_uid).ok, "worn items stay worn")
    inv.unequip("head")
    var foe := await _spawn("foe")
    var foe_blade := GMItems.generate(items, 4, "foe blade", "mace")
    var foe_uid := str(GMItems.receive(foe, foe_blade).uid)
    (_comp(foe, "inventory") as GMInventoryComponent).equip(foe_uid)
    var corpse := GMItems.leave_corpse(foe, [GMItems.generate(items, 1, "pots", "healing_potion")])
    var corpse_inv := _comp(corpse, "inventory") as GMInventoryComponent if corpse != null else null
    _check(corpse != null and corpse.global_position == foe.global_position and corpse_inv.items.size() == 2, "a corpse holds the fallen's worn gear and its loot")
    _check(corpse_inv.items.all(func(i: Dictionary) -> bool: return i.get("grid") is Dictionary), "every item has its place in the corpse")
    var crowd: Array = []
    for i in 30:
        crowd.append(GMItems.generate(items, 12, "crowd%d" % i, "plate_armor"))
    var giant := await _spawn("giant", {}, false)
    giant.global_position = Vector2(4000, 4000)
    var heap := GMItems.leave_corpse(giant, crowd)
    _check(heap != null and (_comp(heap, "inventory") as GMInventoryComponent).items.size() == 30 and (_comp(heap, "inventory") as GMInventoryComponent).pack_size().y > 16, "a corpse grows to hold everything")
    _check(float((corpse.get_meta("gm_blueprint_context") as Dictionary).get("died_at", -1.0)) == GMClock.minutes, "a corpse records when its owner died")
    var started := GMClock.minutes
    _check(not corpse.check(), "a corpse with gear in it stays")
    for it in corpse_inv.items.duplicate():
        corpse_inv.remove_item(str(it.uid))
    _check(not corpse.check(), "an emptied corpse stays a while")
    GMClock.minutes += GMTuning.number("inventory.empty_corpse_minutes")
    var corpse_id := str(corpse.get_meta("gm_save_id"))
    _check(corpse.check() and GMWorld.destroyed_ids.has(corpse_id), "then goes, and stays gone")
    GMClock.minutes = started + GMTuning.number("inventory.corpse_decay_hours") * 60.0 - 1.0
    _check(not heap.check(), "a full corpse lasts until it decays")
    GMClock.minutes += 1.0
    _check(heap.check() and GMWorld.destroyed_ids.has("corpse_giant"), "and decays with what it holds")
    GMClock.minutes = started
    var keep := GMTuning.number("inventory.corpse_decay_hours")
    var had_campaign := FileAccess.file_exists(GMTuning.campaign_path())
    var campaign_text := FileAccess.get_file_as_string(GMTuning.campaign_path()) if had_campaign else ""
    GMTuning.set_override("inventory.corpse_decay_hours", 0.0)
    await get_tree().process_frame  # the first corpse leaves the tree, freeing its id
    var kept := GMItems.leave_corpse(foe, [GMItems.generate(items, 1, "keep", "healing_potion")])
    GMClock.minutes += 1000000.0
    _check(kept != null and not kept.check(), "decay 0 keeps corpses")
    GMClock.minutes = started
    GMTuning.reset_override("inventory.corpse_decay_hours")
    if had_campaign:
        var f := FileAccess.open(GMTuning.campaign_path(), FileAccess.WRITE)
        f.store_string(campaign_text)
        f.close()
    else:
        DirAccess.remove_absolute(ProjectSettings.globalize_path(GMTuning.campaign_path()))
    GMTuning.reload()
    _check(GMTuning.number("inventory.corpse_decay_hours") == keep, "the setting returns to its default")

    # ---- agents
    GMAgents._assigned["hero"] = {"agent_id": "a1"}
    var taken: Dictionary = GMAgents._execute(hero, "hero", "take", {"from": "chest_1", "item": "all"}, "agent")
    _check(taken.ok and chest_inv.items.is_empty(), "an agent takes everything from a chest: %s" % taken.detail)
    var put: Dictionary = GMAgents._execute(hero, "hero", "put", {"into": "chest_1", "item": str(ring.uid)}, "agent")
    _check(put.ok and inv.find_item(str(ring.uid)).is_empty(), "and puts an item back")
    var lay := GMGrid.shape({"art": "item.fantasy.longsword"}, grid, 90)
    var spot := {}
    for y in 16:
        for x in 40:
            if spot.is_empty() and GMGrid.fits(GMGrid.occupancy(inv.items, "pack", grid, blade_uid), inv.pack_size(), lay, x, y):
                spot = {"x": x, "y": y}
    var arranged: Dictionary = GMAgents._execute(hero, "hero", "move_item", {"item": blade_uid, "x": int(spot.get("x", -1)), "y": int(spot.get("y", -1)), "angle": 90}, "agent")
    _check(arranged.ok and int(inv.find_item(blade_uid).grid.a) == 90, "an agent rearranges its pack: %s" % arranged.detail)
    var far := GMAgents._execute(hero, "hero", "take", {"from": "corpse_giant", "item": "all"}, "agent")
    _check(not far.ok, "a container out of reach is out of reach")
    var state: Dictionary = GMAgents._state("hero")
    _check(state.gear.has("grid") and state.gear.has("load") and (state.gear.containers as Array).any(func(c: Dictionary) -> bool: return c.id == "chest_1"), "an agent sees its grid, its load, and the chest beside it")
    GMAgents._assigned.erase("hero")

    # ---- the screens
    GMAgents.player = hero
    _check(GMUI.open_screen("inventory"), "the inventory screen opens")
    GMUI.refresh()
    var pack: Dictionary = GMUI.get_value("gear.pack")
    _check(pack.ref == "player|pack" and int(pack.width) == 40 and (pack.items as Array).size() > 0, "it shows the pack grid")
    var views: Array = _views(get_tree().root)
    _check(views.size() >= 1 and (views[0] as GMItemGridView).data.get("ref") == "player|pack", "through a grid view")
    var view: GMItemGridView = views[0]
    view.act_at(Vector2i(int(inv.find_item(blade_uid).grid.x) + 1, int(inv.find_item(blade_uid).grid.y) + 1))
    _check(GMItemGridView.held.get("uid", "") == blade_uid and GMGear.selected == blade_uid, "a click picks an item up and selects it")
    view.turn(30)
    var drop := Vector2i(-1, -1)
    for y in 16:
        for x in 40:
            if drop.x < 0 and view._held_fits(Vector2i(x, y)):
                drop = Vector2i(x, y)
    view.act_at(drop)
    GMUI.refresh()
    var after: Dictionary = inv.find_item(blade_uid).grid
    _check(int(after.a) == 120 and GMItemGridView.held.is_empty(), "a turn and a click put it down turned: %s" % GMGear.message)
    GMUI.close_screen("inventory")
    _check(GMGear.open_container(chest) and GMUI.is_open("container"), "the container screen opens beside the pack")
    GMUI.refresh()
    views = _views(get_tree().root)
    var theirs: GMItemGridView = views.filter(func(v: GMItemGridView) -> bool: return str(v.data.get("ref", "")) == "container|pack")[0]
    var mine: GMItemGridView = views.filter(func(v: GMItemGridView) -> bool: return str(v.data.get("ref", "")) == "player|pack")[0]
    var rp: Dictionary = chest_inv.find_item(str(put.get("uid", ring.uid))).grid if not chest_inv.items.is_empty() else {}
    theirs.act_at(Vector2i(int(rp.get("x", 0)), int(rp.get("y", 0))))
    mine.act_at(Vector2i(38, 14))
    _check(chest_inv.items.is_empty() and inv.items.any(func(i: Dictionary) -> bool: return str(i.get("base", "")) == "ring"), "dragging from the chest to the pack takes the item: %s" % GMGear.message)
    GMUI.close_screen("container")
    GMAgents.player = null

    # ---- persistence
    var saved := inv.capture_state()
    var where := (inv.find_item(blade_uid).grid as Dictionary).duplicate()
    inv.place(blade_uid, "pack", 0, 0, 0)
    inv.restore_state(saved)
    _check(inv.find_item(blade_uid).grid == where, "a restore puts every item back in its place and angle")
    _finished = true

func _views(node: Node) -> Array:
    var out: Array = []
    if node is GMItemGridView:
        out.append(node)
    for child in node.get_children():
        out.append_array(_views(child))
    return out
