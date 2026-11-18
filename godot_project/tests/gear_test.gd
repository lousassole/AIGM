extends Node
## Headless test: layered gear (docs/ITEMS.md, Worn gear). Pieces cover body regions on layers from the skin out;
## sided pieces are single items (one boot), pairs drop matched, each piece wears and breaks alone; blows strike
## regions, where every piece adds armor and the outermost wears; outfits dress a character piece by piece.
## Run: godot --headless --path godot_project res://tests/gear_test.tscn

var failures: Array[String] = []
var _finished := false
var world: Node2D
var events: Array = []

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
    GMEvents.event_published.connect(_on_event)
    await _run()
    _check(_finished, "the test ran to the end")
    print("---")
    print("%d failure(s)" % failures.size())
    GMEvents.event_published.disconnect(_on_event)
    get_tree().quit(1 if not failures.is_empty() else 0)

func _on_event(event_name: StringName, payload: Dictionary) -> void:
    events.append({"name": String(event_name), "payload": payload})

func _comp(node: Node, kind: String) -> GMRuntimeComponent:
    return GMItems._comp(node, kind)

func _spawn(id: String, inventory: Dictionary = {}) -> Node2D:
    var comps: Array = [
        {"type": "health", "component_id": "health", "values": {"max_health": 1000, "current_health": 1000}},
        {"type": "inventory", "component_id": "inventory", "values": inventory},
        {"type": "effects", "component_id": "effects", "values": {"effects": []}},
        {"type": "sheet", "component_id": "sheet", "values": GMSheetComponent.player_values()}]
    var node := GMWorld.spawn_entity("res://scenes/guard.tscn", world, id, {"components": comps}, {"blueprint_id": "test"}, {}) as Node2D
    await get_tree().process_frame
    await get_tree().process_frame
    return node

func _piece(module: Dictionary, base: String, side := "", seed_text := "") -> Dictionary:
    var it := GMItems.generate(module, 12, seed_text if not seed_text.is_empty() else "%s:%s" % [base, side], base, [], "common")
    if not side.is_empty():
        GMItems.set_side(it, side)
    return it

