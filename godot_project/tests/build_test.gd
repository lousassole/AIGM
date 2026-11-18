extends Node
## Headless test: building (docs/BUILDING.md). Placement on the grid with reasons, materials and tools, timed
## building, blocking walls, doors, crates, beds, fire pits and workbenches, enchanting tables as stations,
## bashing, repairing, dismantling with salvage, saves, the build screen, agents, and the switch.
## Run: godot --headless --path godot_project res://tests/build_test.tscn

const ROOT := "user://build_test"
const SEED := 8812
var failures: Array[String] = []
var world: Node2D
var events: Array = []
var _finished := false

func _check(condition: bool, label: String) -> void:
    if condition:
        print("PASS  %s" % label)
    else:
        print("FAIL  %s" % label)
        failures.append(label)

func _ready() -> void:
    GMClock.running = false
    GMEvents.event_published.connect(func(n: StringName, p: Dictionary) -> void: events.append({"name": String(n), "payload": p}))
    var pid := "t_build_%d" % (Time.get_ticks_usec() % 1000000)
    GMProfiles.create_profile(pid, "Build Test")
    GMProfiles.set_active(pid)
    await _run()
    _check(_finished, "the test ran to the end")
    GMRegions.stop()
    GMRegions.region_root = "res://content/regions"
    GMRegions.lore_root = "res://content/lore"
    GMProfiles.delete_profile(pid, true)
    GMFileUtil.remove_dir_recursive(ROOT)
    print("---")
    print("%d failure(s)" % failures.size())
    get_tree().quit(1 if not failures.is_empty() else 0)

func _comp(node: Node, kind: String) -> GMRuntimeComponent:
    return GMItems._comp(node, kind)

func _give(node: Node, base: String, count := 1) -> Dictionary:
    var item := GMItems.generate(GMCrafting.items_module_for(node), 20, "%s:%d" % [base, Time.get_ticks_usec()], base, [], "common")
    item["count"] = count
    GMItems.receive(node, item)
    return item

## A spot near the hero where the piece fits, or Vector2.INF.
func _spot(hero: Node2D, piece: String, facing := "n") -> Vector2:
    for ring in range(1, 4):
        for dy in range(-ring, ring + 1):
            for dx in range(-ring, ring + 1):
                var at := GMBuild.snap(hero, piece, hero.global_position + Vector2(dx, dy) * 32.0, facing)
                if GMBuild.problem(hero, piece, at, facing).is_empty():
                    return at
    return Vector2.INF

func _piece_at(at: Vector2, type: String) -> Dictionary:
    for o in GMRegions.objects_near(at, 4.0):
        if str(o.type) == type:
            return o
    return {}

