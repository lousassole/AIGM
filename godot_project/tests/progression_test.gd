extends Node
## Headless test: learning by doing and resting (docs/PROGRESSION.md). Checks, blows, and spells exercise skills
## until ranks rise; switching the module off stops it. Resting passes game hours, restores health and Mana,
## refuses with enemies near, clears conditions on a long rest, and can be switched off.
## Run: godot --headless --path godot_project res://tests/progression_test.tscn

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

func _spawn(id: String, faction: String, at: Vector2) -> Node2D:
    var comps: Array = [
        {"type": "health", "component_id": "health", "values": {"max_health": 100, "current_health": 100}},
        {"type": "inventory", "component_id": "inventory", "values": {}},
        {"type": "effects", "component_id": "effects", "values": {"effects": []}},
        {"type": "faction", "component_id": "faction", "values": {"faction_id": faction, "relationships": {"heroes": "hostile"} if faction == "raiders" else {"raiders": "hostile"}}},
        {"type": "combat", "component_id": "combat", "values": {"attack_power": 5, "attack_range": 100, "attack_cooldown": 0.0, "targeting": "hostile"}},
        {"type": "sheet", "component_id": "sheet", "values": GMSheetComponent.values_for("heroic_fantasy", "sage", 3,
            {"STR": 12, "DEX": 12, "CON": 12, "INT": 16, "WIS": 14, "CHA": 10}, {"perception": 0, "athletics": 0, "destruction": 1})}]
    var node := GMWorld.spawn_entity("res://scenes/guard.tscn", world, id, {"components": comps}, {"blueprint_id": "test"}, {}) as Node2D
    node.global_position = at
    await get_tree().process_frame
    await get_tree().process_frame
    return node

func _run() -> void:
    var hero := await _spawn("hero", "heroes", Vector2.ZERO)
    var sheet := _comp(hero, "sheet") as GMSheetComponent
    var module := GMProgression.module_for(sheet)
    _check(not module.is_empty() and bool(module.enabled), "heroic_fantasy learns by doing")

    # ---- checks
    events.clear()
    var tries := 0
    while int(sheet.skills.perception) == 0 and tries < 50:
        sheet.check({"attribute": "WIS", "skill": "perception", "dc": 12})
        tries += 1
    _check(int(sheet.skills.perception) == 1 and tries > 3, "searching raises Perception (after %d checks)" % tries)
    var improved := events.filter(func(e: Dictionary) -> bool: return e.name == "skill_improved")
    _check(not improved.is_empty() and improved[0].payload.by == "use", "and reports skill_improved")
    _check(events.any(func(e: Dictionary) -> bool: return e.name == "experience_gained" and str(e.payload.why).begins_with("practice")), "a raise earns experience")
    var progress := GMProgression.progress_of(sheet)
    _check(progress.has("perception") and float(progress.perception.need) == 40.0, "practice toward the next rank shows: %s" % JSON.stringify(progress.get("perception", {})))

    # ---- blows and spells
    var foe := await _spawn("foe", "raiders", Vector2(30, 0))
    var before := float(sheet.exercise.get("athletics", 0.0))
    var combat := _comp(hero, "combat") as GMCombatComponent
    for i in 5:
        combat._cooldown_remaining = 0.0
        combat.attack(foe)
    _check(float(sheet.exercise.get("athletics", 0.0)) > before or int(sheet.skills.athletics) > 0, "blows exercise the weapon style's skill (athletics)")
    sheet.spells = ["firebolt"]
    var casts := 0
    for i in 60:
        sheet.cast_ready_at = 0.0
        sheet.trackers["mana"] = 999.0
        if GMMagic.cast(hero, "firebolt", {"point": Vector2(0, 500)}).ok:
            casts += 1
        if int(sheet.skills.destruction) >= 2:
            break
    _check(int(sheet.skills.destruction) >= 2, "casting raises Destruction (%d casts)" % casts)
    sheet.skills["destruction"] = 5
    sheet.exercise["destruction"] = 0.0
    GMProgression.used(sheet, "cast", "destruction", {"cost": 100.0})
    _check(int(sheet.skills.destruction) == 5 and float(sheet.exercise.destruction) == 0.0, "ranks stop at the system's maximum")

    # ---- switched off
    module["enabled"] = false
    var still := float(sheet.exercise.get("perception", 0.0))
    for i in 10:
        sheet.check({"attribute": "WIS", "skill": "perception", "dc": 12})
    _check(is_equal_approx(float(sheet.exercise.get("perception", 0.0)), still), "with the module off, use teaches nothing")
    module["enabled"] = true
    var saved := sheet.capture_state()
    sheet.exercise = {}
    sheet.restore_state(saved)
    _check(is_equal_approx(float(sheet.exercise.get("perception", 0.0)), still), "practice persists")

    # ---- rest
    var health := _comp(hero, "health") as GMHealthComponent
    health.current_health = 10.0
    sheet.trackers["mana"] = 0.0
    var refused := GMRest.rest(hero, 8)
    _check(not refused.ok and str(refused.detail).contains("enemies"), "no rest with an enemy near")
    foe.global_position = Vector2(5000, 0)
    var hours := GMRest.hours_to_recover(hero)
    _check(hours > 1 and hours <= 24, "a full recovery takes %d hours" % hours)
    var fx := _comp(hero, "effects") as GMEffectsComponent
    fx.add_effect({"id": "scared", "condition": "frightened", "duration": 9999.0})
    var day_before := GMClock.minutes
    var r := GMRest.rest(hero, 2)
    _check(r.ok and r.hours == 2 and is_equal_approx(GMClock.minutes - day_before, 120.0), "two hours of rest pass two game hours")
    _check(health.current_health > 10.0 and float(sheet.trackers.mana) > 0.0, "and restore health and Mana")
    _check(fx.has_effect("scared"), "a short rest leaves conditions")
    r = GMRest.rest(hero, 8)
    _check(is_equal_approx(health.current_health, health.max_health) and is_equal_approx(float(sheet.trackers.mana), float(GMMagic.resource(hero).max)), "a long rest restores everything")
    _check(not fx.has_effect("scared") and (r.cleared as Array).has("frightened"), "and clears lingering conditions")
    _check(events.any(func(e: Dictionary) -> bool: return e.name == "rest_ended"), "and reports rest_ended")

    # ---- the screen and agents
    var was: Node = GMAgents.player
    GMAgents.player = hero
    health.current_health = 50.0
    _check(GMUI.open_screen("rest") and str(GMRestUI.status_text()).contains("Health 50"), "Z opens the rest screen with health and Mana")
    _check(GMRestUI.rest(1) and str(GMRestUI.message).begins_with("Rested 1 hour"), "a button rests")
    GMUI.close_screen("rest")
    GMAgents.player = was
    var a: Dictionary = GMAgents._execute(hero, "hero", "rest", {"hours": 1}, "agent")
    _check(bool(a.get("ok", false)), "agents rest: %s" % str(a.get("detail", "")))
    var state: Dictionary = GMAgents._state("hero")
    _check(state.has("practice") and state.has("rest"), "agents see their practice and rest")

    # ---- switched off
    var rest_module := GMRest.module_for(hero)
    rest_module["enabled"] = false
    _check(not GMRest.rest(hero, 1).ok, "with the rest module off, nobody rests")
    rest_module["enabled"] = true
    _finished = true
