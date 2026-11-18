extends Node
## Headless test: tools and world actions (docs/TOOLS.md). Objects placed by biome, tools by function, timed
## actions that moving cancels, yields, wear, depletion and regrowth, recipes, campfires and fire, doors (pick,
## barricade, pry), corpses, foraging by biome, tool bonuses and repairs, the work screen, agents, and saves.
## Run: godot --headless --path godot_project res://tests/work_test.tscn

const ROOT := "user://work_test"
const SEED := 7310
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
    var pid := "t_work_%d" % (Time.get_ticks_usec() % 1000000)
    GMProfiles.create_profile(pid, "Work Test")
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
    var item := GMItems.generate(GMCrafting.items_module_for(node), 20, "%s:%s:%d" % [node.name, base, Time.get_ticks_usec()], base, [], "common")
    if item.is_empty():
        item = GMItems.generate(GMCrafting.items_module_for(node), 20, "%s:%s" % [node.name, base], base)
    item["count"] = count
    GMItems.receive(node, item)
    return item

func _option(node: Node, action: String) -> Dictionary:
    for o in GMWork.options(node):
        if str(o.action) == action:
            return o
    return {}

func _find(type: String) -> Dictionary:
    for key in GMRegions._loaded:
        for o in (GMRegions._loaded[key].manifest as Dictionary).get("objects", []):
            if str(o.type) == type:
                return GMRegions.object_info(str(o.id))
    return {}

