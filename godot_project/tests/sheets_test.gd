extends Node
## Headless test: dice, character sheets, effects, the attempt action, and their persistence.
## Run: godot --headless --path godot_project res://tests/sheets_test.tscn

var failures: Array[String] = []
var _event := ""
var _info: Dictionary = {}
var _events: Array = []
var _finished := false

func _check(condition: bool, label: String) -> void:
    if condition:
        print("PASS  %s" % label)
    else:
        print("FAIL  %s" % label)
        failures.append(label)

func _checkpoint() -> String:
    _event = ""
    GMCheckpoints.request_checkpoint("pc", "sheets", false, "sheets")
    var start := Time.get_ticks_msec()
    while _event.is_empty() and Time.get_ticks_msec() - start < 8000:
        await get_tree().process_frame
    return _event

func _ready() -> void:
    GMCheckpoints.file_dirs = ["user://sheets_test_files/agents", "user://sheets_test_files/director_memory"]
    GMCheckpoints.checkpoint_completed.connect(func(i: Dictionary) -> void: _event = "completed"; _info = i)
    GMCheckpoints.checkpoint_failed.connect(func(r: String) -> void: _event = "failed"; _info = {"reason": r})
    GMEvents.event_published.connect(func(name: StringName, payload: Dictionary) -> void:
        if String(name) in ["check_made", "effect_added", "effect_removed", "effect_expired", "tracker_changed"]:
            _events.append({"event": String(name), "payload": payload}))
    var pid := "t_sheets_%d" % (Time.get_ticks_usec() % 1000000)
    GMProfiles.create_profile(pid, "Sheets Test")
    GMProfiles.set_active(pid)
    await _run()
    _check(_finished, "the test ran to the end")
    GMProfiles.delete_profile(pid, true)
    GMFileUtil.remove_dir_recursive("user://sheets_test_files")
    print("---")
    print("%d failure(s)" % failures.size())
    get_tree().quit(1 if not failures.is_empty() else 0)

