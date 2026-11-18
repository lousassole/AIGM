extends Node
## Headless test: survival needs (docs/NEEDS.md). Needs rise with game time, pass levels that weaken and hurt,
## fall with food and rest; raw and spoiled food sicken; fresh and old food stack apart; the starting kit; the
## HUD line, agents, persistence, and the switch.
## Run: godot --headless --path godot_project res://tests/needs_test.tscn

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

func _spawn(id: String, at: Vector2) -> Node2D:
    var comps: Array = [
        {"type": "health", "component_id": "health", "values": {"max_health": 100, "current_health": 100}},
        {"type": "inventory", "component_id": "inventory", "values": {"grid": [30, 20]}},
        {"type": "effects", "component_id": "effects", "values": {"effects": []}},
        {"type": "faction", "component_id": "faction", "values": {"faction_id": "heroes", "relationships": {"raiders": "hostile"}}},
        {"type": "sheet", "component_id": "sheet", "values": GMSheetComponent.values_for("heroic_fantasy", "ranger", 3,
            {"STR": 14, "DEX": 12, "CON": 12, "INT": 12, "WIS": 14, "CHA": 10}, {"survival": 2})}]
    var node := GMWorld.spawn_entity("res://scenes/guard.tscn", world, id, {"components": comps}, {"blueprint_id": "test"}, {}) as Node2D
    node.global_position = at
    await get_tree().process_frame
    return node

func _give(node: Node, base: String, count := 1) -> void:
    var item := GMItems.generate(GMCrafting.items_module_for(node), 20, "%s:%d" % [base, Time.get_ticks_usec()], base, [], "common")
    item["count"] = count
    GMItems.receive(node, item)

func _uid(node: Node, base: String) -> String:
    for it in (_comp(node, "inventory") as GMInventoryComponent).items:
        if it is Dictionary and str(it.get("base", "")) == base:
            return str(it.uid)
    return ""

func _value(node: Node, need: String) -> float:
    return float(GMNeeds.summary(node)[need].value)

