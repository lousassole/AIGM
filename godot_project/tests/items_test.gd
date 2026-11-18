extends Node
## Headless test: items. The shared cases (tests/fixtures/item_vectors.json, made by mcp_server/items.py)
## must come out the same here; then equipment, on-hit affixes, identification, durability, use, loot,
## the inventory screen, agents, and persistence.
## Run: godot --headless --path godot_project res://tests/items_test.tscn

var failures: Array[String] = []
var _finished := false
var _events: Array = []
var world: Node2D

func _check(condition: bool, label: String) -> void:
    if condition:
        print("PASS  %s" % label)
    else:
        print("FAIL  %s" % label)
        failures.append(label)

func _ready() -> void:
    GMEvents.event_published.connect(func(name: StringName, payload: Dictionary) -> void: _events.append([String(name), payload]))
    GMClock.running = false
    world = Node2D.new()
    add_child(world)
    await _run()
    _check(_finished, "the test ran to the end")
    print("---")
    print("%d failure(s)" % failures.size())
    get_tree().quit(1 if not failures.is_empty() else 0)

static func _same(a: Variant, b: Variant) -> bool:
    if (a is float or a is int) and (b is float or b is int):
        return absf(float(a) - float(b)) < 0.0001
    if a is Dictionary and b is Dictionary:
        if (a as Dictionary).size() != (b as Dictionary).size():
            return false
        for k in a:
            if not (b as Dictionary).has(k) or not _same(a[k], b[k]):
                return false
        return true
    if a is Array and b is Array:
        if (a as Array).size() != (b as Array).size():
            return false
        for i in (a as Array).size():
            if not _same(a[i], b[i]):
                return false
        return true
    return typeof(a) == typeof(b) and a == b

func _named(event: String) -> Array:
    return _events.filter(func(e: Array) -> bool: return e[0] == event)

