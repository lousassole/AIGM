extends Node
## Headless test: alchemy, enchanting, infusing, and stacking (docs/CRAFTING.md). Brews, enchantments,
## infusions, and fusions match Python (tests/fixtures/crafting_vectors.json, made by mcp_server/crafting.py);
## knowledge, eating, brewing, drinking, poisons and coating, stations, reagents, disenchanting, layers, fusing,
## on-hit infusions, switches, practice, the screens, agents, the GM command, and persistence.
## Run: godot --headless --path godot_project res://tests/crafting_test.tscn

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

func _spawn(id: String, faction: String, at: Vector2, skills: Dictionary = {}) -> Node2D:
    var comps: Array = [
        {"type": "health", "component_id": "health", "values": {"max_health": 100, "current_health": 100}},
        {"type": "inventory", "component_id": "inventory", "values": {"grid": [24, 16]}},
        {"type": "effects", "component_id": "effects", "values": {"effects": []}},
        {"type": "faction", "component_id": "faction", "values": {"faction_id": faction, "relationships": {"heroes": "hostile"} if faction == "raiders" else {"raiders": "hostile"}}},
        {"type": "combat", "component_id": "combat", "values": {"attack_power": 5, "attack_range": 100, "attack_cooldown": 0.0, "targeting": "hostile"}},
        {"type": "sheet", "component_id": "sheet", "values": GMSheetComponent.values_for("heroic_fantasy", "sage", 3,
            {"STR": 12, "DEX": 12, "CON": 12, "INT": 16, "WIS": 14, "CHA": 10}, skills)}]
    var node := GMWorld.spawn_entity("res://scenes/guard.tscn", world, id, {"components": comps}, {"blueprint_id": "test"}, {}) as Node2D
    node.global_position = at
    await get_tree().process_frame
    await get_tree().process_frame
    return node

func _same(a: Variant, b: Variant) -> bool:
    if (a is float or a is int) and (b is float or b is int):
        return is_equal_approx(float(a), float(b))
    if a is Array and b is Array:
        if (a as Array).size() != (b as Array).size():
            return false
        for i in (a as Array).size():
            if not _same(a[i], b[i]):
                return false
        return true
    if a is Dictionary and b is Dictionary:
        for k in b:
            if not (a as Dictionary).has(k) or not _same(a[k], b[k]):
                return false
        return (a as Dictionary).size() == (b as Dictionary).size()
    return str(a) == str(b)

func _give(node: Node, base: String, count := 1) -> Dictionary:
    var item := GMItems.generate(GMCrafting.items_module_for(node), 20, "%s:%s" % [node.name, base], base)
    item["count"] = count
    return GMItems.receive(node, item)

func _uid_of(node: Node, base: String) -> String:
    for it in (_comp(node, "inventory") as GMInventoryComponent).items:
        if it is Dictionary and str(it.get("base", "")) == base:
            return str(it.uid)
    return ""

