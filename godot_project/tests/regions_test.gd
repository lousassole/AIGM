extends Node
## Headless test: seeded region generation, frozen manifests, streaming, entity stash, and persistence.
## Run: godot --headless --path godot_project res://tests/regions_test.tscn

const ROOT := "user://regions_test"
const SEED := 4242
var failures: Array[String] = []
var world: Node2D
var focus: Node2D
var _event := ""
var _info: Dictionary = {}
var _loaded_events: Array = []
var _finished := false

func _check(condition: bool, label: String) -> void:
    if condition:
        print("PASS  %s" % label)
    else:
        print("FAIL  %s" % label)
        failures.append(label)

func _checkpoint() -> String:
    _event = ""
    GMCheckpoints.request_checkpoint("pc", "regions", false, "regions")
    var start := Time.get_ticks_msec()
    while _event.is_empty() and Time.get_ticks_msec() - start < 8000:
        await get_tree().process_frame
    return _event

func _ready() -> void:
    GMCheckpoints.file_dirs = ["user://regions_test_files/agents", "user://regions_test_files/director_memory"]
    GMCheckpoints.checkpoint_completed.connect(func(i: Dictionary) -> void: _event = "completed"; _info = i)
    GMCheckpoints.checkpoint_failed.connect(func(r: String) -> void: _event = "failed"; _info = {"reason": r})
    GMEvents.event_published.connect(func(name: StringName, payload: Dictionary) -> void:
        if name == &"region.loaded":
            _loaded_events.append(payload))
    var pid := "t_regions_%d" % (Time.get_ticks_usec() % 1000000)
    GMProfiles.create_profile(pid, "Regions Test")
    GMProfiles.set_active(pid)
    await _run()
    _check(_finished, "the test ran to the end")
    GMRegions.stop()
    GMProfiles.delete_profile(pid, true)
    GMFileUtil.remove_dir_recursive(ROOT)
    GMFileUtil.remove_dir_recursive("user://regions_test_files")
    print("---")
    print("%d failure(s)" % failures.size())
    get_tree().quit(1 if not failures.is_empty() else 0)

## Re-check a manifest from its grid alone: its entrances connect, and every spawn, resident, building floor,
## and stair stands on a cell reachable from them. A sea region has no way in and nothing to reach.
func _sound(m: Dictionary) -> bool:
    if str(m.kind) == "sea":
        return (m.entrances as Array).is_empty() and (m.spawns as Array).is_empty()
    var rows: Array = m.grid
    var n := rows.size()
    var cell := float(m.cell)
    var origin := Vector2(float(m.origin[0]), float(m.origin[1]))
    var to_cell := func(x: float, y: float) -> Vector2i: return Vector2i(floori((x - origin.x) / cell), floori((y - origin.y) / cell))
    var open := func(p: Vector2i) -> bool: return p.x >= 0 and p.y >= 0 and p.x < n and p.y < n and str(rows[p.y])[p.x] == "."
    var starts: Array = (m.entrances as Array).map(func(e: Array) -> Vector2i: return to_cell.call(float(e[0]), float(e[1])))
    for stair in m.get("stairs", []):
        if str(stair.dir) == "up":
            starts.append(to_cell.call(float(stair.rect[0]) + 1.0, float(stair.rect[1]) + 1.0))
    if starts.is_empty():
        starts.append(Vector2i(n / 2, n / 2))
    if not open.call(starts[0]):
        return false
    var seen := {starts[0]: true}
    var queue: Array = [starts[0]]
    while not queue.is_empty():
        var p: Vector2i = queue.pop_back()
        for d in [Vector2i.LEFT, Vector2i.RIGHT, Vector2i.UP, Vector2i.DOWN]:
            var q: Vector2i = p + d
            if not seen.has(q) and open.call(q):
                seen[q] = true
                queue.append(q)
    var points: Array = starts.duplicate()
    for s in m.spawns + m.get("residents", []):
        points.append(to_cell.call(float(s.position[0]), float(s.position[1])))
    for b in m.get("buildings", []):  # every building's floor is reachable through its door
        points.append(to_cell.call(float(b.floor[0]), float(b.floor[1])))
    for stair in m.get("stairs", []):
        points.append(to_cell.call(float(stair.rect[0]) + 1.0, float(stair.rect[1]) + 1.0))
    return points.all(func(p: Vector2i) -> bool: return seen.has(p))