func _run() -> void:
    # ---- the same answers as Python
    var vectors: Dictionary = GMFileUtil.read_json("res://tests/fixtures/item_vectors.json")
    var bad: Array = []
    var n := 0
    for case in vectors.cases:
        var module := GMRules.module("items", str(case.module))
        if case.has("item_levels"):
            for row in case.item_levels:
                if GMItems.item_level(module, float(row[0]), float(row[1])) != int(row[2]):
                    bad.append("item level %s" % str(row))
            continue
        n += 1
        var item := GMItems.generate(module, int(case.item_level), str(case.seed), str(case.base), case.kinds, str(case.tier))
        if not _same(item, case.item):
            bad.append("%s: %s\n   vs %s" % [case.seed, JSON.stringify(item), JSON.stringify(case.item)])
        elif not item.is_empty() and (not _same(GMItems.describe(item), case.text) or not _same(GMItems.describe(item.merged({"identified": true}, true)), case.text_identified)):
            bad.append("%s text: %s vs %s" % [case.seed, str(GMItems.describe(item)), str(case.text)])
    for b in bad.slice(0, 4):
        print("   ", b)
    _check(n > 50 and bad.is_empty(), "%d generated items and their descriptions match Python (%d differ)" % [n, bad.size()])
    bad.clear()
    for d in vectors.get("drops", []):
        var got := GMItems.drop(GMRules.module("items", str(d.module)), 12, str(d.seed), str(d.base))
        if not _same(got, d.items) or not _same(got.map(func(x: Dictionary) -> Array: return GMItems.describe(x)), d.text):
            bad.append("%s: %s vs %s" % [d.seed, JSON.stringify(got), JSON.stringify(d.items)])
    for b in bad.slice(0, 2):
        print("   ", b)
    _check(vectors.get("drops", []).size() > 50 and bad.is_empty(), "%d drops of worn pieces, pairs included, match Python (%d differ)" % [vectors.get("drops", []).size(), bad.size()])

    # ---- a character with gear
    var module := GMRules.module("items", "fantasy_items")
    _check(GMItems.level_for_key(module, "r_4_-2_d1") == GMItems.item_level(module, 4.0, 1.0) and GMItems.item_level(module, 4.0, 1.0) == 6, "item level grows with distance and depth")
    var hero := await _spawn("hero", 10.0)
    var foe := await _spawn("foe", 1.0)
    var combat := _comp(hero, "combat") as GMCombatComponent
    var inv := _comp(hero, "inventory") as GMInventoryComponent
    var fx := _comp(hero, "effects") as GMEffectsComponent
    var sheet := _comp(hero, "sheet") as GMSheetComponent
    var sword := _find(module, 6, "longsword", "legendary", func(it: Dictionary) -> bool:
        return (it.affixes as Array).any(func(a: Dictionary) -> bool: return a.effect == "fire_damage") and (it.affixes as Array).any(func(a: Dictionary) -> bool: return a.effect == "fortify_attack"))
    _check(not sword.is_empty() and not bool(sword.identified), "a legendary sword arrives unidentified")
    _check(GMItems.receive(hero, sword).ok and inv.equip(sword.uid).ok, "the hero takes and wears it")
    var base_add := float(((sword.get("modifiers", {}) as Dictionary).get("combat.attack_power", {}) as Dictionary).get("add", 0.0))  # d20 blades roll dice instead
    var bonus := float((sword.affixes as Array).filter(func(a: Dictionary) -> bool: return a.effect == "fortify_attack")[0].value)
    _check(is_equal_approx(combat.attack_power, 10.0 + base_add), "worn unidentified, only the blade counts (%s)" % combat.attack_power)
    var described := GMItems.describe(inv.find_item(sword.uid))
    _check(str(described[0]).begins_with("Unidentified") and described.has("Its properties are hidden until it is identified."), "and its properties are hidden")
    _check(GMItems.identify(hero, sword.uid, "magic").ok and is_equal_approx(combat.attack_power, 10.0 + base_add + bonus), "identified, its affixes work (%s)" % combat.attack_power)
    _check((sword.affixes as Array).all(func(a: Dictionary) -> bool: return sheet.known_items.has(a.id)), "the hero remembers what it learned")
    var foe_health := _comp(foe, "health") as GMHealthComponent
    var before := foe_health.current_health
    var on_hit := 0.0
    for a in sword.affixes:
        if a.trigger == "on_hit":
            on_hit += float(a.value)
    for i in 40:  # d20 blows may miss
        combat._cooldown_remaining = 0.0
        combat.attack(foe)
        if foe_health.current_health < before:
            break
    _check(before - foe_health.current_health >= on_hit + 1.0, "a blow adds the fire on hit (%s)" % (before - foe_health.current_health))
    _check(not _named("item_effect").is_empty(), "and reports it")
    _check(inv.unequip("main_hand").ok and is_equal_approx(combat.attack_power, 10.0) and not fx.has_effect("item:" + sword.uid), "taking it off removes its effects")
    inv.equip(sword.uid)

    # ---- knowledge, then skill
    var twin := _find(module, 6, "", "magic", func(it: Dictionary) -> bool:
        return not (it.affixes as Array).is_empty() and (it.affixes as Array).all(func(a: Dictionary) -> bool: return sheet.known_items.has(a.id)))
    var got := GMItems.receive(hero, twin)
    _check(got.ok and bool(inv.find_item(twin.uid).identified) and str(got.detail).contains("recognized"), "an item with known properties is recognized on sight")
    var deep := _find(module, 99, "", "legendary", func(it: Dictionary) -> bool: return not (it.affixes as Array).all(func(a: Dictionary) -> bool: return sheet.known_items.has(a.id)))
    var deep_uid := str(GMItems.receive(hero, deep).uid)
    var first_try := GMItems.identify(hero, deep_uid)
    var again := GMItems.identify(hero, deep_uid)
    _check(not first_try.ok and not again.ok and str(again.detail).contains("improve lore"), "a failed study waits for more skill: %s" % again.detail)
    sheet.skills["lore"] = int(sheet.skills.get("lore", 0)) + 1
    _check(not str(GMItems.identify(hero, deep_uid).detail).contains("already tried"), "a higher rank allows another try")
    var copy := GMItems.receive(hero, sword)
    _check(copy.ok and str(copy.uid) != str(sword.uid) and inv.find_item(str(copy.uid)).get("name") == sword.name, "a second copy of an item gets its own uid")
    inv.remove_item(str(copy.uid))
    var learned := 0
    var remembered := sheet.known_items.duplicate()
    for i in 8:
        sheet.known_items.clear()  # every success teaches; keep the easy items unknown
        var easy := _find(module, 1, "", "magic", func(it: Dictionary) -> bool: return not bool(it.identified) and not (it.affixes as Array).all(func(a: Dictionary) -> bool: return sheet.known_items.has(a.id)), i * 50)
        GMItems.receive(hero, easy)
        if GMItems.identify(hero, easy.uid).ok:
            learned += 1
        inv.remove_item(easy.uid)
    sheet.known_items = remembered
    _check(learned > 0 and not _named("check_made").is_empty(), "a lore check identifies easy items (%d of 8)" % learned)

    # ---- wear, breaking, repair
    GMItems.rng.seed = 7
    var worn: Dictionary = inv.find_item(sword.uid)
    var top := int(worn.durability.max)
    for i in 200:
        GMItems.wear(hero, worn)
    _check(int(worn.durability.current) < top and int(worn.durability.current) > top - 100, "use wears a weapon down (%d of %d)" % [int(worn.durability.current), top])
    worn.durability["current"] = 1
    while not GMItems.is_broken(worn):
        GMItems.wear(hero, worn)
    _check(not _named("item_broken").is_empty() and not fx.has_effect("item:" + sword.uid) and is_equal_approx(combat.attack_power, 10.0), "a broken weapon does nothing")
    var no_kit := GMItems.repair(hero, sword.uid)
    _check(not no_kit.ok and str(no_kit.detail).contains("Repair Kit"), "repairs need a kit: %s" % no_kit.detail)
    GMItems.receive(hero, GMItems.generate(module, 1, "kits", "repair_kit"))
    GMItems.receive(hero, GMItems.generate(module, 1, "kits2", "repair_kit"))
    _check(int(inv.find_item("repair_kit").count) == 2, "kits stack")
    var fixed := GMItems.repair(hero, sword.uid)
    _check(int(inv.find_item("repair_kit").get("count", 1)) == 1, "a repair uses a kit, whatever the outcome (%s)" % fixed.detail)
    var scroll := GMItems.generate(module, 3, "mend", "mending_scroll")
    GMItems.receive(hero, scroll)
    var mended := GMItems.use(hero, scroll.uid, sword.uid)
    _check(mended.ok and not GMItems.is_broken(inv.find_item(sword.uid)) and inv.find_item("mending_scroll").is_empty(), "a mending scroll repairs without a check: %s" % mended.detail)
    _check(fx.has_effect("item:" + sword.uid), "the mended weapon works again")
    var lasting := _find(module, 12, "", "", func(it: Dictionary) -> bool: return (it.affixes as Array).any(func(a: Dictionary) -> bool: return a.effect == "unbreakable"))
    lasting["identified"] = true
    GMItems.receive(hero, lasting)
    var stored := inv.find_item(lasting.uid)
    for i in 100:
        GMItems.wear(hero, stored)
    _check(not lasting.is_empty() and int(stored.durability.current) == int(stored.durability.max), "an unbreakable item never wears")
    inv.remove_item(lasting.uid)

    # ---- use and stacking
    var health := _comp(hero, "health") as GMHealthComponent
    health.apply_damage(50.0)
    var potions := GMItems.generate(module, 1, "pots", "healing_potion")
    potions["count"] = 3
    GMItems.receive(hero, potions)
    var weight_before := inv.current_weight()
    var hp := health.current_health
    _check(GMItems.use(hero, potions.uid).ok and health.current_health > hp and int(inv.find_item(potions.uid).count) == 2, "a potion heals and one is used")
    _check(is_equal_approx(weight_before - inv.current_weight(), 0.5), "a stack weighs per piece")
    var id_scroll := GMItems.generate(module, 1, "ids", "identify_scroll")
    GMItems.receive(hero, id_scroll)
    _check(not GMItems.use(hero, id_scroll.uid).ok, "an identify scroll needs a target")

    # ---- agents and the GM
    var hero_id := "hero"
    var spare := GMItems.generate(module, 4, "spare", "round_shield")
    GMItems.receive(hero, spare)
    _check(GMAgents._execute(hero, hero_id, "equip", {"item": spare.uid}, "agent").ok and inv.equipped.get("off_hand") == spare.uid, "an agent equips through its action")
    var state: Dictionary = GMAgents._state(hero_id)
    _check(state.has("gear") and (state.gear.equipped as Dictionary).has("off_hand") and (state.gear.items as Array).any(func(e: Dictionary) -> bool: return e.uid == spare.uid and bool(e.equipped)), "an agent sees its gear")
    _check(GMAgents._execute(hero, hero_id, "unequip", {"slot": "off_hand"}, "agent").ok, "and takes it off")
    var count_before := inv.items.size()
    GMAgents._dispatch({"kind": "gm_item", "entity_id": hero_id, "op": "give", "generate": {"item_level": 5, "kinds": ["weapon"], "seed": "gift"}})
    _check(inv.items.size() == count_before + 1 and bool(_named("gm_item.result")[-1][1].ok), "the GM gives a generated item")
    var gift: Dictionary = inv.items[-1]
    GMAgents._dispatch({"kind": "gm_item", "entity_id": hero_id, "op": "take", "uid": gift.uid})
    _check(inv.find_item(gift.uid).is_empty(), "and takes it back")

    # ---- loot
    var drops := GMLootTable.roll([{"id": "gear", "weight": 1.0, "generate": {"kinds": ["weapon", "armor"]}}, {"id": "pots", "weight": 1.0, "min_count": 2, "max_count": 2, "generate": {"base": "healing_potion"}}],
        11, 12, {"module": module, "item_level": 9, "seed_text": "cache"})
    _check(drops.size() == 12 and drops.all(func(d: Dictionary) -> bool: return d.has("uid") and d.module == "fantasy_items" and (d.base != "healing_potion" or int(d.count) == 2)), "loot tables generate items at the region's level")
    _check(drops.any(func(d: Dictionary) -> bool: return d.base != "healing_potion" and int(d.item_level) == 9), "with that item level")
    var plain := GMLootTable.roll([{"id": "iron_token", "weight": 1.0, "min_count": 2, "max_count": 2, "item": {"id": "iron_token", "weight": 0.1}}], 3, 1)
    _check(plain.size() == 1 and plain[0].id == "iron_token" and int(plain[0].count) == 2, "plain loot entries still work")

    # ---- the inventory screen
    GMAgents.player = hero
    _check(GMUI.open_screen("inventory"), "the inventory screen opens")
    GMUI.refresh()
    var listed: Array = GMUI.get_value("gear.worn")
    _check(listed.any(func(e: Dictionary) -> bool: return e.id == sword.uid and str(e.text).begins_with("main hand:") and str(e.color) == "#ffd24a"), "it lists worn items in their tier color")
    var mystery := _find(module, 6, "", "magic", func(it: Dictionary) -> bool: return not bool(it.identified) and not (it.affixes as Array).all(func(a: Dictionary) -> bool: return sheet.known_items.has(a.id)), 900)
    GMItems.receive(hero, mystery)
    GMUI.dispatch({"action": "gear_select"}, id_scroll.uid)
    GMUI.dispatch({"action": "gear_use"}, "")
    _check(GMGear.pending_use == id_scroll.uid and str(GMUI.get_value("gear.detail")).contains("select its target"), "using a scroll asks for its target")
    GMUI.dispatch({"action": "gear_select"}, mystery.uid)
    GMUI.dispatch({"action": "gear_use"}, "")
    _check(bool(inv.find_item(mystery.uid).identified) and str(GMGear.message).begins_with("identified"), "then identifies it: %s" % GMGear.message)
    GMUI.dispatch({"action": "gear_equip"}, "")
    _check(inv.equipped.values().has(mystery.uid), "the screen equips the selected item")
    GMUI.dispatch({"action": "gear_equip"}, "")
    _check(not inv.equipped.values().has(mystery.uid), "and takes it off again")
    GMUI.close_screen("inventory")

    inv.equip(sword.uid)  # the mystery item may have taken the sword's slot
    # ---- persistence
    var saved := {"inventory": inv.capture_state(), "effects": fx.capture_state(), "sheet": sheet.capture_state()}
    inv.unequip("main_hand")
    sheet.known_items.clear()
    inv.restore_state(saved.inventory)
    fx.restore_state(saved.effects)
    sheet.restore_state(saved.sheet)
    var rev := int(hero.get_meta("gm_rev", 0))
    GMItems.sync(hero)
    _check(inv.equipped.get("main_hand") == sword.uid and fx.has_effect("item:" + sword.uid) and not sheet.known_items.is_empty(), "a restore brings back worn gear, its effects, and knowledge")
    _check(int(hero.get_meta("gm_rev", 0)) == rev, "and a sync after it changes nothing")
    GMAgents.player = null
    _finished = true

