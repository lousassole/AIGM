extends Node
## Headless test: how NPCs deal with generated worlds. Doors (open, close, lock, keys), navigation meshes
## across region seams, component AI that walks around walls and opens doors, agent interaction and
## awareness, and lore-placed sites and beasts.
## Run: godot --headless --path godot_project res://tests/world_interaction_test.tscn

const ROOT := "user://world_interaction_test"
const SEED := 4242
var failures: Array[String] = []
var world: Node2D
var focus: Node2D
var _event := ""
var _info: Dictionary = {}
var _door_events: Array = []
var _finished := false

func _check(condition: bool, label: String) -> void:
    if condition:
        print("PASS  %s" % label)
    else:
        print("FAIL  %s" % label)
        failures.append(label)

func _frames(n: int) -> void:
    for i in n:
        await get_tree().physics_frame

func _checkpoint() -> String:
    _event = ""
    GMCheckpoints.request_checkpoint("pc", "world", false, "world")
    var start := Time.get_ticks_msec()
    while _event.is_empty() and Time.get_ticks_msec() - start < 8000:
        await get_tree().process_frame
    return _event

func _ready() -> void:
    GMCheckpoints.file_dirs = ["user://world_interaction_files/agents", "user://world_interaction_files/director_memory"]
    GMCheckpoints.checkpoint_completed.connect(func(i: Dictionary) -> void: _event = "completed"; _info = i)
    GMCheckpoints.checkpoint_failed.connect(func(r: String) -> void: _event = "failed"; _info = {"reason": r})
    GMEvents.event_published.connect(func(name: StringName, payload: Dictionary) -> void:
        if String(name).begins_with("door."):
            _door_events.append({"event": String(name), "door": payload.door, "actor": payload.actor}))
    var pid := "t_world_%d" % (Time.get_ticks_usec() % 1000000)
    GMProfiles.create_profile(pid, "World Test")
    GMProfiles.set_active(pid)
    await _run()
    _check(_finished, "the test ran to the end")
    GMRegions.stop()
    GMRegions.lore_root = "res://content/lore"
    GMProfiles.delete_profile(pid, true)
    GMFileUtil.remove_dir_recursive(ROOT)
    GMFileUtil.remove_dir_recursive("user://world_interaction_files")
    print("---")
    print("%d failure(s)" % failures.size())
    get_tree().quit(1 if not failures.is_empty() else 0)

static func _grid_with(m: Dictionary, closed_locked: bool) -> Array:
    var rows: Array = (m.grid as Array).duplicate()
    if closed_locked:
        var cell := float(m.cell)
        for d in m.doors:
            if bool(d.locked):
                var r: Array = d.rect
                for y in range(int((float(r[1]) - float(m.origin[1])) / cell), int((float(r[1]) + float(r[3]) - float(m.origin[1])) / cell)):
                    for x in range(int((float(r[0]) - float(m.origin[0])) / cell), int((float(r[0]) + float(r[2]) - float(m.origin[0])) / cell)):
                        var row: String = rows[y]
                        rows[y] = row.substr(0, x) + "#" + row.substr(x + 1)
    return rows

## Cells reachable from `start` (default: the north entrance).
static func _reach(rows: Array, start := Vector2i(-1, -1)) -> Dictionary:
    var n := rows.size()
    if start.x < 0:
        start = Vector2i(n / 2, 0)
    var seen := {start: true}
    var queue: Array[Vector2i] = [start]
    while not queue.is_empty():
        var p: Vector2i = queue.pop_back()
        for d in [Vector2i.LEFT, Vector2i.RIGHT, Vector2i.UP, Vector2i.DOWN]:
            var q: Vector2i = p + d
            if q.x >= 0 and q.y >= 0 and q.x < n and q.y < n and not seen.has(q) and str(rows[q.y])[q.x] == ".":
                seen[q] = true
                queue.append(q)
    return seen

func _inside_wall(p: Vector2) -> bool:
    for key in GMRegions.loaded_keys():
        for w in GMRegions.manifest_of(key).walls:
            if Rect2(float(w.rect[0]), float(w.rect[1]), float(w.rect[2]), float(w.rect[3])).grow(-2.0).has_point(p):
                return true
    return false

func _path_clear(path: PackedVector2Array, from: Vector2) -> bool:
    var prev := from
    for p in path:
        for k in 9:
            if _inside_wall(prev.lerp(p, k / 8.0)):
                return false
        prev = p
    return true