func _run() -> void:
    # ---- parity with Python
    var vectors: Dictionary = GMFileUtil.read_json("res://tests/fixtures/crafting_vectors.json")
    var bad: Array = []
    for case in vectors.brews:
        var module := GMRules.module("crafting", str(case.module))
        var got := GMCrafting.brew_result(module, GMCrafting.effects_of(module), GMRules.module("items", str(case.items)), case.ingredients, case.names)
        for k in case.result:
            if not _same(got.get(k), case.result[k]):
                bad.append("brew %s %s: %s vs %s" % [str(case.ingredients), k, str(got.get(k)), str(case.result[k])])
    var module0 := GMRules.module("crafting", "fantasy_crafting")
    var fx0 := GMCrafting.effects_of(module0)
    for case in vectors.enchants:
        var got := {}
        match str(case.op):
            "enchant":
                got = GMCrafting.enchant_result(module0, fx0, case.item, str(case.effect), case.names)
            "infuse":
                got = GMCrafting.infuse_result(module0, fx0, case.item, case.potion, case.names)
            "fuse":
                got = GMCrafting.fuse_result(module0, fx0, case.item, case.source, case.names)
        for k in case.result:
            if not _same(got.get(k), case.result[k]):
                bad.append("%s %s %s: %s vs %s" % [case.op, str(case.get("effect", "")), k, str(got.get(k)), str(case.result[k])])
    for b in bad.slice(0, 6):
        print("   ", b)
    _check(vectors.brews.size() > 100 and vectors.enchants.size() > 500 and bad.is_empty(),
        "%d brews and %d enchantments, infusions, and fusions match Python (%d differ)" % [vectors.brews.size(), vectors.enchants.size(), bad.size()])

    # ---- knowledge and eating
    var hero := await _spawn("hero", "heroes", Vector2.ZERO, {"alchemy": 0, "enchanting": 0})
    var sheet := _comp(hero, "sheet") as GMSheetComponent
    var inv := _comp(hero, "inventory") as GMInventoryComponent
    var health := _comp(hero, "health") as GMHealthComponent
    var bases := GMCrafting.ingredient_bases(GMCrafting.items_module_for(hero))
    _check(bases.size() >= 20, "the fantasy items hold %d generated ingredients" % bases.size())
    for b in ["ghost_dust", "witch_fang", "bull_ore", "saint_berry", "star_shard", "bright_ichor", "marsh_dust"]:
        _give(hero, b, 8)
    _check(GMCrafting.count_of(inv, "ghost_dust") == 8 and GMCrafting.known_of(hero, bases.ghost_dust).is_empty(), "a novice knows nothing of an ingredient")
    var ate := GMItems.use(hero, _uid_of(hero, "marsh_dust"))
    _check(ate.ok and GMCrafting.known_of(hero, bases.marsh_dust) == ["fortify_detection"] and GMCrafting.count_of(inv, "marsh_dust") == 7,
        "eating one teaches its first effect: %s" % str(ate.detail))
    sheet.skills["alchemy"] = 4
    _check(GMCrafting.known_of(hero, bases.ghost_dust).size() == 2, "skill reveals more (alchemy 4: two effects)")

    # ---- brewing and drinking
    sheet.skills["alchemy"] = 4
    var exercise_before := float(sheet.exercise.get("alchemy", 0.0))
    var brewed := GMCrafting.brew(hero, ["ghost_dust", "witch_fang"])
    _check(brewed.ok and str(brewed.item.name) == "Saint's Draught", "a GM recipe fixes the result: %s" % str(brewed.detail))
    var saint := _uid_of(hero, "potion")
    _check(not saint.is_empty() and GMCrafting.count_of(inv, "ghost_dust") == 7, "the potion is carried and the ingredients spent")
    _check(float(sheet.exercise.get("alchemy", 0.0)) > exercise_before or int(sheet.skills.alchemy) > 4, "brewing is practice")
    GMCrafting.brew(hero, ["ghost_dust", "witch_fang"])
    var saints := inv.items.filter(func(it: Dictionary) -> bool: return str(it.get("name", "")) == "Saint's Draught")
    _check(saints.size() == 1 and int(saints[0].count) >= 2, "the same potion stacks")
    health.current_health = 20.0
    var drank := GMItems.use(hero, saint)
    _check(drank.ok and health.current_health >= 79.0, "drinking heals (health %s)" % health.current_health)
    var fx := _comp(hero, "effects") as GMEffectsComponent
    _check(fx.effects.any(func(e: Dictionary) -> bool: return str(e.get("id", "")).contains("regenerate")), "and its lasting effect holds")
    var none := GMCrafting.brew(hero, ["bull_ore", "ghost_dust"])
    _check(not none.ok and GMCrafting.count_of(inv, "bull_ore") == 7, "ingredients sharing nothing spoil (and are spent): %s" % str(none.detail))
    var frost := GMCrafting.brew(hero, ["bull_ore", "saint_berry"])
    _check(frost.ok and bool(frost.item.potion.harmful) and str(frost.item.name).begins_with("Poison of"), "a harmful brew is a poison: %s" % str(frost.item.get("name", "")))

    # ---- coating
    var foe := await _spawn("foe", "raiders", Vector2(30, 0))
    var sword := GMItems.generate(GMCrafting.items_module_for(hero), 3, "crafting:sword", "longsword", [], "common")
    GMItems.receive(hero, sword)
    inv.equip(str(sword.uid))
    var poison_uid := ""
    for it in inv.items:
        if it is Dictionary and it.get("potion") is Dictionary and bool(it.potion.harmful):
            poison_uid = str(it.uid)
    var coated := GMCrafting.coat(hero, poison_uid)
    var weapon := inv.equipped_item("main_hand")
    _check(coated.ok and weapon.get("coating") is Dictionary, "a poison coats the weapon: %s" % str(coated.detail))
    var foe_health := _comp(foe, "health") as GMHealthComponent
    var foe_before := foe_health.current_health
    var hits := int(weapon.coating.hits)
    GMItems.on_attack(hero, foe)
    _check(foe_health.current_health < foe_before and (not weapon.has("coating") or int(weapon.coating.hits) == hits - 1), "a coated blow strikes with the poison")

    # ---- enchanting
    var armor := GMItems.generate(GMCrafting.items_module_for(hero), 3, "crafting:armor", "leather_armor", [], "common")
    GMItems.receive(hero, armor)
    var refused := GMCrafting.enchant(hero, str(armor.uid), "fortify_health")
    _check(not refused.ok and str(refused.detail).contains("enchanter"), "enchanting needs an enchanter")
    var enchanter := await _spawn("enchanter", "heroes", Vector2(20, 20))
    enchanter.set_meta("gm_blueprint_context", {"services": ["enchanting"]})
    var unknown := GMCrafting.enchant(hero, str(armor.uid), "fortify_health")
    _check(not unknown.ok and str(unknown.detail).contains("know"), "only known effects: %s" % str(unknown.detail))
    GMCrafting.teach(hero, {}, ["fortify_health"])
    var poor := GMCrafting.enchant(hero, str(armor.uid), "fortify_health")
    _check(not poor.ok and str(poor.detail).contains("Arcane Dust"), "enchanting costs reagents: %s" % str(poor.detail))
    _give(hero, "arcane_dust", 30)
    sheet.skills["enchanting"] = 3
    var max_before := health.max_health
    var done := GMCrafting.enchant(hero, str(armor.uid), "fortify_health")
    armor = inv.find_item(str(armor.uid))
    _check(done.ok and str(armor.name).ends_with("of Vigor") and (armor.affixes as Array).size() == 1, "an item takes an enchantment and a name: %s" % str(done.detail))
    inv.equip(str(armor.uid))
    await get_tree().process_frame
    _check(health.max_health > max_before, "worn, it works (max health %s -> %s)" % [max_before, health.max_health])
    var first_value := int(armor.affixes[0].value)
    var again := GMCrafting.enchant(hero, str(armor.uid), "fortify_health")
    armor = inv.find_item(str(armor.uid))
    _check(again.ok and int(armor.affixes[0].layers) == 2 and int(armor.affixes[0].value) > first_value, "the same enchantment stacks a layer: %s" % str(again.detail))

    # ---- infusing: both on one item
    var draught := ""
    GMCrafting.brew(hero, ["ghost_dust", "witch_fang"])
    for it in inv.items:
        if it is Dictionary and str(it.get("name", "")) == "Saint's Draught":
            draught = str(it.uid)
    var infused := GMCrafting.infuse(hero, str(armor.uid), draught)
    armor = inv.find_item(str(armor.uid))
    var types: Array = (armor.affixes as Array).map(func(a: Dictionary) -> String: return str(a.type))
    _check(infused.ok and types.has("enchantment") and types.has("infusion"), "a potion infuses enchanted armor (regeneration): %s" % str(infused.detail))
    var venom := GMCrafting.brew(hero, ["star_shard", "bright_ichor"])
    var venom_uid := ""
    for it in inv.items:
        if it is Dictionary and str(it.get("name", "")) == str(venom.get("item", {}).get("name", "?")):
            venom_uid = str(it.uid)
    var on_blade := GMCrafting.infuse(hero, str(weapon.uid), venom_uid)
    _check(on_blade.ok and inv.find_item(str(weapon.uid)).affixes.any(func(a: Dictionary) -> bool: return str(a.trigger) == "on_hit"), "a poison infuses a blade: %s" % str(on_blade.detail))
    var foe_fx := _comp(foe, "effects") as GMEffectsComponent
    GMItems.on_attack(hero, foe)
    _check(foe_fx.effects.any(func(e: Dictionary) -> bool: return str(e.get("id", "")).begins_with("spell:item:")), "infused venom lingers on the struck")

    # ---- disenchanting and fusing
    var ring := GMItems.generate(GMCrafting.items_module_for(hero), 8, "crafting:ring", "ring", [], "magic")
    ring["identified"] = true
    GMItems.receive(hero, ring)
    var dust := GMCrafting.count_of(inv, "arcane_dust")
    var learned_ring := GMCrafting.disenchant(hero, str(ring.uid))
    _check(learned_ring.ok and inv.find_item(str(ring.uid)).is_empty() and GMCrafting.count_of(inv, "arcane_dust") > dust,
        "disenchanting destroys the item and leaves dust: %s" % str(learned_ring.detail))
    var cloak := GMItems.generate(GMCrafting.items_module_for(hero), 3, "crafting:cloak", "cloak", [], "common")
    GMItems.receive(hero, cloak)
    GMCrafting.enchant(hero, str(cloak.uid), "fortify_health")
    var layers_before := int(armor.affixes[0].layers)
    var fused := GMCrafting.fuse(hero, str(armor.uid), str(cloak.uid))
    armor = inv.find_item(str(armor.uid))
    _check(fused.ok and inv.find_item(str(cloak.uid)).is_empty() and int(armor.affixes[0].layers) > layers_before, "fusing stacks the cloak's enchantment onto the armor: %s" % str(fused.detail))
    var capped := GMCrafting.enchant(hero, str(armor.uid), "fortify_health")
    _check(not capped.ok and str(capped.detail).contains("stronger"), "layers stop at the limit: %s" % str(capped.detail))

    # ---- switches
    var al := GMCrafting.section(GMCrafting.module_for(hero), "alchemy")
    al["enabled"] = false
    _check(not GMCrafting.brew(hero, ["ghost_dust", "witch_fang"]).ok, "with alchemy off, nobody brews")
    al["enabled"] = true

    # ---- the screens and agents
    var was: Node = GMAgents.player
    GMAgents.player = hero
    GMCraftingUI.open("alchemy")
    _check(GMUI.is_open("alchemy") and GMCraftingUI.stock_rows().size() >= 4, "H opens alchemy with the carried ingredients")
    GMCraftingUI.pick("ghost_dust")
    GMCraftingUI.pick("witch_fang")
    _check(GMCraftingUI.brew_text().contains("Healing"), "it shows what the picks are known to share: %s" % GMCraftingUI.brew_text())
    _check(GMCraftingUI.brew(), "and brews: %s" % GMCraftingUI.alchemy_message)
    GMUI.close_screen("alchemy")
    GMCraftingUI.open("enchanting")
    GMCraftingUI.item_choice = str(sword.uid)
    GMCraftingUI.effect_choice = "fortify_health"
    _check(GMUI.is_open("enchanting") and GMCraftingUI.item_rows().size() >= 2 and GMCraftingUI.enchant_text().contains("Enchant"), "N opens enchanting with a preview: %s" % GMCraftingUI.enchant_text())
    GMUI.close_screen("enchanting")
    GMAgents.player = was
    var a: Dictionary = GMAgents._execute(hero, "hero", "brew", {"ingredients": ["star_shard", "bright_ichor"]}, "agent")
    _check(a.has("ok"), "agents brew: %s" % str(a.get("detail", "")))
    var state: Dictionary = GMAgents._state("hero")
    _check(state.has("crafting") and (state.crafting.ingredients as Dictionary).has("ghost_dust") and (state.crafting.enchantments as Array).has("fortify_health"),
        "agents see their ingredients and enchantments")
    GMAgents._dispatch({"kind": "gm_crafting", "entity_id": "hero", "op": "teach", "enchantments": ["shield"], "ingredients": {"pale_cap": ["blind"]}})
    _check(GMCrafting.known_enchantments(hero).has("shield") and GMCrafting.known_of(hero, bases.pale_cap).has("blind"), "the GM teaches")

    # ---- persistence
    var saved := sheet.capture_state()
    sheet.crafting = {}
    sheet.restore_state(saved)
    _check(GMCrafting.known_enchantments(hero).has("shield"), "crafting knowledge persists")
    _finished = true
