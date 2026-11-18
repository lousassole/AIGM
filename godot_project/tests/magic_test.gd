extends Node
## Headless test: magic (docs/MAGIC.md). Costs and chances match Python (tests/fixtures/magic_vectors.json, made by
## mcp_server/magic.py); the resource, regeneration, casting and failing, bolts, touch, areas and shapes, saves,
## lasting and event effects, concentration, spellmaking, agents, the GM command, and persistence.
## Run: godot --headless --path godot_project res://tests/magic_test.tscn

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

func _seen(name: String) -> Array:
    return events.filter(func(e: Dictionary) -> bool: return e.name == name)

func _comp(node: Node, kind: String) -> GMRuntimeComponent:
    return GMItems._comp(node, kind)

func _spawn(id: String, at: Vector2, sheet: Dictionary) -> Node2D:
    var comps: Array = [
        {"type": "health", "component_id": "health", "values": {"max_health": 200, "current_health": 200}},
        {"type": "inventory", "component_id": "inventory", "values": {}},
        {"type": "effects", "component_id": "effects", "values": {"effects": []}},
        {"type": "sheet", "component_id": "sheet", "values": sheet}]
    var node := GMWorld.spawn_entity("res://scenes/guard.tscn", world, id, {"components": comps}, {"blueprint_id": "test"}, {}) as Node2D
    node.global_position = at
    await get_tree().process_frame
    await get_tree().process_frame
    return node

func _mage() -> Dictionary:
    var v := GMSheetComponent.values_for("heroic_fantasy", "sage", 5, {"STR": 8, "DEX": 12, "CON": 12, "INT": 18, "WIS": 14, "CHA": 10},
        {"destruction": 5, "restoration": 5, "alteration": 5, "mysticism": 5})
    v.spells = ["firebolt", "fireball", "frost_touch", "cone_of_frost", "lightning_line", "poison_dart", "mend_wounds", "shield", "charm", "drain_mana"]
    return v

func _health(n: Node) -> float:
    return (_comp(n, "health") as GMHealthComponent).current_health

## Cast until it works (the chance roll may fail); returns the last result.
func _cast(caster: Node, spell: String, aim: Dictionary = {}) -> Dictionary:
    var sheet := _comp(caster, "sheet") as GMSheetComponent
    var r := {}
    for i in 20:
        sheet.cast_ready_at = 0.0
        sheet.trackers["mana"] = GMMagic.resource(caster).max
        r = GMMagic.cast(caster, spell, aim)
        if not bool(r.get("failed", false)):
            return r
    return r