func _run() -> void:
    var module := GMRules.module("items", "fantasy_items")
    var reg := GMItems.regions(module)
    _check(reg.has("foot_l") and reg.has("foot_r") and reg.has("torso") and str(reg.hand_l.name) == "Left hand", "sided regions split into left and right")
    _check(GMItems.layers(module) == ["under", "clothing", "padding", "mail", "armor", "over"], "layers run from the skin out")

    # ---- one piece per side, pairs matched
    var boot := _piece(module, "boot", "l")
    _check(boot.covers == ["foot_l"] and str(GMItems.title_of(boot)).ends_with("(left)"), "a boot is one item, for one foot: %s" % GMItems.title_of(boot))
    var pairs := 0
    var singles := 0
    for i in 60:
        var dropped := GMItems.drop(module, 12, "pair%d" % i, "sabaton")
        if dropped.size() == 2:
            pairs += 1
            var a: Dictionary = dropped[0]
            var b: Dictionary = dropped[1]
            _check(a.side == "l" and b.side == "r" and a.uid != b.uid and a.name == b.name and a.affixes == b.affixes and a.tier == b.tier, "") if i == 0 else null
        else:
            singles += 1
    _check(pairs > 40 and singles > 2, "pairs usually drop together, matched (%d pairs, %d single)" % [pairs, singles])

    # ---- layers
    var goblin := await _spawn("goblin", {})
    var inv := _comp(goblin, "inventory") as GMInventoryComponent
    var loin := _piece(module, "loincloth")
    var glove := _piece(module, "glove", "r")
    for it in [loin, boot, glove]:
        GMItems.receive(goblin, it)
        _check(inv.equip(str(it.uid)).ok, "wears %s" % GMItems.title_of(it))
    _check(inv.worn_on("foot_l").size() == 1 and inv.worn_on("foot_r").is_empty() and inv.worn_on("hand_r").size() == 1 and inv.worn_on("hand_l").is_empty(),
        "one boot, one glove, and a loincloth: a goblin's outfit")
    var right_boot := _piece(module, "boot", "r", "rb")
    GMItems.receive(goblin, right_boot)
    _check(inv.equip(str(right_boot.uid)).ok and inv.worn_on("foot_r").size() == 1 and inv.worn_on("foot_l").size() == 1, "the other boot goes on the other foot")
    var sabaton := _piece(module, "sabaton", "l")
    GMItems.receive(goblin, sabaton)
    _check(inv.equip(str(sabaton.uid)).ok and inv.worn_on("foot_l").size() == 2 and inv.worn_on("foot_l")[0].uid == sabaton.uid, "a sabaton goes over the boot: armor outside clothing")
    var shirt := _piece(module, "linen_shirt")
    var gambeson := _piece(module, "gambeson")
    var mail := _piece(module, "chain_mail")
    var plate := _piece(module, "plate_armor")
    var cloak := _piece(module, "cloak")
    for it in [shirt, gambeson, mail, plate, cloak]:
        GMItems.receive(goblin, it)
        _check(inv.equip(str(it.uid)).ok, "layers %s" % GMItems.title_of(it))
    var torso := inv.worn_on("torso").map(func(x: Dictionary) -> String: return str(x.base))
    _check(torso == ["cloak", "plate_armor", "chain_mail", "gambeson", "linen_shirt"], "the torso wears five layers, outermost first: %s" % str(torso))
    var tunic := _piece(module, "linen_shirt", "", "second shirt")
    GMItems.receive(goblin, tunic)
    var swapped := inv.equip(str(tunic.uid))
    _check(swapped.ok and not inv.equipped.values().has(str(shirt.uid)) and inv.equipped.values().has(str(tunic.uid)), "a second shirt replaces the first, on the same layer: %s" % swapped.detail)
    _check(inv.unequip(str(boot.uid)).ok and inv.worn_on("foot_l").size() == 1, "one boot comes off by itself")

    # ---- hit locations
    GMItems.rng.seed = 7
    var health := _comp(goblin, "health") as GMHealthComponent
    events.clear()
    var torso_hits := 0
    var through_torso := 0.0
    var through_bare := 0.0
    var bare := 0
    for i in 300:
        var before := health.current_health
        health.apply_damage(20.0)
        var hit: Array = events.filter(func(e: Dictionary) -> bool: return e.name == "hit_location")
        var last: Dictionary = hit[-1].payload if not hit.is_empty() else {}
        if str(last.get("region", "")) == "torso":
            torso_hits += 1
            through_torso += before - health.current_health
        elif inv.worn_on(str(last.get("region", ""))).is_empty():
            bare += 1
            through_bare += before - health.current_health
        health.current_health = 1000.0
    _check(torso_hits > 50 and bare > 5, "blows land by region weights (%d on the torso, %d on bare regions)" % [torso_hits, bare])
    _check(through_torso / torso_hits < through_bare / bare, "the layered torso takes less than bare skin (%.1f vs %.1f)" % [through_torso / torso_hits, through_bare / bare])
    var magic_before := health.current_health
    health.apply_damage(20.0, &"fire")
    _check(is_equal_approx(magic_before - health.current_health, 20.0), "armor stops only the module's damage types (fire passes)")
    var worn_down := (inv.find_item(str(cloak.uid)).durability.current as int) < int(cloak.durability.max)
    _check(worn_down, "the outermost piece wears (the cloak)")
    var glove_item := inv.find_item(str(glove.uid))
    glove_item.durability["current"] = 0
    _check(GMItems.is_broken(glove_item) and inv.worn_on("hand_r").size() == 1 and inv.find_item(str(right_boot.uid)).durability.current > 0, "one piece breaks alone")

    # ---- without hit locations, armor counts everywhere
    var off := (module.body as Dictionary).duplicate(true)
    (module.body.hits as Dictionary)["enabled"] = false
    GMItems.sync(goblin)
    _check(health.armor > 0.0, "with hit locations off, worn armor sums onto health (%s)" % health.armor)
    module.body = off
    GMItems.sync(goblin)
    _check(is_zero_approx(health.armor), "and back on, it protects by region")

    # ---- outfits
    var dressed: Array = []
    var first: Node = null
    for i in 8:
        var raider := await _spawn("raider_%d" % i, {"outfit": [{"base": "boot", "chance": 0.5}, {"base": "loincloth", "chance": 1.0}, {"base": "glove", "side": "l", "chance": 0.5}]})
        var rinv := _comp(raider, "inventory") as GMInventoryComponent
        if first == null:
            first = raider
        dressed.append([rinv.worn_on("foot_l").size(), rinv.worn_on("foot_r").size(), rinv.worn_on("waist").size(), rinv.worn_on("hand_r").size()])
        _check(rinv.dressed and rinv.worn_on("waist").size() == 1 and rinv.worn_on("hand_r").is_empty(), "") if i == 0 else null
    var one_boot := dressed.filter(func(d: Array) -> bool: return int(d[0]) + int(d[1]) == 1).size()
    _check(dressed.all(func(d: Array) -> bool: return int(d[2]) == 1) and one_boot > 0, "outfits dress each side on its own: %d of 8 wear one boot" % one_boot)
    var rinv0 := _comp(first, "inventory") as GMInventoryComponent
    var saved: Dictionary = rinv0.capture_state() if rinv0 != null else {}
    _check(bool(saved.get("dressed", false)), "dressing is saved, so it happens once")

    # ---- corpses keep each piece
    var corpse := GMItems.leave_corpse(goblin)
    var cinv := _comp(corpse, "inventory") as GMInventoryComponent if corpse != null else null
    _check(cinv != null and cinv.items.any(func(x: Dictionary) -> bool: return str(x.uid) == str(right_boot.uid)) and cinv.items.any(func(x: Dictionary) -> bool: return str(x.uid) == str(boot.uid)),
        "the fallen leave each boot as its own item")
    _finished = true
