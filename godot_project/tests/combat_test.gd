extends Node
## Headless test: d20 combat (docs/COMBAT.md). Bonuses match Python (tests/fixtures/combat_vectors.json, made by
## mcp_server/combat.py); attack rolls against armor class, criticals and fumbles, damage dice, advantage and
## disadvantage, proficiency, saves, conditions, and the order of armor class then hit locations.
## Run: godot --headless --path godot_project res://tests/combat_test.tscn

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

func _spawn(id: String, archetype: String, attrs: Dictionary, level := 1, sheet := true) -> Node2D:
    var comps: Array = [
        {"type": "health", "component_id": "health", "values": {"max_health": 100000, "current_health": 100000}},
        {"type": "inventory", "component_id": "inventory", "values": {}},
        {"type": "effects", "component_id": "effects", "values": {"effects": []}},
        {"type": "combat", "component_id": "combat", "values": {"attack_power": 5, "attack_range": 100, "attack_cooldown": 0.0, "targeting": "any"}}]
    if sheet:
        comps.append({"type": "sheet", "component_id": "sheet", "values": GMSheetComponent.values_for("heroic_fantasy", archetype, level, attrs, {})})
    var node := GMWorld.spawn_entity("res://scenes/guard.tscn", world, id, {"components": comps}, {"blueprint_id": "test"}, {}) as Node2D
    await get_tree().process_frame
    await get_tree().process_frame
    return node

func _wear(node: Node, base: String) -> Dictionary:
    var it := GMItems.generate(GMRules.module("items", "fantasy_items"), 12, "%s:%s" % [node.name, base], base, [], "common")
    GMItems.receive(node, it)
    (_comp(node, "inventory") as GMInventoryComponent).equip(str(it.uid))
    return it

func _rolls(attacker: Node, target: Node, n: int) -> Array:
    var module := GMCombatRules.rules_between(attacker, target)
    var out: Array = []
    for i in n:
        out.append(GMCombatRules.attack(attacker, target, module, GMItems.rng))
    return out

func _rate(results: Array) -> float:
    return float(results.filter(func(r: Dictionary) -> bool: return r.hit).size()) / float(results.size())