func _run() -> void:
    GMRegions.region_root = ROOT.path_join("regions")
    GMRegions.lore_root = ROOT.path_join("no_lore")
    _check(GMRegions.load_rules().ok, "rules load")
    var rules: Dictionary = GMRegions.rules

    # ---- generator: doors, locks, and keys
    var locked_region := Vector2i(999, 999)
    var all_ok := true
    var keyed := 0
    for y in range(-4, 5):
        for x in range(-4, 5):
            var m := GMRegionGenerator.generate(SEED, Vector2i(x, y), rules)
            if m.kind != "dungeon":
                continue
            var locked: Array = (m.doors as Array).filter(func(d: Dictionary) -> bool: return bool(d.locked))
            # A coast removes the entrance on the sea side; the others must still connect.
            var cell_size := float(m.cell)
            var ways: Array = (m.entrances as Array).map(func(e: Array) -> Vector2i:
                return Vector2i(floori((float(e[0]) - float(m.origin[0])) / cell_size), floori((float(e[1]) - float(m.origin[1])) / cell_size)))
            var blocked := _reach(_grid_with(m, true), ways[0])
            for e in ways:
                all_ok = all_ok and blocked.has(e)
            if not locked.is_empty():
                var keys: Array = (m.spawns as Array).filter(func(s: Dictionary) -> bool: return s.blueprint == "door_key")
                all_ok = all_ok and keys.size() == 1
                if keys.size() == 1:
                    var cell := float(m.cell)
                    var k := Vector2i(floori((float(keys[0].position[0]) - float(m.origin[0])) / cell), floori((float(keys[0].position[1]) - float(m.origin[1])) / cell))
                    all_ok = all_ok and blocked.has(k)
                    keyed += 1
                if locked_region == Vector2i(999, 999) and absi(x) <= 3 and absi(y) <= 3:
                    locked_region = Vector2i(x, y)
            all_ok = all_ok and (m.doors as Array).all(func(d: Dictionary) -> bool: return str(d.id).begins_with("door_%d_%d_" % [x, y]))
    _check(all_ok and keyed > 0, "locked doors never cut the entrances apart, and a reachable key comes with them")
    _check(locked_region != Vector2i(999, 999), "a nearby dungeon has a locked door")
    if locked_region == Vector2i(999, 999):
        return

    # ---- streaming a dungeon: doors, navigation, AI
    world = Node2D.new()
    world.name = "World"
    add_child(world)
    focus = Node2D.new()
    var size := float(rules.region_size)
    focus.position = (Vector2(locked_region) + Vector2(0.5, 0.5)) * size
    world.add_child(focus)
    _check(GMRegions.start(world, focus, "door_world", SEED).ok, "streaming starts on the dungeon")
    await _frames(3)
    var key := GMRegionGenerator.key_of(locked_region)
    var m := GMRegions.manifest_of(key)
    var door_ids: Array = GMRegions.doors_of(m).map(func(d: Dictionary) -> String: return str(d.id))
    var locked_id := ""
    var plain_id := ""
    for id in door_ids:
        var d := GMRegions.door(id)
        if bool(d.locked) and locked_id.is_empty():
            locked_id = id
        elif not bool(d.locked) and plain_id.is_empty():
            plain_id = id
    _check(not locked_id.is_empty() and not plain_id.is_empty(), "the dungeon has locked and unlocked doors, all closed")
    var map := get_viewport().world_2d.navigation_map
    for i in 60:
        if NavigationServer2D.map_get_iteration_id(map) > 0:
            break
        await get_tree().physics_frame
    _check(NavigationServer2D.map_get_regions(map).size() == 9 and NavigationServer2D.map_get_iteration_id(map) > 0, "each loaded region bakes a navigation mesh")

    # Navigation crosses seams and avoids walls.
    var a := (Vector2(locked_region) + Vector2(0.5, 0.0)) * size + Vector2(0, -200)
    var b := (Vector2(locked_region) + Vector2(0.5, 1.0)) * size + Vector2(0, 200)
    var nav_path := GMAgents.find_path(a, b)
    _check(nav_path.size() > 1 and nav_path[-1].distance_to(b) < 2.0 and _path_clear(nav_path, a), "a navigation path runs through the dungeon across two seams without touching a wall")
    var locked_rect: Rect2 = GMRegions._doors[locked_id].rect
    _check(GMAgents.pathfinder._obstacles.has(locked_rect), "locked doors block the grid pathfinder")

    # Doors: reach, locks, keys, events.
    var plain_rect: Rect2 = GMRegions._doors[plain_id].rect
    var horizontal := plain_rect.size.x >= plain_rect.size.y
    var normal := Vector2(0, 1) if horizontal else Vector2(1, 0)
    var walker := Node2D.new()
    walker.name = "Walker"
    walker.set_meta("gm_save_id", "walker")
    world.add_child(walker)
    walker.global_position = plain_rect.get_center() + normal * 300.0
    _check(not GMRegions.use_door(plain_id, "open", walker).ok, "a door out of reach refuses")
    walker.global_position = plain_rect.get_center() + normal * 40.0
    _check(GMRegions.use_door(plain_id, "open", walker).ok and bool(GMRegions.door(plain_id).open), "a door in reach opens")
    _check(_door_events.any(func(e: Dictionary) -> bool: return e.event == "door.opened" and e.door == plain_id and e.actor == "walker"), "opening publishes door.opened with the actor")
    _check(GMRegions.use_door(plain_id, "close", walker).ok and not bool(GMRegions.door(plain_id).open), "it closes")
    walker.global_position = locked_rect.get_center() + Vector2(0, 40) if locked_rect.size.x >= locked_rect.size.y else locked_rect.get_center() + Vector2(40, 0)
    _check(not GMRegions.use_door(locked_id, "open", walker).ok, "a locked door stays shut")
    _check(not GMRegions.use_door(locked_id, "unlock", walker).ok, "unlocking needs a key")
    var holder: Node2D = load("res://scenes/guard.tscn").instantiate()
    holder.set_meta("gm_save_id", "key_holder")
    world.add_child(holder)
    (holder.get_node("RuntimeComponents") as GMEntityRuntime).configure_from_entity({"components": [
        {"type": "inventory", "component_id": "inventory", "values": {"slot_capacity": 4, "weight_capacity": 10}}]})
    var holder_inv: GMInventoryComponent = holder.get_node("RuntimeComponents").get_component_by_type("inventory") as GMInventoryComponent
    holder.global_position = walker.global_position
    var door_key := str(GMRegions.door(locked_id).key)
    _check(door_key == "key_%d_%d" % [locked_region.x, locked_region.y], "a locked door names its region's key")
    var key_spawns: Array = (GMRegions.manifest_of(GMRegionGenerator.key_of(locked_region)).spawns as Array).filter(func(sp: Dictionary) -> bool: return sp.blueprint == "door_key")
    _check(key_spawns.size() == 1 and str(key_spawns[0].key_id) == door_key, "the region's key spawn carries the same key id")
    holder_inv.add_item({"id": "key", "kind": "key", "weight": 0.1})
    holder_inv.add_item({"id": "key_99_99", "kind": "key", "opens": "key_99_99", "weight": 0.1})
    _check(not GMRegions.use_door(locked_id, "unlock", holder).ok, "a plain key or another region's key does not fit")
    holder_inv.add_item({"id": door_key, "kind": "key", "opens": door_key, "weight": 0.1})
    _check(GMRegions.use_door(locked_id, "unlock", holder).ok and not bool(GMRegions.door(locked_id).locked), "its own key unlocks it")
    _check(not GMAgents.pathfinder._obstacles.has(locked_rect), "an unlocked door no longer blocks planning")
    _check(GMRegions.use_door(locked_id, "lock", holder).ok and bool(GMRegions.door(locked_id).locked), "and locks it again")
    holder.queue_free()

    # Agents use doors and see their surroundings.
    walker.global_position = plain_rect.get_center() + normal * 40.0
    _check(GMAgents._interact(walker, plain_id, "toggle").ok and bool(GMRegions.door(plain_id).open), "the interact action works on doors")
    _check(not GMAgents._interact(walker, "nobody_here", "use").ok, "interact refuses unknown targets")
    var seen := GMAgents.nearby(walker)
    _check(seen.region.key == key and seen.region.kind == "dungeon" and seen.doors.any(func(d: Dictionary) -> bool: return d.id == plain_id and d.open), "nearby reports the region and the doors")
    _check("door_" in GMAgents._describe_surroundings(walker) and "dungeon" in GMAgents._describe_surroundings(walker), "observe describes what is around")
    GMRegions.use_door(plain_id, "close", walker)

    # Component AI walks the path and opens the closed door on its way.
    walker.global_position = plain_rect.get_center() + normal * 60.0
    var goal := plain_rect.get_center() - normal * 60.0
    var crossed_wall := false
    for i in 240:
        var dir := GMAgents.ai_direction(walker, goal)
        if dir.length() < 0.01 and walker.global_position.distance_to(goal) > 12.0:
            break
        walker.global_position += dir.limit_length(4.0)
        crossed_wall = crossed_wall or _inside_wall(walker.global_position)
        if walker.global_position.distance_to(goal) < 8.0:
            break
        await get_tree().physics_frame
    _check(walker.global_position.distance_to(goal) < 12.0 and not crossed_wall, "AI walking reaches the far side without crossing a wall")
    _check(bool(GMRegions.door(plain_id).open) and _door_events.any(func(e: Dictionary) -> bool: return e.event == "door.opened" and e.actor == "walker" and e.door == plain_id), "it opened the door on the way")
    var wall_cell := Vector2.ZERO
    for w in m.walls:
        var r := Rect2(float(w.rect[0]), float(w.rect[1]), float(w.rect[2]), float(w.rect[3]))
        if r.size.x >= 96 and r.size.y >= 96:
            wall_cell = r.get_center()
            break
    var into_rock := false
    for i in 120:
        walker.global_position += GMAgents.ai_direction(walker, wall_cell).limit_length(4.0)
        into_rock = into_rock or _inside_wall(walker.global_position)
    _check(wall_cell != Vector2.ZERO and not into_rock, "AI aimed at solid rock gets as close as it can without entering it")

    # A guard's own state machine pursues around walls.
    var guard: Node2D = load("res://scenes/guard.tscn").instantiate()
    guard.set_meta("gm_save_id", "ai_guard")
    world.add_child(guard)
    guard.global_position = plain_rect.get_center() + normal * 60.0
    (guard.get_node("RuntimeComponents") as GMEntityRuntime).configure_from_entity({"components": [
        {"type": "movement", "component_id": "movement", "values": {"speed": 160}},
        {"type": "state_machine", "component_id": "state_machine", "values": {"initial_state": "idle", "attack_range": 30,
            "states": {"idle": {}, "pursue": {}, "attack": {}}, "transitions": []}}]})
    var sm := guard.get_node("RuntimeComponents").get_component_by_type("state_machine") as GMStateMachineComponent
    var prey := Node2D.new()
    world.add_child(prey)
    prey.global_position = (Vector2(locked_region) + Vector2(0.5, 0.0)) * size + Vector2(0, 40)
    sm.current_target = prey
    sm.transition_to("pursue")
    var guard_crossed := false
    for i in 600:
        await get_tree().physics_frame
        guard_crossed = guard_crossed or _inside_wall(guard.global_position)
        if sm.current_state == "attack":
            break
    _check(sm.current_state == "attack" and not guard_crossed, "component AI pursues through the dungeon and never crosses a wall")
    guard.queue_free()
    prey.queue_free()

    # Door state survives streaming and checkpoints.
    walker.global_position = plain_rect.get_center() + normal * 40.0
    GMRegions.use_door(plain_id, "open", walker)
    _check(bool(GMRegions.door(plain_id).open), "door open before the round trip")
    focus.position += Vector2(size * 5, 0)
    GMRegions.update()
    _check(GMRegions.door(plain_id).is_empty(), "the door unloads with its region")
    focus.position -= Vector2(size * 5, 0)
    GMRegions.update()
    _check(bool(GMRegions.door(plain_id).open), "it comes back open")
    _check(await _checkpoint() == "completed", "checkpoint")
    var cp: Dictionary = _info
    GMRegions.use_door(plain_id, "close", null)
    _check(GMCheckpoints.restore_checkpoint(str(cp.id)) and bool(GMRegions.door(plain_id).open), "a restore brings back the door as it was")
    GMRegions.stop()
    world.queue_free()
    await get_tree().process_frame

    # ---- lore: sites and beasts land in the regions over them
    var lore := ROOT.path_join("lore")
    GMFileUtil.write_atomic(lore.path_join("active.json"), JSON.stringify({"world_id": "testworld"}).to_utf8_buffer())
    GMFileUtil.write_atomic(lore.path_join("worlds/testworld/worldmap.json"), JSON.stringify({"format": 1, "world_id": "testworld", "year": 210, "map_size": 1000,
        "sites": [{"id": "site_001", "name": "Ironhold", "type": "city", "civ": "civ_01", "x": 500, "y": 500, "ruin": false, "destroyed": null},
            {"id": "site_002", "name": "Ashfall", "type": "ruin", "civ": null, "x": 580, "y": 500, "ruin": true, "destroyed": 150},
            {"id": "site_003", "name": "Copperton", "type": "town", "civ": "civ_01", "x": 500, "y": 380, "ruin": false, "destroyed": null}],
        "roads": [["site_001", "site_003"]],
        "civs": {"civ_01": {"name": "the Iron Realm", "race": "dwarf", "capital": "site_001", "fallen": null, "at_war_with": ["civ_02"]},
            "civ_02": {"name": "the Ash Clans", "race": "goblin", "capital": "site_009", "fallen": null, "at_war_with": ["civ_01"]}},
        "beasts": [{"id": "beast_01", "name": "Vorgath", "kind": "wyrm", "near": "site_001", "lair": [420, 500], "alive": true},
            {"id": "beast_02", "name": "Dead One", "kind": "troll", "near": "site_001", "lair": [500, 580], "alive": false}]}).to_utf8_buffer())
    GMRegions.lore_root = lore
    _check(GMRegions.load_rules().detail.contains("testworld"), "rules load the active lore world")
    var home := GMRegions.lore_context(Vector2i(0, 0))
    _check(home.site.name == "Ironhold" and home.site.state == "living" and home.site.civ_name == "the Iron Realm", "the start region sits on the first civilization's capital")
    _check(GMRegions.lore_context(Vector2i(2, 0)).site.state == "ruined", "a ruined site two regions east")
    _check(GMRegions.lore_context(Vector2i(-2, 0)).beast.name == "Vorgath" and GMRegions.lore_context(Vector2i(0, 2)).is_empty(), "a living beast's lair lies west; a slain one leaves nothing")
    var town := GMRegionGenerator.generate(SEED, Vector2i(0, 0), GMRegions.rules, home)
    var guards: Array = (town.residents as Array).filter(func(s: Dictionary) -> bool: return s.role == "guard")
    _check(town.kind == "overworld" and town.place_name == "Ironhold" and bool(town.settlement) and not (town.buildings as Array).is_empty(), "a living site is a settlement with buildings")
    _check(not guards.is_empty() and guards.all(func(s: Dictionary) -> bool: return s.faction == "civ_01" and s.name == "Ironhold guard"), "a settlement holds its own civilization's guards")
    _check((town.buildings as Array).any(func(b: Dictionary) -> bool: return str(b.name) == "Ironhold Tavern") or not (town.buildings as Array).any(func(b: Dictionary) -> bool: return b.kind == "tavern"), "building names take the site's name")
    var north := GMRegions.lore_context(Vector2i(0, -1))
    _check(north.get("roads", []) == ["n", "s"] and GMRegions.lore_context(Vector2i(0, -3)).get("roads", []).has("s") and GMRegions.lore_context(Vector2i(1, -1)).is_empty(), "a lore road runs from Ironhold north to Copperton, region by region")
    var on_road := GMRegionGenerator.generate(SEED, Vector2i(0, -1), GMRegions.rules, north)
    _check(on_road.kind == "overworld" and (on_road.roads as Array).size() == 2 and not bool(on_road.settlement), "a region on the road draws it and stays open country")
    var rules_sure: Dictionary = GMRegions.rules.duplicate(true)
    rules_sure.lore.ruin_dungeon_chance = 1.0
    rules_sure.lore.lair_dungeon_chance = 1.0
    _check(GMRegionGenerator.generate(SEED, Vector2i(2, 0), rules_sure, GMRegions.lore_context(Vector2i(2, 0))).kind == "dungeon", "ruins become dungeons")
    var lair := GMRegionGenerator.generate(SEED, Vector2i(-2, 0), rules_sure, GMRegions.lore_context(Vector2i(-2, 0)))
    var beasts: Array = (lair.spawns as Array).filter(func(s: Dictionary) -> bool: return s.get("lore_ref", "") == "beast_01")
    _check(lair.place_name == "Lair of Vorgath" and beasts.size() == 1 and beasts[0].name == "Vorgath the wyrm" and beasts[0].faction == "beasts", "a lair holds its named beast")

    # Spawned lore entities carry their faction, name, and overrides.
    world = Node2D.new()
    world.name = "World"
    add_child(world)
    focus = Node2D.new()
    focus.position = Vector2(512, 512)
    world.add_child(focus)
    GMRegions.rules = rules_sure
    GMRegions.start(world, focus, "lore_world", SEED)
    GMRegions.rules = rules_sure
    var town_guard: Node = null
    for node in get_tree().get_nodes_in_group("gm_persistent"):
        if str(node.get_meta("gm_blueprint_context", {}).get("faction", "")) == "civ_01":
            town_guard = node
    var faction: Variant = town_guard.get_node("RuntimeComponents").get_component_by_type("faction") if town_guard != null else null
    _check(faction != null and faction.faction_id == "civ_01" and faction.relationships.get("civ_02") == "hostile" and faction.relationships.get("raiders") == "hostile", "town guards join their civilization and its wars")
    _check(str(GMRegions.manifest_of("r_0_0").lore.site.name) == "Ironhold", "the frozen manifest keeps the lore it was made from")
    _finished = true