func _run() -> void:
    GMRegions.region_root = ROOT
    _check(GMRegions.load_rules().ok, "the bundled rules load")
    var rules: Dictionary = GMRegions.rules
    _check(not GMRegionGenerator.validate_rules({"region_size": 100, "cell": 32, "biomes": {}}).is_empty(), "bad rules are refused")

    # ---- generation
    var a := GMRegionGenerator.generate(SEED, Vector2i(2, -1), rules)
    var b := GMRegionGenerator.generate(SEED, Vector2i(2, -1), rules)
    _check(not a.is_empty() and JSON.stringify(a) == JSON.stringify(b), "the same seed and region give the same manifest")
    _check(JSON.stringify(a) != JSON.stringify(GMRegionGenerator.generate(SEED + 1, Vector2i(2, -1), rules)), "another seed gives another region")
    var kinds := {}
    var biomes := {}
    var all_sound := true
    var spawns := 0
    for y in range(-3, 4):
        for x in range(-3, 4):
            var m := GMRegionGenerator.generate(SEED, Vector2i(x, y), rules)
            if m.is_empty() or not _sound(m):
                all_sound = false
                print("  unsound: %d,%d" % [x, y])
                continue
            kinds[m.kind] = true
            biomes[m.biome] = true
            spawns += (m.spawns as Array).size()
    _check(all_sound, "49 regions: entrances connect and every spawn is reachable")
    _check(kinds.has("dungeon") and kinds.has("overworld"), "both overworld chunks and dungeons appear")
    _check(biomes.size() >= 2 and spawns > 0, "biomes vary and regions hold encounters and loot")
    _check(GMRegionGenerator.generate(SEED, Vector2i(0, 0), rules).kind == "overworld", "the start region is never a dungeon")
    var dungeon := {}
    for x in range(-6, 7):
        var m := GMRegionGenerator.generate(SEED, Vector2i(x, 5), rules)
        if m.kind == "dungeon":
            dungeon = m
            break
    _check(not dungeon.is_empty() and not (dungeon.rooms as Array).is_empty() and not (dungeon.doors as Array).is_empty(), "dungeons have rooms and doorways")

    # ---- settlements and roads
    var town := GMRegionGenerator.generate(SEED, Vector2i(0, 0), rules)
    var bld: Array = town.get("buildings", [])
    var slots: Array = town.get("residents", [])
    _check(bool(town.settlement) and bld.size() >= 3 and _sound(town), "the start region is a settlement whose buildings and people are reachable")
    _check((town.roads as Array).size() == 4 and not str(town.place_name).is_empty(), "a settlement has streets to every edge and a name")
    var homed := true
    for slot in slots:
        if str(slot.building).is_empty():
            continue
        var floor_rect: Array = bld.filter(func(b: Dictionary) -> bool: return b.id == slot.building)[0].floor
        homed = homed and Rect2(float(floor_rect[0]), float(floor_rect[1]), float(floor_rect[2]), float(floor_rect[3])).has_point(Vector2(float(slot.position[0]), float(slot.position[1])))
    _check(homed and slots.any(func(r: Dictionary) -> bool: return str(r.building).is_empty()), "residents stand inside their building, and some walk the street")
    _check(slots.all(func(r: Dictionary) -> bool: return r.npc == null and not str(r.scene).is_empty() and not str(r.template).is_empty()), "every slot names a template and a fallback it can spawn")
    _check(slots.any(func(r: Dictionary) -> bool: return r.role == "guard" and r.blueprint == "guard_patrol") and slots.any(func(r: Dictionary) -> bool: return r.blueprint == "townsperson"), "a slot spawns its template's blueprint")
    var door_ids: Array = (town.doors as Array).map(func(d: Dictionary) -> String: return str(d.id))
    _check(bld.all(func(b: Dictionary) -> bool: return door_ids.has(str(b.door))), "every building door is a real door")
    var hamlets := 0
    for x in range(-8, 9):
        var m := GMRegionGenerator.generate(SEED, Vector2i(x, 9), rules)
        hamlets += 1 if bool(m.get("settlement", false)) else 0
    _check(hamlets < 6, "hamlets stay rare in the wild (%d of 17)" % hamlets)
    var road := GMRegionGenerator.generate(SEED, Vector2i(4, 9), rules, {"roads": ["n", "e"]})
    _check(road.kind == "overworld" and (road.roads as Array).map(func(r: Dictionary) -> String: return r.dir) == ["n", "e"] and _sound(road), "a lore road crosses the region to its edges and is never a dungeon")

    # ---- terrain, landmarks, levels
    var opposite := {"n": "s", "s": "n", "w": "e", "e": "w"}
    var seas := 0
    var coasts := 0
    var river_regions := 0
    var landmarks := {}
    var deep: Dictionary = {}
    var terrain_sound := true
    var seams := true
    var mountains := true
    for y in range(-8, 9):
        for x in range(-8, 9):
            var c := Vector2i(x, y)
            var tc := GMRegionGenerator.terrain_context(SEED, c, rules)
            var m := GMRegionGenerator.generate(SEED, c, rules, {}, tc)
            if m.is_empty() or not _sound(m):
                terrain_sound = false
                print("  unsound terrain: %d,%d" % [x, y])
                continue
            seas += 1 if m.kind == "sea" else 0
            coasts += 1 if not (m.coast as Array).is_empty() else 0
            river_regions += 1 if not (m.rivers as Array).is_empty() else 0
            if m.kind != "sea" and (m.entrances as Array).size() != 4 - (m.coast as Array).size():
                seams = false
            for d in m.coast:  # the sea really lies there
                seams = seams and bool(GMRegionGenerator.terrain_context(SEED, c + GMRegionGenerator.DIRS[d], rules).sea)
            for d in m.rivers:  # the river goes on in the next region, or meets the sea
                var next := GMRegionGenerator.terrain_context(SEED, c + GMRegionGenerator.DIRS[d], rules)
                seams = seams and (bool(next.sea) or (next.rivers as Array).has(opposite[d]))
            if m.kind != "sea" and float(m.elevation) >= float(rules.terrain.mountain_level):
                mountains = mountains and m.biome == rules.terrain.mountain_biome
            if not (m.landmark as Dictionary).is_empty():
                landmarks[str(m.landmark.kind)] = m
            if int(m.get("below", 0)) > 0 and deep.is_empty():
                deep = m
    _check(terrain_sound, "289 regions with terrain: every one is sound")
    _check(seas > 0 and coasts > 0 and river_regions > 0, "the sea, coasts, and rivers appear (%d sea, %d coast, %d river)" % [seas, coasts, river_regions])
    _check(seams, "coasts face real sea, rivers continue across seams, and a coast has no entrance")
    _check(mountains, "high regions take the mountain biome")
    _check(landmarks.size() >= 2, "landmarks of several kinds appear: %s" % ", ".join(landmarks.keys()))
    var start_terrain := GMRegionGenerator.terrain_context(SEED, Vector2i.ZERO, rules)
    _check(not bool(start_terrain.sea) and not bool(GMRegionGenerator.terrain_context(SEED, Vector2i(2, -2), rules).sea), "the start area is always land")
    var forced := GMRegionGenerator.terrain_context(SEED, Vector2i(40, 40), rules, {Vector2i(40, 40): true})
    _check(not bool(forced.sea), "lore land is never sea")
    _check(not deep.is_empty() and (deep.stairs as Array).size() == 1 and deep.stairs[0].dir == "down", "a region with levels below has stairs down")
    if not deep.is_empty():
        var dc := Vector2i(int(deep.region[0]), int(deep.region[1]))
        var level := GMRegionGenerator.generate_level(SEED, dc, 1, int(deep.below), rules)
        var again := GMRegionGenerator.generate_level(SEED, dc, 1, int(deep.below), rules)
        _check(not level.is_empty() and JSON.stringify(level) == JSON.stringify(again) and _sound(level), "a level is seeded, closed, and sound")
        var dirs: Array = (level.stairs as Array).map(func(st: Dictionary) -> String: return st.dir)
        _check(dirs.has("up") and dirs.has("down") == (int(deep.below) > 1) and str(level.key).ends_with("_d1"), "a level has stairs up, and down unless it is the lowest")
        _check((level.spawns as Array).all(func(sp: Dictionary) -> bool: return str(sp.id).contains("_d1_")) and (level.doors as Array).all(func(d: Dictionary) -> bool: return str(d.id).contains("_d1_")), "level ids never clash with the surface")
        var bottom := GMRegionGenerator.generate_level(SEED, dc, int(deep.below), int(deep.below), rules)
        _check((bottom.stairs as Array).size() == 1, "the lowest level has no stairs down")

    # ---- streaming
    world = Node2D.new()
    world.name = "World"
    add_child(world)
    focus = Node2D.new()
    focus.position = Vector2(512, 512)
    world.add_child(focus)
    _check(not GMRegions.start(world, focus, "../bad", SEED).ok, "unsafe world ids are refused")
    _check(GMRegions.start(world, focus, "test_world", SEED).ok, "streaming starts")
    _check(GMRegions.loaded_keys().size() == 9 and GMRegions.is_loaded(Vector2i(-1, -1)) and GMRegions.is_loaded(Vector2i(1, 1)), "the 3x3 regions around the focus load")
    var path := GMRegions.manifest_path(Vector2i(0, 0))
    _check(FileAccess.file_exists(path) and bool(GMRegions.get_manifest(Vector2i(0, 0)).visited), "manifests are frozen on disk and marked visited")
    _check(_loaded_events.size() == 9 and _loaded_events.all(func(e: Dictionary) -> bool: return bool(e.first_visit)), "region.loaded events report first visits")
    var walls := 0
    for key in GMRegions.loaded_keys():
        walls += (GMRegions.manifest_of(key).walls as Array).size() + GMRegions.doors_of(GMRegions.manifest_of(key)).filter(func(d: Dictionary) -> bool: return d.locked).size()
    _check(GMAgents.pathfinder._obstacles.size() == walls and GMAgents.pathfinder.bounds == Rect2(-1024, -1024, 3072, 3072), "walls and locked doors become pathfinder obstacles within the loaded bounds")

    # Frozen: changing the rules never changes a region that exists.
    var before := FileAccess.get_file_as_string(path)
    for id in GMRegions.rules.biomes:
        GMRegions.rules.biomes[id]["ground"] = "#ff00ff"
    GMRegions.unload_region("r_0_0")
    GMRegions.load_region(Vector2i(0, 0))
    _check(FileAccess.get_file_as_string(path) == before and GMRegions.manifest_of("r_0_0").ground != "#ff00ff", "a frozen region ignores later rule changes")
    GMRegions.load_rules()

    # Stash: an unloaded entity keeps its state; a destroyed one stays gone.
    var pick: Node2D = null
    var pick_region := ""
    var gone_id := ""
    for key in GMRegions.loaded_keys():
        for spawn in GMRegions.manifest_of(key).spawns:
            var node := GMWorld._find_persistent(str(spawn.id)) as Node2D
            if node == null:
                continue
            if pick == null and spawn.blueprint == "guard_patrol" and key != "r_0_0":
                pick = node
                pick_region = key
            elif gone_id.is_empty() and key != pick_region:
                gone_id = str(spawn.id)
    _check(pick != null and not gone_id.is_empty(), "loaded regions spawn their entities")
    if pick == null or gone_id.is_empty():
        return
    var pick_id := str(pick.get_meta("gm_save_id"))
    var health := pick.get_node("RuntimeComponents").get_component_by_type("health") as GMHealthComponent
    health.apply_damage(13.0)
    var hp := health.current_health
    pick.global_position += Vector2(20, 0)
    GMWorld.despawn_entity(gone_id)
    await get_tree().process_frame
    var spot := pick.global_position  # its AI keeps patrolling until the region unloads
    focus.position = Vector2(512 + 1024 * 4, 512)
    GMRegions.update()
    _check(not GMRegions.is_loaded(Vector2i(0, 0)) and GMRegions.is_loaded(Vector2i(4, 0)) and GMRegions.loaded_keys().size() <= 25, "moving away unloads far regions and loads near ones")
    _check(GMWorld._find_persistent(pick_id) == null and not GMWorld.destroyed_ids.has(pick_id), "an unloaded entity leaves the world without being destroyed")
    var far_walls := 0
    for key in GMRegions.loaded_keys():
        far_walls += (GMRegions.manifest_of(key).walls as Array).size() + GMRegions.doors_of(GMRegions.manifest_of(key)).filter(func(d: Dictionary) -> bool: return d.locked).size()
    _check(GMAgents.pathfinder._obstacles.size() == far_walls, "unloading removes its obstacles")
    focus.position = Vector2(512, 512)
    GMRegions.update()
    var back := GMWorld._find_persistent(pick_id) as Node2D
    var back_health := back.get_node("RuntimeComponents").get_component_by_type("health") as GMHealthComponent if back != null else null
    _check(back != null and back.global_position.distance_to(spot) < 1.0 and is_equal_approx(back_health.current_health, hp), "reloading restores its position and health")
    _check(GMWorld._find_persistent(gone_id) == null, "a destroyed entity is not respawned")
    _check(not bool(_loaded_events[-1].first_visit), "returning is not a first visit")

    # ---- checkpoints keep the loaded set and the stash
    var spot_before_checkpoint := (GMWorld._find_persistent(pick_id) as Node2D).global_position
    _check(await _checkpoint() == "completed", "checkpoint while streaming")
    var cp: Dictionary = _info
    var saved := GMRegions.loaded_keys()
    focus.position = Vector2(512 - 1024 * 5, 512)
    GMRegions.update()
    _check(not GMRegions.is_loaded(Vector2i(0, 0)), "moved away before restore")
    _check(GMCheckpoints.restore_checkpoint(str(cp.id)), "restore")
    _check(GMRegions.loaded_keys() == saved, "the loaded regions come back")
    var restored := GMWorld._find_persistent(pick_id) as Node2D
    _check(restored != null and restored.global_position.distance_to(spot_before_checkpoint) < 8.0, "their entities come back once, with state")
    var ids := {}
    var dupes := 0
    for node in get_tree().get_nodes_in_group("gm_persistent"):
        var id := str(node.get_meta("gm_save_id", ""))
        dupes += 1 if ids.has(id) else 0
        ids[id] = true
    _check(dupes == 0, "no entity is duplicated by the restore")

    # ---- residents in the world
    var home: Dictionary = GMRegions.manifest_of("r_0_0")
    var first: Dictionary = home.residents[0]
    var person := GMWorld._find_persistent(str(first.id)) as Node2D
    var look: Variant = person.get_node("RuntimeComponents").get_component_by_type("appearance") if person != null else null
    _check(person != null and look != null and not (first.appearance as Dictionary).is_empty(), "a resident spawns wearing the look frozen in its slot")
    var tags: Dictionary = GMRegions.rules._templates[str(first.template)].tags
    _check(GMAppearance.validate(first.appearance, tags).is_empty(), "the look fits the slot template's tags")
    var context: Dictionary = person.get_meta("gm_blueprint_context") if person != null else {}
    _check(str(context.get("role", "")) == str(first.role) and str(context.get("name", "")) == str(first.name), "a resident carries its role and name")
    var inside: Dictionary = GMRegions.building_at(Vector2(float(first.position[0]), float(first.position[1])))
    _check(str(inside.get("id", "")) == str(first.building) or str(first.building).is_empty(), "the region knows which building a point is in")
    var spot_seen: Dictionary = GMAgents.nearby(person) if person != null else {}
    _check(str(spot_seen.get("region", {}).get("building", {}).get("id", "")) == str(first.building) or str(first.building).is_empty(), "an agent's view names the building it stands in")
    # A slot filled by region_populate spawns that character: its name and its sheet.
    var filled := (home.duplicate(true) as Dictionary)
    var slot2: Dictionary = filled.residents[0]
    slot2["npc"] = {"npc_id": "townsfolk_42", "name": "Wenna Hale", "blueprint_id": "townsperson",
        "components": {"sheet": {"system_id": "heroic_fantasy", "attributes": {"STR": 9}, "skills": {}, "trackers": {}, "checks": {}, "skill_attributes": {}}}}
    var as_spawn: Dictionary = GMRegions._resident_spawn(slot2)
    _check(as_spawn.name == "Wenna Hale" and as_spawn.npc_id == "townsfolk_42" and as_spawn.overrides.has("sheet") and as_spawn.overrides.has("appearance"), "a filled slot spawns its generated character")
    slot2.npc.blueprint_id = "no_such_blueprint"
    _check(GMRegions._resident_spawn(slot2).blueprint == str(slot2.blueprint), "a character whose blueprint is gone falls back to the slot's")

    # ---- stairs: down to a level and back, through a checkpoint
    var stair_region := Vector2i(99, 99)
    for y in range(-6, 7):
        for x in range(-6, 7):
            if stair_region.x == 99 and not (GMRegions.get_manifest(Vector2i(x, y)).get("stairs", []) as Array).is_empty():
                stair_region = Vector2i(x, y)
    _check(stair_region.x != 99, "some region near the start has stairs")
    if stair_region.x != 99:
        focus.position = Vector2(stair_region) * 1024.0 + Vector2(512, 512)
        GMRegions.update()
        var down: Dictionary = GMRegions.manifest_of(GMRegionGenerator.key_of(stair_region)).stairs[0]
        _check(not GMRegions.use_stairs(str(down.id), focus).ok, "stairs out of reach are refused")
        var stranger := Node2D.new()
        world.add_child(stranger)
        stranger.global_position = Vector2(float(down.rect[0]), float(down.rect[1]))
        _check(not GMRegions.use_stairs(str(down.id), stranger).ok, "only the player takes the stairs")
        stranger.queue_free()
        focus.global_position = Vector2(float(down.rect[0]) + 16.0, float(down.rect[1]) + 40.0)
        _check(GMRegions.stairs_near(focus.global_position, 60.0).size() >= 1, "stairs_near finds them")
        var went := GMRegions.use_stairs(str(down.id), focus)
        var level_key := GMRegionGenerator.level_key(stair_region, 1)
        _check(went.ok and GMRegions.loaded_keys() == [level_key] and GMRegions.level_depth == 1, "going down loads only the level")
        _check(GMRegions.key_at(focus.global_position) == level_key and str(GMRegions.manifest_of(level_key).grid[floori((focus.global_position.y - float(GMRegions.manifest_of(level_key).origin[1])) / 32.0)])[floori((focus.global_position.x - float(GMRegions.manifest_of(level_key).origin[0])) / 32.0)] == ".", "the player arrives on open floor beside the stairs up")
        var level_entities := GMRegions._entities_of(level_key)
        _check(level_entities.size() == (GMRegions.manifest_of(level_key).spawns as Array).size(), "the level's encounters and loot spawn")
        var surface_gone := GMWorld._find_persistent(pick_id) == null
        _check(surface_gone, "the surface's entities are stashed while below")
        _check(await _checkpoint() == "completed", "checkpoint on a level")
        var below_cp: Dictionary = _info
        var up: Dictionary = GMRegions.stairs_near(focus.global_position, 80.0)[0]
        _check(str(up.dir) == "up" and GMRegions.use_stairs(str(up.id), focus).ok and GMRegions.level_depth == 0, "the stairs up return to the surface")
        _check(GMRegions.loaded_keys().size() == 9 and GMRegions.is_loaded(stair_region), "the surface streams again around the stairs")
        _check(GMCheckpoints.restore_checkpoint(str(below_cp.id)) and GMRegions.level_depth == 1 and GMRegions.loaded_keys() == [level_key], "a restore puts the player back on the level")
        up = GMRegions.stairs_near(focus.global_position, 80.0)[0]
        GMRegions.use_stairs(str(up.id), focus)
        _check(GMRegions.level_depth == 0, "and back up again")

    # ---- NPC bodies stop at walls and closed doors
    focus.position = Vector2(512, 512)
    GMRegions.update()
    await get_tree().physics_frame
    var home_town: Dictionary = GMRegions.manifest_of("r_0_0")
    var house: Dictionary = home_town.buildings[0]
    var hr := Rect2(float(house.rect[0]), float(house.rect[1]), float(house.rect[2]), float(house.rect[3]))
    var bumper: Node2D = load("res://scenes/guard.tscn").instantiate()
    world.add_child(bumper)
    (bumper.get_node("RuntimeComponents") as GMEntityRuntime).configure_from_entity({"components": [
        {"type": "movement", "component_id": "movement", "values": {"speed": 200}}]})
    var side := Vector2(hr.position.x - 40.0, hr.position.y + 6.0)  # beside the wall, away from the door
    bumper.global_position = side
    var walk := bumper.get_node("RuntimeComponents").get_component_by_type("movement") as GMMovementComponent
    for i in 40:
        walk.move_direction(Vector3(1, 0, 0), 1.0 / 60.0)
        await get_tree().physics_frame
    _check(not hr.grow(-1.0).has_point(bumper.global_position) and bumper.global_position.x > side.x + 10.0, "an NPC walks up to a wall and stops there")
    for i in 30:
        walk.move_direction(Vector3(1, 0.4, 0), 1.0 / 60.0)
        await get_tree().physics_frame
    _check(bumper.global_position.y > side.y + 10.0 and not hr.grow(-1.0).has_point(bumper.global_position), "pushing at an angle slides along the wall")
    walk.collision_radius = 0.0
    for i in 60:
        walk.move_direction(Vector3(1, 0, 0), 1.0 / 60.0)
        await get_tree().physics_frame
    _check(bumper.global_position.x > hr.position.x + 20.0, "with collision_radius 0 it passes through, as before")
    bumper.queue_free()

    # ---- entities unload with the region they stand in, wherever they came from
    focus.position = Vector2(512, 512)
    GMRegions.update()
    await get_tree().physics_frame
    var traveler_id := ""
    for spawn in GMRegions.manifest_of("r_1_0").spawns:
        if GMWorld._find_persistent(str(spawn.id)) != null and spawn.blueprint == "guard_patrol":
            traveler_id = str(spawn.id)
            break
    _check(not traveler_id.is_empty(), "a guard lives in region 1,0")
    if not traveler_id.is_empty():
        var traveler := GMWorld._find_persistent(traveler_id) as Node2D
        var away := Vector2(2 * 1024 + 512, 512)
        traveler.global_position = away
        GMRegions._sweep()
        _check(GMWorld._find_persistent(traveler_id) == null and GMRegions._stash_at.get(traveler_id, "") == "r_2_0", "a guard that walks out of every loaded region waits in the stash of the region it reached")
        focus.position = Vector2(2 * 1024 + 512, 512)
        GMRegions.update()
        var returned := GMWorld._find_persistent(traveler_id) as Node2D
        _check(returned != null and returned.global_position.distance_to(away) < 1.0, "it comes back when that region loads, where it stood")
        focus.position = Vector2(5 * 1024 + 512, 512)
        GMRegions.update()
        _check(GMRegions._stash_at.get(traveler_id, "") == "r_2_0" and not (GMRegions._stash.get("r_1_0", {}) as Dictionary).has(traveler_id), "unloading stashes it with the region it stands in, not its home")
        focus.position = Vector2(512, 512)
        GMRegions.update()
        _check(GMRegions.is_loaded(Vector2i(1, 0)) and GMWorld._find_persistent(traveler_id) == null, "its home region loads without a duplicate")
        focus.position = Vector2(2 * 1024 + 512, 512)
        GMRegions.update()
        var copies := get_tree().get_nodes_in_group("gm_persistent").filter(func(n: Node) -> bool: return str(n.get_meta("gm_save_id", "")) == traveler_id)
        _check(copies.size() == 1, "and exactly one of it is back once both regions are loaded")
        focus.position = Vector2(512, 512)
        GMRegions.update()

    # ---- the world map
    var map := GMRegions.map_data(6)
    _check((map.cells as Array).size() >= 9 and map.depth == 0 and (map.cells as Array).all(func(cell: Dictionary) -> bool: return cell.has("ground") and cell.has("roads")), "the map lists visited regions around the player")
    _check(GMRegions.map_legend().contains("regions explored"), "the map legend says how much is explored")
    _check(GMUI.open_screen("world_map") and GMUI.is_open("world_map"), "the world map screen opens")
    var view := GMUI.get_tree().root.find_children("*", "GMWorldMap", true, false)
    await get_tree().process_frame
    _check(not view.is_empty() and not (view[0].data as Dictionary).is_empty(), "the map view has data to draw")
    GMUI.close_screen()

    # ---- pregeneration leaves regions unvisited
    _check(GMRegions.pregenerate(Vector2i(10, 10), Vector2i(11, 11)) == 4 and not bool(GMRegions.get_manifest(Vector2i(10, 10)).visited), "pregenerated regions are frozen but unvisited")

    # ---- the demo scene streams on its own
    GMRegions.stop()
    world.queue_free()
    var demo: Node2D = load("res://scenes/open_world.tscn").instantiate()
    GMRegions.region_root = ROOT
    add_child(demo)
    await get_tree().physics_frame
    _check(GMRegions.loaded_keys().size() == 9 and GMRegions.world_id == "open_world", "the open world demo streams around its player")
    demo.player.global_position = Vector2(512 + 2048, 512)
    await get_tree().physics_frame
    await get_tree().physics_frame
    _check(GMRegions.is_loaded(Vector2i(3, 0)) and not GMRegions.is_loaded(Vector2i(-1, 0)), "walking streams new regions in")
    var caches: Array = get_tree().get_nodes_in_group("gm_persistent").filter(func(n: Node) -> bool:
        return n is Node2D and str(n.get_meta("gm_blueprint_context", {}).get("blueprint_id", "")) == "loot_cache")
    if caches.is_empty():
        _check(false, "a loaded region holds a loot cache")
    else:
        var cache: Node2D = caches[0]
        var held := GMItems._comp(cache, "inventory") as GMInventoryComponent
        _check(held != null and held.items.is_empty() and not held.filled, "a loot cache is a container, filled on first opening")
        _check(demo.open_container(cache) and GMUI.is_open("container") and not held.items.is_empty(), "opening it shows its loot beside the pack")
        var loot_seen := held.items.duplicate(true)
        GMUI.close_screen("container")
        demo.open_container(cache)
        _check(held.items == loot_seen, "it fills only once")
        var got: Dictionary = loot_seen[0]
        _check(not got.has("item_level") or int(got.item_level) == GMItems.level_for_key(GMRules.module("items", "fantasy_items"), GMRegions.key_at(cache.global_position)), "at the item level of its region")
        var pack := GMItems._comp(demo.player, "inventory") as GMInventoryComponent
        var had := pack.items.size()
        _check(GMGear.take_all().ok and held.items.is_empty() and pack.items.size() > had, "take all moves the loot into the pack: %s" % GMGear.message)
        GMUI.close_screen("container")
    var raider: Array = get_tree().get_nodes_in_group("gm_persistent").filter(func(n: Node) -> bool:
        return n is Node2D and str(n.get_meta("gm_blueprint_context", {}).get("blueprint_id", "")) == "guard_patrol")
    if not raider.is_empty():
        var fell_at: Vector2 = raider[0].global_position
        var rid := str(raider[0].get_meta("gm_save_id", ""))
        demo.fall(raider[0])
        await get_tree().process_frame
        var corpse := GMWorld._find_persistent("corpse_" + rid) as Node2D
        _check(corpse != null and corpse.global_position == fell_at and not (GMItems._comp(corpse, "inventory") as GMInventoryComponent).items.is_empty(), "a fallen raider leaves a corpse with its loot")
    demo.queue_free()
    await get_tree().process_frame
    _check(GMRegions.loaded_keys().is_empty(), "leaving the scene stops streaming")
    _finished = true