func _run() -> void:
    # ---- the same numbers as Python
    var vectors: Dictionary = GMFileUtil.read_json("res://tests/fixtures/combat_vectors.json")
    var bad: Array = []
    for case in vectors.cases:
        var module := GMRules.module("combat", str(case.module))
        var got := GMCombatRules.summary(module, case.sheet.attributes, float(case.sheet.level), case.worn, case.weapon if case.weapon is Dictionary else {}, case.profs)
        for k in case.summary:
            if JSON.stringify(got.get(k)) != JSON.stringify(case.summary[k]) and not (got.get(k) is float and is_equal_approx(float(got[k]), float(case.summary[k]))):
                bad.append("%s: %s vs %s" % [k, JSON.stringify(got.get(k)), JSON.stringify(case.summary[k])])
    for b in bad.slice(0, 4):
        print("   ", b)
    _check(vectors.cases.size() >= 20 and bad.is_empty(), "%d armor classes, attack and damage bonuses, and saves match Python (%d differ)" % [vectors.cases.size(), bad.size()])

    # ---- armor class and attack rolls
    GMItems.rng.seed = 11
    var hero := await _spawn("hero", "warrior", {"STR": 16, "DEX": 12, "CON": 14, "INT": 8, "WIS": 10, "CHA": 10}, 5)
    var foe := await _spawn("foe", "warrior", {"STR": 12, "DEX": 10, "CON": 12, "INT": 8, "WIS": 10, "CHA": 8}, 1)
    _wear(hero, "longsword")
    var me := GMCombatRules.summary_of(hero)
    _check(is_equal_approx(float(me.attack_bonus), 3.0 + 3.0) and str(me.damage_dice) == "1d8" and is_equal_approx(float(me.damage_bonus), 3.0), "a level 5 warrior with a longsword: +6 to hit, 1d8+3 (%s)" % JSON.stringify(me))
    _check(is_equal_approx(float(GMCombatRules.summary_of(foe).armor_class), 10.0), "an unarmored foe: armor class 10")
    var bare := _rate(_rolls(hero, foe, 400))
    _wear(foe, "chain_mail")
    _wear(foe, "round_shield")
    _check(is_equal_approx(float(GMCombatRules.summary_of(foe).armor_class), 15.0), "mail and a shield: armor class 15")
    var armored := _rolls(hero, foe, 400)
    _check(bare > 0.75 and _rate(armored) < bare - 0.15, "armor class turns blows (%.2f bare, %.2f armored)" % [bare, _rate(armored)])
    var crits := armored.filter(func(r: Dictionary) -> bool: return r.crit)
    var fumbles := armored.filter(func(r: Dictionary) -> bool: return int(r.natural) == 1)
    _check(crits.all(func(r: Dictionary) -> bool: return int(r.natural) == 20 and r.hit) and not crits.is_empty(), "a natural 20 always hits, critically")
    _check(fumbles.all(func(r: Dictionary) -> bool: return not r.hit) and not fumbles.is_empty(), "a natural 1 always misses")
    var hits := armored.filter(func(r: Dictionary) -> bool: return r.hit and not r.crit)
    _check(hits.all(func(r: Dictionary) -> bool: return float(r.damage) >= 4.0 and float(r.damage) <= 11.0), "damage is 1d8+3")
    var crit_dmg := crits.map(func(r: Dictionary) -> float: return float(r.damage))
    _check(crit_dmg.all(func(d: float) -> bool: return d >= 5.0 and d <= 19.0), "a critical doubles the dice: 2d8+3")

    # ---- advantage and disadvantage
    var fx := _comp(foe, "effects") as GMEffectsComponent
    fx.add_effect({"id": "down", "condition": "prone", "duration": 60.0})
    _check(fx.effects[0].condition == "prone" and not (fx.effects[0].modifiers as Dictionary).is_empty(), "a condition effect takes its modifiers from the rules")
    var vs_prone := _rolls(hero, foe, 400)
    _check(vs_prone.all(func(r: Dictionary) -> bool: return int(r.edge) == 1) and _rate(vs_prone) > _rate(armored) + 0.1, "melee against the prone has advantage (%.2f)" % _rate(vs_prone))
    fx.add_effect({"id": "fear", "condition": "invisible", "duration": 60.0})
    _check(_rolls(hero, foe, 5).all(func(r: Dictionary) -> bool: return int(r.edge) == 0), "advantage and disadvantage cancel (prone and invisible)")
    fx.clear_effects() if fx.has_method("clear_effects") else null
    for e in fx.effects.duplicate():
        fx.remove_effect(str(e.id))
    (_comp(hero, "effects") as GMEffectsComponent).add_effect({"id": "fear", "condition": "frightened", "duration": 60.0})
    _check(_rolls(hero, foe, 5).all(func(r: Dictionary) -> bool: return int(r.edge) == -1), "a frightened attacker has disadvantage")
    (_comp(hero, "effects") as GMEffectsComponent).remove_effect("fear")
    fx.add_effect({"id": "held", "condition": "paralyzed", "duration": 60.0})
    var vs_held := _rolls(hero, foe, 100)
    _check(vs_held.filter(func(r: Dictionary) -> bool: return r.hit).all(func(r: Dictionary) -> bool: return r.crit), "every melee hit on the paralyzed is critical")
    _check(not GMCombatRules.can_act(foe) and not (_comp(foe, "combat") as GMCombatComponent).attack(hero), "the paralyzed cannot attack")
    var held_save := (_comp(foe, "sheet") as GMSheetComponent).check({"attribute": "DEX", "dc": -100, "save": true})
    _check(not bool(held_save.success), "and fail Dexterity saves outright")
    fx.remove_effect("held")

    # ---- proficiency
    var sage := await _spawn("sage", "sage", {"STR": 10, "DEX": 10, "CON": 10, "INT": 16, "WIS": 14, "CHA": 10}, 5)
    _wear(sage, "plate_armor")
    var s := GMCombatRules.summary_of(sage)
    _check((s.untrained_armor as Array).has("plate_armor") and _rolls(sage, foe, 5).all(func(r: Dictionary) -> bool: return int(r.edge) == -1),
        "a sage in plate attacks at disadvantage")
    _wear(sage, "greatsword")
    s = GMCombatRules.summary_of(sage)
    _check(not bool(s.weapon_proficient) and is_equal_approx(float(s.attack_bonus), 0.0), "and gains no proficiency with a greatsword")
    var hsheet := _comp(hero, "sheet") as GMSheetComponent
    var save_score := 0.0
    var plain_score := 0.0
    for i in 200:
        save_score += float(hsheet.check({"attribute": "STR", "dc": 10, "save": true}).score)
        plain_score += float(hsheet.check({"attribute": "STR", "dc": 10}).score)
    _check(save_score / 200.0 - plain_score / 200.0 > 2.0, "a warrior adds proficiency to Strength saves (%.1f vs %.1f)" % [save_score / 200.0, plain_score / 200.0])
    var adv := 0.0
    for i in 200:
        adv += float(hsheet.check({"attribute": "WIS", "dc": 10, "edge": 1}).score) - float(hsheet.check({"attribute": "WIS", "dc": 10, "edge": -1}).score)
    _check(adv / 200.0 > 3.0, "checks roll twice with advantage or disadvantage (%.1f apart)" % (adv / 200.0))

    # ---- the whole blow: armor class, then hit locations
    var hcombat := _comp(hero, "combat") as GMCombatComponent
    var fhealth := _comp(foe, "health") as GMHealthComponent
    events.clear()
    for i in 60:
        hcombat.attack(foe)
    var rolled := events.filter(func(e: Dictionary) -> bool: return e.name == "attack_roll")
    var missed := rolled.filter(func(e: Dictionary) -> bool: return not e.payload.hit)
    var located := events.filter(func(e: Dictionary) -> bool: return e.name == "hit_location")
    _check(rolled.size() == 60 and not missed.is_empty() and located.size() == rolled.size() - missed.size(), "each attack rolls; only hits reach a body region (%d of 60 hit)" % located.size())
    _check(located.any(func(e: Dictionary) -> bool: return float(e.payload.absorbed) > 0.0), "worn mail then absorbs part of a hit")
    _check(fhealth.current_health < 100000.0, "and the rest wounds")

    # ---- beasts without sheets
    var wolf := await _spawn("wolf", "", {}, 1, false)
    var w := _rolls(wolf, hero, 300)
    _check(w.all(func(r: Dictionary) -> bool: return is_equal_approx(float(r.total) - float(r.natural), 3.0)), "a beast without a sheet rolls with the module's unsheeted bonus (+3)")
    _check(w.filter(func(r: Dictionary) -> bool: return r.hit and not r.crit).all(func(r: Dictionary) -> bool: return is_equal_approx(float(r.damage), 5.0)), "and deals its attack power")
    var hw := _rolls(hero, wolf, 300)
    _check(_rate(hw) > 0.7, "and has the unsheeted armor class (10)")

    # ---- spells with conditions
    var mage := await _spawn("mage", "sage", {"STR": 8, "DEX": 12, "CON": 12, "INT": 18, "WIS": 18, "CHA": 10}, 9)
    var msheet := _comp(mage, "sheet") as GMSheetComponent
    msheet.spells = ["hold_person"]
    msheet.skills["mysticism"] = 9
    for n in [hero, sage, wolf]:
        n.global_position = Vector2(0, 600)
    mage.global_position = Vector2(-200, 0)
    foe.global_position = Vector2(60, 0)
    var held := false
    for i in 20:
        msheet.cast_ready_at = 0.0
        msheet.trackers["mana"] = 999.0
        GMMagic.cast(mage, "hold_person", {"target": foe})
        for f in 30:
            await get_tree().physics_frame
        if (_comp(foe, "effects") as GMEffectsComponent).has_effect("spell:hold_person:paralyze"):
            held = true
            break
    _check(held and not GMCombatRules.can_act(foe), "Hold Person paralyzes")
    GMMagic.end_concentration(mage)
    _check(GMCombatRules.can_act(foe), "and ends with the caster's concentration")
    _finished = true