## Search seeds for an item that passes a test.
func _find(module: Dictionary, level: int, base: String, tier: String, ok: Callable, start := 0) -> Dictionary:
    for i in range(start, start + 4000):
        var it := GMItems.generate(module, level, "find:%d" % i, base, [], tier)
        if not it.is_empty() and ok.call(it):
            return it
    return {}

func _comp(node: Node, kind: String) -> GMRuntimeComponent:
    return GMItems._comp(node, kind)

func _spawn(id: String, attack: float) -> Node2D:
    var comps: Array = [
        {"type": "health", "component_id": "health", "values": {"max_health": 100, "current_health": 100}},
        {"type": "inventory", "component_id": "inventory", "values": {"slot_capacity": 30, "weight_capacity": 200}},
        {"type": "combat", "component_id": "combat", "values": {"attack_power": attack, "attack_range": 5000, "attack_cooldown": 0.0, "targeting": "any"}},
        {"type": "sheet", "component_id": "sheet", "values": GMSheetComponent.player_values()},
        {"type": "effects", "component_id": "effects", "values": {"effects": []}}]
    var node := GMWorld.spawn_entity("res://scenes/guard.tscn", world, id, {"components": comps}, {"blueprint_id": "test"}, {}) as Node2D
    await get_tree().process_frame
    await get_tree().process_frame
    return node