func _run() -> void:
    GMRegions.region_root = ROOT.path_join("regions")
    GMRegions.lore_root = ROOT.path_join("no_lore")
    world = Node2D.new()
    add_child(world)
    var comps: Array = [
        {"type": "health", "component_id": "health", "values": {"max_health": 100, "current_health": 100}},
        {"type": "inventory", "component_id": "inventory", "values": {"grid": [40, 30]}},
        {"type": "effects", "component_id": "effects", "values": {"effects": []}},
        {"type": "faction", "component_id": "faction", "values": {"faction_id": "heroes", "relationships": {"raiders": "hostile"}}},
        {"type": "combat", "component_id": "combat", "values": {"attack_power": 30, "attack_range": 100, "attack_cooldown": 0.0, "targeting": "hostile"}},
        {"type": "sheet", "component_id": "sheet", "values": GMSheetComponent.values_for("heroic_fantasy", "warrior", 3,
            {"STR": 14, "DEX": 12, "CON": 12, "INT": 12, "WIS": 12, "CHA": 10}, {"crafting": 4, "survival": 3})}]
    var hero := GMWorld.spawn_entity("res://scenes/guard.tscn", world, "builder", {"components": comps}, {"blueprint_id": "test"}, {}) as Node2D
    hero.global_position = Vector2(512, 512)
    _check(GMRegions.start(world, hero, "build_world", SEED).ok, "the world streams")
    for i in 4:
        await get_tree().process_frame
    var inv := _comp(hero, "inventory") as GMInventoryComponent
    var was: Node = GMAgents.player
    GMAgents.player = hero

    # ---- placement and cost
    var at := _spot(hero, "plank_wall")
    _check(at != Vector2.INF, "a free spot near the builder")
    var r := GMBuild.start_build(hero, "plank_wall", at, "n", true)
    _check(not r.ok and str(r.detail).contains("smith"), "building needs its tools: %s" % str(r.detail))
    _give(hero, "smiths_hammer")
    r = GMBuild.start_build(hero, "plank_wall", at, "n", true)
    _check(not r.ok and str(r.detail).contains("Plank"), "and its materials: %s" % str(r.detail))
    _give(hero, "plank", 40)
    _give(hero, "nails", 60)
    _give(hero, "log", 10)
    _give(hero, "stone", 20)
    _give(hero, "branch", 20)
    var far := GMBuild.problem(hero, "plank_wall", GMBuild.snap(hero, "plank_wall", hero.global_position + Vector2(400, 0)), "n")
    _check(far == "too far", "too far away is refused")
    r = GMBuild.start_build(hero, "plank_wall", at, "n", true)
    var wall := _piece_at(at, "plank_wall")
    _check(r.ok and not wall.is_empty() and GMCrafting.count_of(inv, "plank") == 37, "a plank wall stands: %s" % str(r.detail))
    _check(GMRegions._object_bodies.has(str(wall.id)), "and blocks bodies and paths")
    _check(GMBuild.problem(hero, "plank_wall", at, "n") == "something is built there", "nothing else goes on it")
    _check(GMBuild.problem(hero, "floor", at, "n").is_empty() or GMBuild.problem(hero, "floor", at, "n") != "something is built there", "floors are a layer of their own")

    # ---- timed building
    var at2 := _spot(hero, "log_wall")
    _give(hero, "hatchet")
    r = GMBuild.start_build(hero, "log_wall", at2, "n")
    _check(r.ok and GMWork.jobs.has("builder"), "building takes time: %ss" % str(r.get("seconds", "")))
    GMWork.jobs["builder"]["seconds"] = 0.05
    for i in 30:
        await get_tree().process_frame
        if not GMWork.jobs.has("builder"):
            break
        await get_tree().create_timer(0.02).timeout
    _check(not _piece_at(at2, "log_wall").is_empty(), "and finishes when it is done")

    # ---- doors, crates, beds, fires, benches, tables
    var door_at := _spot(hero, "plank_door", "e")
    GMBuild.start_build(hero, "plank_door", door_at, "e", true)
    var door := _piece_at(door_at, "plank_door")
    _check(not door.is_empty() and not GMRegions.door(str(door.id)).is_empty() and bool(GMRegions.door(str(door.id)).locked) == false, "a built door is a door")
    hero.global_position = door_at + Vector2(0, 40)
    var opened := GMRegions.use_door(str(door.id), "open", hero)
    _check(opened.ok and bool(GMRegions.door(str(door.id)).open), "it opens: %s" % str(opened.detail))
    hero.global_position = Vector2(512, 512)
    var crate_at := _spot(hero, "crate")
    GMBuild.start_build(hero, "crate", crate_at, "n", true)
    var crate := _piece_at(crate_at, "crate")
    var holders := GMItems.containers_near(hero, 200.0).filter(func(n: Node) -> bool: return str(n.get_meta("gm_blueprint_context", {}).get("piece", "")) == str(crate.id))
    _check(not crate.is_empty() and holders.size() == 1, "a crate holds items")
    GMItems.receive(holders[0], {"id": "tooth", "name": "Tooth", "weight": 0.1})
    var refuse := GMWork.start(hero, "dismantle", "piece:%s" % crate.id, true)
    _check(not refuse.ok and str(refuse.detail).contains("empty"), "a full crate is not taken apart: %s" % str(refuse.detail))
    (_comp(holders[0], "inventory") as GMInventoryComponent).remove_item("tooth")
    var planks := GMCrafting.count_of(inv, "plank")
    var gone := GMWork.start(hero, "dismantle", "piece:%s" % crate.id, true)
    _check(gone.ok and GMCrafting.count_of(inv, "plank") == planks + 2 and _piece_at(crate_at, "crate").is_empty() and GMItems.containers_near(hero, 200.0).filter(func(n: Node) -> bool: return str(n.get_meta("gm_blueprint_context", {}).get("piece", "")) == str(crate.id)).is_empty(),
        "dismantled, it returns half its planks")
    var bed_at := _spot(hero, "bed")
    GMBuild.start_build(hero, "bed", bed_at, "n", true)
    _check(float(GMRest._names(hero).get("near_bed", 0.0)) == 1.0, "a bed nearby helps rest")
    var bench_at := _spot(hero, "workbench")
    GMBuild.start_build(hero, "workbench", bench_at, "n", true)
    var pit_at := _spot(hero, "fire_pit")
    GMBuild.start_build(hero, "fire_pit", pit_at, "n", true)
    var pit := _piece_at(pit_at, "fire_pit")
    _check(not _piece_at(bench_at, "workbench").is_empty() and not pit.is_empty(), "a workbench and a fire pit stand")
    _give(hero, "tinderbox")
    for i in 10:
        GMWork.start(hero, "light_fire", "object:%s" % pit.id, true)
        if bool(GMRegions.object_info(str(pit.id)).lit):
            break
    _check(bool(GMRegions.object_info(str(pit.id)).lit), "the fire pit lights like a campfire")
    _give(hero, "iron_ore", 20)
    var forged := false
    for i in 8:
        if bool(GMWork.start(hero, "forge_hatchet", "", true).ok):
            forged = true
            break
    _check(forged and GMCrafting.count_of(inv, "hatchet") >= 2, "by a fire and a workbench, a smith forges a hatchet")
    _give(hero, "arcane_dust", 3)
    _give(hero, "enchanters_stylus")
    var table_at := _spot(hero, "enchanting_table")
    var tr := GMBuild.start_build(hero, "enchanting_table", table_at, "n", true)
    _check(tr.ok and not GMCrafting.stations_near(hero, "enchanting").is_empty(), "an enchanting table is an enchanter: %s" % str(tr.detail))

    # ---- damage and repair
    var hp := float(GMRegions.object_info(str(wall.id)).hp)
    GMWork.start(hero, "bash", "piece:%s" % wall.id, true)
    var hurt := float(GMRegions.object_info(str(wall.id)).hp)
    _check(hurt < hp, "bashing damages a piece (%s -> %s)" % [hp, hurt])
    var before := GMCrafting.count_of(inv, "plank")
    var fixed := GMWork.start(hero, "repair_piece", "piece:%s" % wall.id, true)
    _check(fixed.ok and float(GMRegions.object_info(str(wall.id)).hp) > hurt and GMCrafting.count_of(inv, "plank") == before - 1, "repair costs a plank and mends it")
    for i in 20:
        if GMRegions.object_info(str(wall.id)).is_empty():
            break
        GMWork.start(hero, "bash", "piece:%s" % wall.id, true)
    _check(GMRegions.object_info(str(wall.id)).is_empty() and not GMRegions._object_bodies.has(str(wall.id))
        and events.any(func(e: Dictionary) -> bool: return e.name == "piece_destroyed"), "bashed to nothing, the wall falls and stops blocking")

    # ---- saves, the screen, agents, the switch
    var saved := GMRegions.capture()
    var log_wall := _piece_at(at2, "log_wall")
    _check((saved.objects as Dictionary).has(str(log_wall.id)) and str(saved.objects[log_wall.id].facing) == "n", "pieces ride in checkpoints")
    GMRegions.restore(saved)
    for i in 3:
        await get_tree().process_frame
    _check(not _piece_at(at2, "log_wall").is_empty() and GMRegions._object_bodies.has(str(log_wall.id)), "and come back, still blocking")
    _check(GMUI.open_screen("build") and GMBuild.piece_rows().size() == (GMBuild.module_for(hero).pieces as Dictionary).size(), "G lists every piece")
    GMBuild.choice = "fence"
    _check(GMBuild.detail_text().contains("hit points"), "with what each one does")
    GMUI.close_screen("build")
    GMAgents.player = was
    var state: Dictionary = GMAgents._state("builder")
    _check(state.has("build") and (state.build.can_build as Array).has("fence"), "agents see what they can build")
    var fence_at := _spot(hero, "fence")
    var a: Dictionary = GMAgents._execute(hero, "builder", "build", {"piece": "fence", "x": fence_at.x, "y": fence_at.y}, "agent")
    _check(bool(a.get("ok", false)), "agents build: %s" % str(a.get("detail", "")))
    var module := GMBuild.module_for(hero)
    module["enabled"] = false
    _check(GMBuild.module_for(hero).is_empty() and not GMBuild.start_build(hero, "fence", fence_at, "n", true).ok, "with construction off, nobody builds")
    module["enabled"] = true
    _finished = true