func _stand_at(node: Node2D, info: Dictionary) -> void:
    node.global_position = Vector2(float(info.position[0]), float(info.position[1])) + Vector2(10, 0)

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
        {"type": "combat", "component_id": "combat", "values": {"attack_power": 5, "attack_range": 100, "attack_cooldown": 0.0, "targeting": "hostile"}},
        {"type": "sheet", "component_id": "sheet", "values": GMSheetComponent.values_for("heroic_fantasy", "ranger", 3,
            {"STR": 14, "DEX": 12, "CON": 12, "INT": 12, "WIS": 14, "CHA": 10}, {"survival": 3, "athletics": 2, "crafting": 2, "sleight_of_hand": 3})}]
    var hero := GMWorld.spawn_entity("res://scenes/guard.tscn", world, "worker", {"components": comps}, {"blueprint_id": "test"}, {}) as Node2D
    hero.global_position = Vector2(512, 512)
    _check(GMRegions.start(world, hero, "work_world", SEED).ok, "the world streams")
    for i in 4:
        await get_tree().process_frame
    var sheet := _comp(hero, "sheet") as GMSheetComponent
    var inv := _comp(hero, "inventory") as GMInventoryComponent

    # ---- objects by biome
    var types := {}
    for key in GMRegions._loaded:
        for o in (GMRegions._loaded[key].manifest as Dictionary).get("objects", []):
            types[str(o.type)] = int(types.get(str(o.type), 0)) + 1
    _check(types.has("tree") and types.has("rock") and types.has("herb_patch"), "regions hold objects by biome: %s" % str(types))

    # ---- chopping: tools, yields, wear, depletion, regrowth
    var tree := _find("tree")
    _stand_at(hero, tree)
    var chop := _option(hero, "chop_tree")
    _check(not chop.is_empty() and not bool(chop.ok) and str(chop.why).contains("chop"), "without an axe, chopping is greyed out: %s" % str(chop.get("why", "")))
    var axe := _give(hero, "hatchet")
    _check(bool(_option(hero, "chop_tree").ok), "with a hatchet it can be done")
    var wear_before := int(inv.find_item(str(axe.uid)).durability.current)
    var r := GMWork.start(hero, "chop_tree", "object:%s" % tree.id, true)
    _check(r.ok and GMCrafting.count_of(inv, "log") >= 1 and GMCrafting.count_of(inv, "branch") >= 1, "chopping yields logs and branches: %s" % str(r.detail))
    _check(int(inv.find_item(str(axe.uid)).durability.current) == wear_before - 1, "and wears the hatchet")
    _check(int(GMRegions.object_info(str(tree.id)).uses) == int(tree.uses) - 1, "and wears the tree down")
    for i in int(tree.uses) - 1:
        GMWork.start(hero, "chop_tree", "object:%s" % tree.id, true)
    _check(str(GMRegions.object_info(str(tree.id)).type) == "stump", "a felled tree leaves a stump")
    GMClock.advance(73.0 * 60.0)
    _check(str(GMRegions.object_info(str(tree.id)).type) == "tree", "the stump grows back into a tree on the game clock")

    # ---- timed: moving cancels; time completes
    r = GMWork.start(hero, "chop_tree", "object:%s" % tree.id)
    _check(r.ok and GMWork.jobs.has("worker") and float(r.seconds) > 0.0, "chopping takes time: %ss" % str(r.get("seconds", "")))
    hero.global_position += Vector2(40, 0)
    await get_tree().process_frame
    _check(not GMWork.jobs.has("worker") and events.any(func(e: Dictionary) -> bool: return e.name == "work_cancelled" and e.payload.why == "moved"), "moving cancels it")
    _stand_at(hero, tree)
    var logs := GMCrafting.count_of(inv, "log")
    GMWork.start(hero, "chop_tree", "object:%s" % tree.id)
    GMWork.jobs["worker"]["seconds"] = 0.1
    for i in 20:
        await get_tree().process_frame
        if not GMWork.jobs.has("worker"):
            break
        await get_tree().create_timer(0.02).timeout
    _check(GMCrafting.count_of(inv, "log") > logs, "staying put finishes it")

    # ---- recipes, campfires, and fire
    var saw_row := _option(hero, "saw_planks")
    _check(not saw_row.is_empty() and not bool(saw_row.ok) and str(saw_row.why).contains("saw"), "recipes show what they lack: %s" % str(saw_row.get("why", "")))
    _give(hero, "saw")
    r = GMWork.start(hero, "saw_planks", "", true)
    _check(r.ok and GMCrafting.count_of(inv, "plank") >= 2, "a saw turns a log into planks: %s" % str(r.detail))
    _give(hero, "stone", 3)
    _give(hero, "branch", 8)
    r = GMWork.start(hero, "build_campfire", "ground", true)
    var fires := GMRegions.objects_near(hero.global_position, 40.0).filter(func(o: Dictionary) -> bool: return str(o.type) == "campfire")
    _check(r.ok and fires.size() == 1 and not bool(fires[0].lit), "stones and branches make a campfire")
    var fire_id := "object:%s" % str(fires[0].id)
    _check(str(_option(hero, "light_fire").why).contains("light"), "lighting it needs a tool that lights")
    _give(hero, "tinderbox")
    _check(is_equal_approx(GMItems.tool_bonus(hero, "survival"), 2.0), "a tinderbox adds 2 to survival")
    var lit := false
    for i in 8:
        GMWork.start(hero, "light_fire", fire_id, true)
        if bool(GMRegions.object_info(str(fires[0].id)).lit):
            lit = true
            break
    _check(lit, "the fire catches")
    _check(not _option(hero, "light_fire").is_empty() and not bool(_option(hero, "light_fire").ok), "a burning fire cannot be lit again")
    _check(float(GMRest._names(hero).get("near_fire", 0.0)) == 1.0 and float(GMRest._names(hero).get("tool_camp", 0.0)) == 1.0, "rest knows the fire and the tinderbox")
    _give(hero, "smiths_hammer")
    _give(hero, "iron_ore", 2)
    r = GMWork.start(hero, "make_nails", "", true)
    _check(r.ok and GMCrafting.count_of(inv, "nails") >= 4, "by the fire, a hammer forges nails: %s" % str(r.detail))
    _give(hero, "raw_meat", 1)
    _give(hero, "dirty_water", 1)
    var cooked := GMWork.start(hero, "cook_meat", "", true)
    var boiled := GMWork.start(hero, "boil_water", "", true)
    _check(cooked.ok and boiled.ok and GMCrafting.count_of(inv, "cooked_meat") == 1 and GMCrafting.count_of(inv, "clean_water") == 1, "the fire cooks meat and boils water (docs/NEEDS.md)")
    GMClock.advance(3.0 * 60.0)
    _check(not bool(GMRegions.object_info(str(fires[0].id)).lit) and not bool(_option(hero, "make_nails").ok), "the fire burns out and forging stops")

    # ---- doors: pick, barricade, pry
    var key := GMRegions.key_at(hero.global_position)
    var door_rect := Rect2(hero.global_position + Vector2(20, -16), Vector2(8, 32))
    GMRegions._add_door(key, {"id": "door_work", "rect": door_rect, "locked": true, "key": "nope"})
    _check(str(_option(hero, "pick_lock").why).contains("pick lock"), "picking a lock needs lockpicks")
    _give(hero, "lockpicks")
    var picked := false
    for i in 12:
        GMWork.start(hero, "pick_lock", "door:door_work", true)
        if not bool(GMRegions.door("door_work").locked):
            picked = true
            break
    _check(picked, "lockpicks open a locked door")
    r = GMWork.start(hero, "barricade", "door:door_work", true)
    _check(r.ok and bool(GMRegions.door("door_work").barricaded) and not GMRegions.use_door("door_work", "open", hero).ok, "planks and nails barricade it shut")
    var planks := GMCrafting.count_of(inv, "plank")
    r = GMWork.start(hero, "pry_barricade", "door:door_work", true)
    _check(r.ok and not bool(GMRegions.door("door_work").barricaded) and GMCrafting.count_of(inv, "plank") > planks, "prying it off gives back a plank")

    # ---- corpses and foraging
    var foe := GMWorld.spawn_entity("res://scenes/guard.tscn", world, "carcass", {"components": [{"type": "health", "component_id": "health", "values": {"max_health": 10, "current_health": 10}},
        {"type": "inventory", "component_id": "inventory", "values": {}}]}, {"blueprint_id": "test", "name": "a wolf"}, {}) as Node2D
    foe.global_position = hero.global_position + Vector2(0, 20)
    await get_tree().process_frame
    var corpse := GMItems.leave_corpse(foe, [{"id": "tooth", "name": "Tooth", "weight": 0.1}], world)
    foe.queue_free()
    await get_tree().process_frame
    _give(hero, "skinning_knife")
    var before: int = GMCrafting.ingredient_bases(GMCrafting.items_module_for(hero)).keys().reduce(func(n: int, b: String) -> int: return n + GMCrafting.count_of(inv, b), 0)
    r = GMWork.start(hero, "skin", "corpse:%s" % str(corpse.get_meta("gm_save_id", corpse.name)) if corpse != null else "", true)
    var after: int = GMCrafting.ingredient_bases(GMCrafting.items_module_for(hero)).keys().reduce(func(n: int, b: String) -> int: return n + GMCrafting.count_of(inv, b), 0)
    _check(r.ok and after > before, "butchering a corpse yields creature parts: %s" % str(r.detail))
    _check(str(_option(hero, "skin").why).contains("butchered"), "once")
    var patch := _find("herb_patch")
    _stand_at(hero, patch)
    r = GMWork.start(hero, "forage", "object:%s" % patch.id, true)
    var biome := GMWork._biome_at(hero)
    var herbs: Array = (r.get("yields", []) as Array)
    _check(r.ok and not herbs.is_empty(), "foraging finds herbs of the %s: %s" % [biome, str(r.detail)])

    # ---- tool bonuses, repair, the screen, agents, saves, the switch
    var blade := inv.find_item(str(axe.uid))
    blade.durability["current"] = 5
    var kits := GMCrafting.count_of(inv, "repair_kit")
    var fixed := {}
    for i in 15:  # the repair check can fail; a failed try costs nothing without a kit
        fixed = GMItems.repair(hero, str(axe.uid))
        if bool(fixed.ok):
            break
    _check(fixed.ok and int(inv.find_item(str(axe.uid)).durability.current) > 5 and GMCrafting.count_of(inv, "repair_kit") == kits, "a smith's hammer repairs without a kit: %s" % str(fixed.detail))
    var was: Node = GMAgents.player
    GMAgents.player = hero
    _check(GMUI.open_screen("work") and GMWork.option_rows().size() >= 5 and GMWork.option_rows().any(func(o: Dictionary) -> bool: return str(o.text).contains("(needs")),
        "F lists every action here, greyed ones with what they need")
    GMUI.close_screen("work")
    GMAgents.player = was
    var state: Dictionary = GMAgents._state("worker")
    _check(state.has("work") and not (state.work.can as Array).is_empty(), "agents see what they can do here")
    var a: Dictionary = GMAgents._execute(hero, "worker", "work", {"action": "make_whetstone", "target": ""}, "agent")
    _check(a.has("ok"), "agents work: %s" % str(a.get("detail", "")))
    var saved := GMRegions.capture()
    _check((saved.objects as Dictionary).has(str(tree.id)) and (saved.objects as Dictionary).has(str(fires[0].id)), "object changes ride in checkpoints")
    var module := GMWork.module_for(hero)
    module["enabled"] = false
    _check(GMWork.module_for(hero).is_empty() and GMWork.options(hero).is_empty(), "with the actions module off, there is no work")
    module["enabled"] = true
    _finished = true