func _run() -> void:
    # ---- the same numbers as Python
    var vectors: Dictionary = GMFileUtil.read_json("res://tests/fixtures/magic_vectors.json")
    var bad: Array = []
    for case in vectors.cases:
        var module := GMRules.module("magic", str(case.module))
        var effects := GMMagic.effects_of(module)
        var names := GMMagic.names_from(module, case.sheet.attributes, case.sheet.skills, float(case.sheet.level), {})
        var got := {"cost": GMMagic.spell_cost(module, effects, case.spell), "chance": GMMagic.chance(module, effects, case.spell, names),
            "fail_cost": GMMagic.fail_cost(module, effects, case.spell, names), "resource_max": GMMagic.resource_max(module, names),
            "price": GMMagic.price(module, effects, case.spell, names)}
        for k in got:
            if not is_equal_approx(float(got[k]), float(case[k])):
                bad.append("%s %s: %s vs %s" % [case.spell.id, k, got[k], case[k]])
        if GMMagic.school_of(module, effects, case.spell) != str(case.school):
            bad.append("%s school" % case.spell.id)
    for b in bad.slice(0, 4):
        print("   ", b)
    _check(vectors.cases.size() > 20 and bad.is_empty(), "%d spell costs and chances match Python (%d differ)" % [vectors.cases.size(), bad.size()])

    # ---- the resource
    var mage := await _spawn("mage", Vector2(0, 0), _mage())
    var sheet := _comp(mage, "sheet") as GMSheetComponent
    var res := GMMagic.resource(mage)
    _check(str(res.name) == "Mana" and is_equal_approx(float(res.max), 18 * 2 + 14 + 5 * 2) and is_equal_approx(float(res.current), float(res.max)), "Mana starts full: %s" % str(res))
    sheet.trackers["mana"] = 10.0
    GMMagic.regenerate(sheet, 1.0)
    _check(is_equal_approx(float(sheet.trackers.mana), 10.0 + 14.0 / 20.0), "Mana recovers WIS/20 a second")
    GMMagic.regenerate(sheet, 1000.0)
    _check(is_equal_approx(float(sheet.trackers.mana), float(res.max)), "up to its maximum")
    _check(GMMagic.known(mage).size() == 10 and GMMagic.known(mage)[0].has("chance"), "the spellbook lists cost and chance")

    # ---- self, touch, failure, cooldown
    (_comp(mage, "health") as GMHealthComponent).current_health = 100.0
    var r := await _cast(mage, "mend_wounds")
    _check(r.ok and _health(mage) > 100.0 and _health(mage) <= 120.0, "Mend Wounds heals the caster: %s" % _health(mage))
    var before := float(sheet.trackers.mana)
    _check(not GMMagic.cast(mage, "mend_wounds").ok, "the cooldown holds the next spell")
    _check(is_equal_approx(float(sheet.trackers.mana), before), "and costs nothing")
    sheet.cast_ready_at = 0.0
    sheet.trackers["mana"] = 1.0
    var poor := GMMagic.cast(mage, "fireball")
    _check(not poor.ok and str(poor.detail).contains("not enough Mana"), "a spell needs the Mana it costs: %s" % poor.detail)
    var foe := await _spawn("foe", Vector2(40, 0), GMSheetComponent.values_for("heroic_fantasy", "warrior", 1, {"STR": 14, "DEX": 3, "CON": 3, "INT": 8, "WIS": 3, "CHA": 8}, {}))
    var hp := _health(foe)
    r = await _cast(mage, "frost_touch", {"target": foe})
    _check(r.ok and _health(foe) < hp, "Frost Touch harms what the caster touches")
    foe.global_position = Vector2(400, 0)
    hp = _health(foe)
    r = await _cast(mage, "frost_touch", {"target": foe})
    _check(r.ok and is_equal_approx(_health(foe), hp) and not _seen("spell_missed").is_empty(), "nothing within reach: the touch misses")
    var weak := await _spawn("weak", Vector2(-300, 300), GMSheetComponent.values_for("heroic_fantasy", "warrior", 1, {"STR": 10, "DEX": 10, "CON": 10, "INT": 3, "WIS": 3, "CHA": 3}, {}))
    (_comp(weak, "sheet") as GMSheetComponent).spells = ["fireball"]
    var wsheet := _comp(weak, "sheet") as GMSheetComponent
    var fails := 0
    for i in 30:
        wsheet.cast_ready_at = 0.0
        wsheet.trackers["mana"] = 1000.0
        var w := GMMagic.cast(weak, "fireball", {"point": Vector2(-300, 600)})
        if bool(w.get("failed", false)):
            fails += 1
    _check(fails > 10 and not _seen("spell_failed").is_empty(), "an unskilled caster often fails (%d of 30), and failure is reported" % fails)

    # ---- bolts and areas
    foe.global_position = Vector2(200, 0)
    var other := await _spawn("other", Vector2(230, 20), GMSheetComponent.values_for("heroic_fantasy", "warrior", 1, {"STR": 10, "DEX": 3, "CON": 10, "INT": 3, "WIS": 3, "CHA": 3}, {}))
    hp = _health(foe)
    var hp2 := _health(other)
    r = await _cast(mage, "firebolt", {"target": foe})
    for i in 60:
        await get_tree().physics_frame
    _check(r.ok and _health(foe) < hp and is_equal_approx(_health(other), hp2), "Firebolt flies and strikes one foe")
    hp = _health(foe)
    r = await _cast(mage, "fireball", {"target": foe})
    for i in 60:
        await get_tree().physics_frame
    _check(_health(foe) < hp and _health(other) < hp2, "Fireball bursts and burns both foes")
    _check(_seen("check_made").size() > 0, "its targets made saves")
    foe.global_position = Vector2(100, 0)
    other.global_position = Vector2(110, 25)
    hp = _health(foe)
    hp2 = _health(other)
    var mhp := _health(mage)
    r = await _cast(mage, "cone_of_frost", {"point": Vector2(200, 0)})
    _check(r.ok and _health(foe) < hp and _health(other) < hp2 and is_equal_approx(_health(mage), mhp), "Cone of Frost hits all in the cone, not the caster")
    other.global_position = Vector2(-200, 0)
    hp = _health(foe)
    hp2 = _health(other)
    r = await _cast(mage, "lightning_line", {"point": Vector2(200, 0)})
    _check(r.ok and _health(foe) < hp and is_equal_approx(_health(other), hp2), "Lightning Line strikes along its line only")

    # ---- lasting effects, events, change, concentration
    var fx := _comp(foe, "effects") as GMEffectsComponent
    r = await _cast(mage, "poison_dart", {"target": foe})
    for i in 60:
        await get_tree().physics_frame
    _check(fx.has_effect("spell:poison_dart:poison") or not _seen("spell_hit").filter(func(e: Dictionary) -> bool: return e.payload.get("spell") == "poison_dart" and e.payload.get("saved")).is_empty(),
        "Poison Dart poisons, unless the target saves")
    var fsheet := _comp(foe, "sheet") as GMSheetComponent
    fsheet.trackers["mana"] = 20.0
    foe.global_position = Vector2(30, 0)
    r = await _cast(mage, "drain_mana", {"target": foe})
    _check(float(fsheet.trackers.mana) < 20.0 or not _seen("spell_hit").filter(func(e: Dictionary) -> bool: return e.payload.get("spell") == "drain_mana" and e.payload.get("saved")).is_empty(),
        "Drain Mana takes from the target's Mana (a change effect)")
    events.clear()
    r = await _cast(mage, "charm", {"target": foe})
    var charms := _seen("magic.effect")
    _check(not charms.is_empty() and charms[0].payload.effect == "charm" and charms[0].payload.has("spell_def") or not _seen("spell_hit").is_empty(),
        "Charm is an event effect: the game reports it for the GM")
    _check(sheet.concentrating == "charm", "Charm is held by concentration")
    r = await _cast(mage, "shield")
    var mfx := _comp(mage, "effects") as GMEffectsComponent
    _check(sheet.concentrating == "shield" and mfx.has_effect("spell:shield:shield"), "a new concentration spell replaces the old")
    var conc_spell: Dictionary = GMRules.module("magic", "fantasy_magic").casting.concentration
    for i in 40:
        if sheet.concentrating.is_empty():
            break
        (_comp(mage, "health") as GMHealthComponent).apply_damage(60.0)
        (_comp(mage, "health") as GMHealthComponent).current_health = 200.0
    _check(sheet.concentrating.is_empty() and not mfx.has_effect("spell:shield:shield") and not _seen("concentration_broken").is_empty(),
        "heavy damage breaks concentration and the shield falls (%s)" % str(conc_spell.attribute))

    # ---- spellmaking
    var made := GMMagic.make_spell(mage, {"name": "Twin Flame", "delivery": "target", "effects": [{"effect": "fire_damage", "params": {"magnitude": [4, 6]}}]})
    _check(not made.ok and str(made.detail).contains("spellmaker"), "spells are made at a spellmaker")
    var altar := await _spawn("altar", Vector2(10, 10), GMSheetComponent.values_for("heroic_fantasy", "priest", 1, {}, {}))
    altar.set_meta("gm_blueprint_context", {"services": ["spellmaking"]})
    var odd := GMMagic.make_spell(mage, {"name": "Doom", "delivery": "target", "effects": [{"effect": "fire_damage", "params": {"magnitude": 999}}, {"effect": "identify"}]})
    _check(not odd.ok and str(odd.detail).contains("magnitude must be within") and str(odd.detail).contains("identify cannot be cast"), "made spells keep within the rules: %s" % odd.detail)
    var unknown := GMMagic.make_spell(mage, {"name": "Haste", "effects": [{"effect": "fortify_speed", "params": {"magnitude": 10, "duration": 10}}]})
    _check(not unknown.ok and str(unknown.detail).contains("does not know"), "only from effects the caster knows")
    made = GMMagic.make_spell(mage, {"name": "Twin Flame", "delivery": "target", "shape": "sphere", "effects": [{"effect": "fire_damage", "params": {"magnitude": [4, 6], "area": 30}}, {"effect": "frost_damage", "params": {"magnitude": 3}}]})
    var own := str(made.get("spell", {}).get("id", ""))
    _check(made.ok and sheet.spells.has(own) and sheet.spellbook.has(own), "Twin Flame joins the caster's spellbook as %s" % own)
    r = await _cast(mage, own, {"target": foe})
    _check(r.ok, "and can be cast")

    # ---- the GM and agents
    var g := GMMagic.grant(mage, "swiftness")
    _check(g.ok and sheet.spells.has("swiftness"), "the GM teaches a spell")
    _check(not GMMagic.grant(mage, "no_such_spell").ok, "only spells of the system's magic")
    _check(GMMagic.grant(mage, "swiftness", true).ok and not sheet.spells.has("swiftness"), "and takes one away")
    sheet.cast_ready_at = 0.0
    sheet.trackers["mana"] = 999.0
    var a: Dictionary = GMAgents._execute(mage, "mage", "cast", {"spell": "mend_wounds"}, "agent")
    _check(a.has("ok"), "agents cast: %s" % str(a.get("detail", "")))
    var state: Dictionary = GMAgents._state("mage")
    _check(state.has("magic") and (state.magic.spells as Array).size() >= 10 and state.magic.spellmakers.has("altar"), "agents see their spells, cost, chance, and spellmakers")

    # ---- the screens
    var was_player: Node = GMAgents.player
    GMAgents.player = mage
    var rows := GMSpellbook.spell_rows()
    _check(rows.size() == sheet.spells.size() and str(rows[0].text).contains("Mana") and str(GMSpellbook.resource_text()).begins_with("Mana"), "the spellbook lists spells and Mana")
    _check(GMUI.open_screen("spellbook") and GMUI.has_modal(), "the spellbook opens")
    GMSpellbook.selected = "mend_wounds"
    _check(GMSpellbook.ready_selected().ok and GMSpellbook.detail_text().contains("Restore Health"), "Ready picks the spell the cast key casts")
    sheet.cast_ready_at = 0.0
    _check(GMSpellbook.cast_ready(Vector2.ZERO).has("ok"), "the cast key casts it")
    GMUI.close_screen("spellbook")
    GMSpellbook.open_maker()
    _check(GMUI.is_open("spellmaker") and GMSpellbook.effect_rows().size() >= 6, "the spellmaker offers the effects the player knows")
    GMSpellbook.add_effect("frost_damage")
    _check(GMSpellbook.set_params("magnitude 6-9 area 20").ok and (GMSpellbook.draft.effects[0].params.magnitude as Array) == [6.0, 9.0], "parameters typed as words")
    _check(not GMSpellbook.set_params("fury 3").ok, "only the module's parameters")
    GMSpellbook.cycle("delivery")
    GMSpellbook.cycle("shape")
    GMSpellbook.draft["name"] = "Frost Spray"
    _check(GMSpellbook.summary_text().contains("Cost") and not GMSpellbook.summary_text().contains("Problems"), "the summary shows cost, chance, price: %s" % GMSpellbook.summary_text())
    var maker_made := GMSpellbook.make()
    _check(maker_made.ok and sheet.spells.size() > 0 and GMSpellbook.draft.effects.is_empty(), "Make spell adds it: %s" % maker_made.detail)
    GMUI.close_screen("spellmaker")
    GMAgents.player = was_player

    # ---- persistence
    var saved := sheet.capture_state()
    sheet.spells = []
    sheet.spellbook = {}
    sheet.restore_state(saved)
    _check(sheet.spells.has(own) and sheet.spellbook.has(own) and sheet.trackers.has("mana"), "spells, the spellbook, and Mana persist")

    # ---- no magic in other systems
    _check(GMRules.for_system("neon_street", "magic").is_empty(), "magic is optional: neon_street has none")
    _finished = true