func _run() -> void:
    var hero := await _spawn("eater", Vector2.ZERO)
    var was: Node = GMAgents.player
    GMAgents.player = hero
    var sheet := _comp(hero, "sheet") as GMSheetComponent
    var inv := _comp(hero, "inventory") as GMInventoryComponent
    var fx := _comp(hero, "effects") as GMEffectsComponent
    var health := _comp(hero, "health") as GMHealthComponent
    _check(GMNeeds.applies(hero), "heroic_fantasy has needs, and they apply to the player")
    var start := GMNeeds.summary(hero)
    _check(start.has("hunger") and start.has("thirst") and start.has("fatigue") and is_equal_approx(float(start.hunger.value), 10.0), "hunger, thirst, and fatigue start where the module says")

    # ---- time
    GMClock.advance(9.0 * 60.0)
    GMNeeds.update(hero)
    _check(_value(hero, "hunger") > 35.0 and str(GMNeeds.summary(hero).hunger.level) == "Peckish", "nine game hours make the player peckish (%s)" % _value(hero, "hunger"))
    _check(events.any(func(e: Dictionary) -> bool: return e.name == "need_changed" and e.payload.need == "hunger"), "and report need_changed")
    var str_before := int(sheet.effective_attributes().STR)
    GMClock.advance(9.0 * 60.0)
    GMNeeds.update(hero)
    _check(fx.has_effect("need:hunger") and int(sheet.effective_attributes().STR) < str_before, "hunger weakens: STR %d -> %d" % [str_before, int(sheet.effective_attributes().STR)])
    var hp := health.current_health
    GMClock.advance(12.0 * 60.0)
    GMNeeds.update(hero)
    _check(str(GMNeeds.summary(hero).hunger.level) == "Starving" and health.current_health < hp, "starving hurts (health %s -> %s)" % [hp, health.current_health])
    _check(str(GMNeeds.summary(hero).thirst.level) == "Dehydrated", "thirst rises faster")

    # ---- food and drink
    _give(hero, "cooked_meat", 3)
    var hunger := _value(hero, "hunger")
    var ate := GMItems.use(hero, _uid(hero, "cooked_meat"))
    _check(ate.ok and _value(hero, "hunger") < hunger - 30.0, "cooked meat feeds: %s" % str(ate.detail))
    GMItems.use(hero, _uid(hero, "cooked_meat"))
    GMItems.use(hero, _uid(hero, "cooked_meat"))
    _check(not fx.has_effect("need:hunger") and str(GMNeeds.summary(hero).hunger.level) == "", "fed, the weakness goes")
    _give(hero, "clean_water", 4)
    for i in 4:
        GMItems.use(hero, _uid(hero, "clean_water"))
    _check(_value(hero, "thirst") < 30.0, "water quenches thirst")
    _give(hero, "raw_meat", 20)
    var sick := false
    for i in 20:
        if bool(GMItems.use(hero, _uid(hero, "raw_meat")).get("sick", false)):
            sick = true
            break
    _check(sick and fx.has_effect("food:poisoned"), "raw meat can make the player sick (poisoned)")
    _give(hero, "berries", 2)
    var berry := GMItems.use(hero, _uid(hero, "berries"))
    _check(berry.ok and GMCrafting.known_of(hero, GMItems._base(GMCrafting.items_module_for(hero), "berries")).size() >= 1, "berries feed and teach their first effect: %s" % str(berry.detail))

    # ---- spoilage
    _give(hero, "cooked_fish", 1)
    var fish := inv.find_item(_uid(hero, "cooked_fish"))
    _check(fish.has("fresh_until") and str(GMItems.describe(fish)).contains("Fresh for"), "food is stamped with when it spoils")
    GMClock.advance(49.0 * 60.0)
    _check(GMNeeds.spoiled(fish) and str(GMItems.describe(fish)).contains("Spoiled"), "and spoils on the game clock")
    _give(hero, "cooked_fish", 1)
    var stacks := inv.items.filter(func(it: Dictionary) -> bool: return str(it.get("base", "")) == "cooked_fish")
    _check(stacks.size() == 2, "fresh food and spoiled food stack apart")

    # ---- rest and fatigue
    GMNeeds.update(hero)
    GMNeeds.change(hero, "fatigue", 80.0 - _value(hero, "fatigue"))
    _check(fx.has_effect("need:fatigue") and str(fx.effects.filter(func(e: Dictionary) -> bool: return str(e.id) == "need:fatigue")[0].get("condition", "")) == "exhausted",
        "exhaustion is a condition")
    var tired := _value(hero, "fatigue")
    GMNeeds.change(hero, "hunger", 20.0 - _value(hero, "hunger"))
    var hunger_before := _value(hero, "hunger")
    var rested := GMRest.rest(hero, 4)
    _check(rested.ok and _value(hero, "fatigue") < tired - 30.0, "rest lowers fatigue (%s -> %s)" % [tired, _value(hero, "fatigue")])
    _check(_value(hero, "hunger") > hunger_before and _value(hero, "hunger") - hunger_before < 4.0 * 3.0, "and hunger rises slower while resting")
    _check(not fx.has_effect("need:fatigue"), "rested, exhaustion goes")

    # ---- who has needs, the HUD, agents, the kit, saves, the switch
    var npc := await _spawn("villager", Vector2(500, 0))
    _check(not GMNeeds.applies(npc), "by default only the player has needs")
    var module := GMNeeds.module_for(hero)
    module["applies_to"] = "all"
    _check(GMNeeds.applies(npc), "applies_to all gives them to everyone")
    module["applies_to"] = "player"
    _check(GMNeeds.status_text().contains("Hunger") and GMNeeds.status_text().contains("Fatigue"), "the HUD line: %s" % GMNeeds.status_text())
    var state: Dictionary = GMAgents._state("eater")
    _check(state.has("needs") and (state.needs as Dictionary).has("thirst"), "agents see their needs")
    var fresh := await _spawn("newcomer", Vector2(900, 0))
    GMNeeds.give_kit(fresh)
    var finv := _comp(fresh, "inventory") as GMInventoryComponent
    _check(GMCrafting.count_of(finv, "waterskin") == 1 and GMCrafting.count_of(finv, "jerky") == 3, "the starting kit comes from player.json")
    var saved := sheet.capture_state()
    var thirst := _value(hero, "thirst")
    sheet.needs = {}
    sheet.restore_state(saved)
    _check(is_equal_approx(_value(hero, "thirst"), thirst), "needs persist")
    module["enabled"] = false
    _check(not GMNeeds.applies(hero) and GMNeeds.status_text().is_empty(), "with the needs module off, there are no needs")
    module["enabled"] = true
    GMAgents.player = was
    _finished = true