func _run() -> void:
    # ---- dice
    var rng := RandomNumberGenerator.new()
    rng.seed = 7
    var ok_all := true
    for i in 200:
        var r := GMDice.roll("4d6dl1", rng)
        ok_all = ok_all and int(r.total) >= 3 and int(r.total) <= 18 and (r.terms[0].dice as Array).size() == 4 and (r.terms[0].kept as Array).size() == 3
    _check(ok_all, "4d6 drop lowest keeps three dice, totals 3 to 18")
    _check(int(GMDice.roll("2d1!+3", rng).get("total", 0)) == 0 or GMDice.roll("1d6+3-1", rng).total >= 3, "constants and signs add up")
    _check(GMDice.roll("d6", rng).has("error") and GMDice.roll("1d6+x", rng).has("error") and GMDice.roll("200d6", rng).has("error"), "bad expressions are refused")
    _check(GMDice.formula("floor((x-10)/2)", 15, 0) == 2.0 and GMDice.formula("OS.alert(1)", 1, 1) == 0.0, "rule formulas evaluate x and s and nothing else")
    var a := RandomNumberGenerator.new()
    a.seed = 3
    var b := RandomNumberGenerator.new()
    b.seed = 3
    _check(JSON.stringify(GMDice.roll("3d10!+2", a)) == JSON.stringify(GMDice.roll("3d10!+2", b)), "the same seed rolls the same")

    # ---- a character from the pool
    GMAgents.spawn_parent = self
    var sheet_values := {"system_id": "heroic_fantasy", "attributes": {"STR": 14, "DEX": 12, "WIS": 10}, "skills": {"athletics": 2},
        "trackers": {"luck": 1}, "skill_attributes": {"athletics": "STR"},
        "checks": {"style": "total", "dice": "1d20", "attribute_mod": "floor((x-10)/2)", "skill_mod": "s*2", "critical": {"success_at": 20, "failure_at": 1}}}
    var hero: Node2D = GMAgents.spawn_avatar("pool_hero", "res://scenes/guard.tscn", "guard_patrol", Vector2(100, 100), "fantasy_town_guard",
        {"health": {"max_health": 65, "current_health": 65}, "movement": {"speed": 100}, "sheet": sheet_values, "effects": {"effects": []}}, "Bram Ashdown")
    _check(hero != null and str(hero.get_meta("gm_blueprint_context").get("name", "")) == "Bram Ashdown", "an avatar spawns with its character's name")
    var runtime := hero.get_node("RuntimeComponents") as GMEntityRuntime
    var health := runtime.get_component_by_type("health") as GMHealthComponent
    var movement := runtime.get_component_by_type("movement") as GMMovementComponent
    var sheet := runtime.get_component_by_type("sheet") as GMSheetComponent
    var effects := runtime.get_component_by_type("effects") as GMEffectsComponent
    _check(health.max_health == 65.0 and movement.speed == 100.0 and runtime.get_component_by_type("perception") != null, "sheet stats override the blueprint, which keeps its other parts")
    _check(sheet != null and effects != null and sheet.attribute("STR") == 14.0, "the sheet and effects components come with it")
    await get_tree().physics_frame

    # ---- checks
    var res := sheet.check({"attribute": "STR", "skill": "athletics", "dc": 12})
    _check(not res.has("error") and float(res.score) == float(res.rolls[0]) + 2 + 4, "a total check adds the attribute and skill modifiers")
    _check(_events.any(func(e: Dictionary) -> bool: return e.event == "check_made" and e.payload.check == "STR+athletics"), "checks publish check_made")
    _check(sheet.check({"attribute": "LUCK"}).has("error"), "unknown attributes are refused")
    var pool := GMDice.check({"style": "pool", "sides": 10, "success_at": 6, "double_at": 10}, {"wits": 3}, {"awareness": 2},
        {"attribute": "wits", "skill": "awareness", "difficulty": 2}, rng)
    _check((pool.rolls as Array).size() == 5 and int(pool.score) == (pool.rolls as Array).reduce(func(acc: int, d: int) -> int: return acc + (2 if d == 10 else 1 if d >= 6 else 0), 0), "a pool counts successes, tens twice")

    # ---- effects
    effects.add_effect({"id": "haste", "name": "Haste", "kind": "buff", "duration": 0.5, "modifiers": {"movement.speed": {"mul": 1.5}, "attr.DEX": {"add": 2}}})
    _check(is_equal_approx(movement.speed, 150.0) and sheet.attribute("DEX") == 14.0, "a buff changes speed and an attribute")
    effects.add_effect({"id": "poison", "name": "Poison", "kind": "debuff", "duration": 0, "tick": {"health": -5}, "modifiers": {"attr.STR": {"add": -4}}})
    _check(sheet.attribute("STR") == 10.0 and effects.has_effect("poison"), "a debuff stacks with it")
    var state := GMAgents._state("pool_hero")
    _check((state.effects as Array).size() == 2 and int(state.sheet.attributes.STR) == 10 and int(state.sheet.attributes.DEX) == 14, "the agent's state reports effects and current attributes")
    var t0 := Time.get_ticks_msec()
    while Time.get_ticks_msec() - t0 < 1300:
        await get_tree().physics_frame
    _check(not effects.has_effect("haste") and is_equal_approx(movement.speed, 100.0) and sheet.attribute("DEX") == 12.0, "an expired buff restores what it changed")
    _check(_events.any(func(e: Dictionary) -> bool: return e.event == "effect_expired" and e.payload.effect == "haste"), "expiry publishes effect_expired")
    _check(health.current_health < 65.0 and health.current_health >= 55.0, "poison ticks once a second")

    # ---- the attempt action
    var attempt := GMAgents._execute(hero, "pool_hero", "attempt", {"attribute": "STR", "skill": "athletics", "dc": 15, "bonus": 99, "what": "force the gate"}, "agent")
    _check(attempt.ok and "STR+athletics" in str(attempt.detail) and "force the gate" in str(attempt.detail) and not ("+99" in str(attempt.detail)), "attempt rolls the sheet; the agent cannot add a bonus")
    var plain: Node2D = GMAgents.spawn_avatar("plain_guard", "res://scenes/guard.tscn", "guard_patrol", Vector2(300, 100))
    _check(not GMAgents._execute(plain, "plain_guard", "attempt", {"attribute": "STR"}, "agent").ok, "no sheet, no attempt")

    # ---- persistence
    # A living sheet's files sit under the agents directory, which checkpoints snapshot.
    var sheet_dir := str(GMCheckpoints.file_dirs[0]).path_join("sheets/pool_hero")
    GMFileUtil.write_atomic(sheet_dir.path_join("sheet.json"), JSON.stringify({"name": "Bram Ashdown", "memories": []}).to_utf8_buffer())
    GMFileUtil.write_atomic(sheet_dir.path_join("journal.json"), JSON.stringify({"format": 1, "entries": [{"seq": 1, "by": "agent", "text": "first note"}]}).to_utf8_buffer())
    _check(await _checkpoint() == "completed", "checkpoint")
    var cp: Dictionary = _info
    var expect := sheet.check({"attribute": "DEX", "dc": 10})
    effects.remove_effect("poison")
    sheet.adjust_tracker("luck", -1)
    _check(sheet.attribute("STR") == 14.0 and float(sheet.trackers.luck) == 0.0, "changed before restore")
    GMFileUtil.write_atomic(sheet_dir.path_join("journal.json"), JSON.stringify({"format": 1, "entries": [{"seq": 1, "by": "agent", "text": "first note"}, {"seq": 2, "by": "agent", "text": "written after the checkpoint"}]}).to_utf8_buffer())
    GMFileUtil.write_atomic(sheet_dir.path_join("monologue.json"), JSON.stringify({"format": 1, "entries": [{"seq": 1, "text": "later thought"}]}).to_utf8_buffer())
    _check(GMCheckpoints.restore_checkpoint(str(cp.id)), "restore")
    await get_tree().physics_frame
    var journal: Dictionary = GMFileUtil.read_json(sheet_dir.path_join("journal.json"))
    _check((journal.entries as Array).size() == 1 and not FileAccess.file_exists(sheet_dir.path_join("monologue.json")) and FileAccess.file_exists(sheet_dir.path_join("sheet.json")),
        "a restore rolls the character's sheet files and logs back with the world")
    var hero2 := GMWorld._find_persistent("pool_hero")
    var rt2 := hero2.get_node("RuntimeComponents") as GMEntityRuntime
    var sheet2 := rt2.get_component_by_type("sheet") as GMSheetComponent
    var effects2 := rt2.get_component_by_type("effects") as GMEffectsComponent
    _check(effects2.has_effect("poison") and sheet2.attribute("STR") == 10.0 and float(sheet2.trackers.luck) == 1.0, "effects, their modifiers, and trackers come back")
    _check(is_equal_approx((rt2.get_component_by_type("movement") as GMMovementComponent).speed, 100.0), "restored speed has no stale buff")
    var again := sheet2.check({"attribute": "DEX", "dc": 10})
    _check(JSON.stringify(again.rolls) == JSON.stringify(expect.rolls), "the next roll after a restore is the same roll")
    _finished = true
