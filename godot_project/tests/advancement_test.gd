extends Node
## Headless test: character advancement. The shared cases (tests/fixtures/advancement_vectors.json, made by
## mcp_server/advancement.py) must come out the same here; then experience, levels, raises, approval,
## awards from checks, defeats, quests, and the GM, the character sheet screen, and persistence.
## Run: godot --headless --path godot_project res://tests/advancement_test.tscn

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
    world = Node2D.new()
    add_child(world)
    await _run()
    _check(_finished, "the test ran to the end")
    print("---")
    print("%d failure(s)" % failures.size())
    get_tree().quit(1 if not failures.is_empty() else 0)

static func _close(a: Variant, b: Variant) -> bool:
    if (a is float or a is int) and (b is float or b is int):
        return absf(float(a) - float(b)) < 0.0001
    if a is Dictionary and b is Dictionary:
        if (a as Dictionary).size() != (b as Dictionary).size():
            return false
        for k in a:
            if not (b as Dictionary).has(k) or not _close(a[k], b[k]):
                return false
        return true
    if a == null or b == null:
        return a == b
    return a == b

func _spawn(id: String, values: Dictionary, extra: Array = []) -> Node2D:
    var comps: Array = [{"type": "sheet", "component_id": "sheet", "values": values}, {"type": "effects", "component_id": "effects", "values": {"effects": []}}]
    comps.append_array(extra)
    var node := GMWorld.spawn_entity("res://scenes/guard.tscn", world, id, {"components": comps}, {"blueprint_id": "test"}, {}) as Node2D
    await get_tree().process_frame
    return node

func _named(event: String) -> Array:
    return _events.filter(func(e: Array) -> bool: return e[0] == event)

func _run() -> void:
    # ---- the same answers as Python
    var vectors: Dictionary = GMFileUtil.read_json("res://tests/fixtures/advancement_vectors.json")
    for case in vectors.cases:
        var sys := GMSheetComponent.load_system(str(case.system_id))
        var rules: Dictionary = sys.advancement
        var levels_ok := true
        for x in case.levels:
            levels_ok = levels_ok and GMAdvancement.level_for(rules, float(x)) == int(case.levels[x])
        _check(levels_ok, "%s: levels from experience match Python" % case.system_id)
        var costs_ok := true
        for c in case.costs:
            var got := GMAdvancement.cost(rules, str(c[0]), float(c[1]), float(c[1]) + 1.0)
            costs_ok = costs_ok and (got == -1.0 if c[2] == null else _close(got, c[2]))
        _check(costs_ok, "%s: raise costs match Python" % case.system_id)
        var state := GMAdvancement.new_state()
        var awards_ok := true
        for a in case.awards:
            var r := GMAdvancement.award(rules, state, float(a.amount))
            state = r.state
            awards_ok = awards_ok and _close(r.state, a.state) and _close(r.gained, a.gained)
        _check(awards_ok, "%s: awards, levels gained, and points match Python" % case.system_id)
        var derive_ok := true
        for d in case.derive:
            var got := GMAdvancement.derive(sys, d.attributes, d.skills, int(d.level), d.numbers)
            derive_ok = derive_ok and _close(got, d.result)
            if not _close(got, d.result):
                print("  derive ", got, " expected ", d.result)
        _check(derive_ok, "%s: derived and component values match Python" % case.system_id)
        var raises_ok := true
        for r in case.raises:
            var attrs: Dictionary = case.derive[0].attributes
            var skills: Dictionary = case.derive[0].skills
            var got := GMAdvancement.raise_check(sys, {"attributes": attrs, "skills": skills, "archetype": ""}, r.state, str(r.kind), str(r.id))
            raises_ok = raises_ok and bool(got.ok) == bool(r.ok) and (not bool(r.ok) or _close(got.cost, r.cost))
        _check(raises_ok, "%s: which raises are allowed, and their price, match Python" % case.system_id)

    # ---- a fantasy warrior levels up
    var fighter_values := GMSheetComponent.values_for("heroic_fantasy", "warrior", 1, {"STR": 15, "DEX": 13, "CON": 14, "INT": 10, "WIS": 12, "CHA": 8}, {"athletics": 1})
    _check(_close(fighter_values.numbers, {"hit_die": 10}) and fighter_values.trackers.has("luck") and fighter_values.skill_attributes.athletics == "STR", "values_for fills numbers, trackers, and skill links from the system")
    var fighter := await _spawn("adv_fighter", fighter_values, [
        {"type": "health", "component_id": "health", "values": {"max_health": 60, "current_health": 60}},
        {"type": "combat", "component_id": "combat", "values": {"attack_power": 50, "attack_range": 400, "attack_cooldown": 0.0, "targeting": "any"}}])
    var sheet := GMAgents._component(fighter, "sheet")
    var health := GMAgents._component(fighter, "health")
    _check(sheet.level == 1 and float(sheet.progress.xp) == 0.0, "a new character starts at level 1 with no experience")
    _events.clear()
    var gained: Dictionary = sheet.gain_xp(1000.0, "testing")
    _check(sheet.level == 3 and int(gained.levels) == 2 and int(sheet.progress.points.skill) == 2, "1000 experience reaches level 3 with two skill points")
    _check(_named("level_up").size() == 1 and _named("experience_gained").size() == 1, "events: experience_gained and level_up")
    # hp = max(1, 10 + 2 + (level-1)*(6+2)) -> 12 at level 1, 28 at level 3; health gains (28-12)*5 = 80
    _check(is_equal_approx(health.max_health, 60.0 + 80.0) and GMAgents._component(fighter, "effects").has_effect("advancement"), "levels raise derived health through the advancement effect")
    _check(sheet.raise_rating("skill", "athletics").ok and int(sheet.skills.athletics) == 2 and int(sheet.progress.points.skill) == 1, "a skill point raises a skill")
    _check(not sheet.raise_rating("attribute", "STR").ok, "no attribute points: no attribute raise")
    sheet.gain_xp(1700.0)
    _check(sheet.level == 4 and int(sheet.progress.points.attribute) == 2, "level 4 grants two attribute points")
    var power_before := float(GMCombatRules.summary_of(fighter).attack_bonus)
    _check(sheet.raise_rating("attribute", "STR").ok and sheet.raise_rating("attribute", "STR").ok and int(sheet.attributes.STR) == 17, "attribute points raise Strength twice")
    _check(float(GMCombatRules.summary_of(fighter).attack_bonus) > power_before, "and Strength raises the attack bonus (d20 combat)")
    _check(not sheet.raise_rating("skill", "no_such").ok and not sheet.raise_rating("spell", "x").ok, "unknown ratings and kinds are refused")

    # ---- defeating a foe earns the foe award
    var dummy := GMWorld.spawn_entity("res://scenes/guard.tscn", world, "adv_dummy", {"components": [
        {"type": "health", "component_id": "health", "values": {"max_health": 10, "current_health": 10}}]}, {"blueprint_id": "test"}, {}) as Node2D
    dummy.global_position = fighter.global_position + Vector2(20, 0)
    await get_tree().process_frame
    var xp_before := float(sheet.progress.xp)
    var swings := 0
    while is_equal_approx(float(sheet.progress.xp), xp_before) and swings < 40:  # d20 blows may miss
        GMAgents._component(fighter, "combat")._cooldown_remaining = 0.0
        GMAgents._component(fighter, "combat").attack(dummy)
        swings += 1
    _check(is_equal_approx(float(sheet.progress.xp), xp_before + 50.0), "the blow that defeats a foe earns 50 experience")
    _check(not _named("defeated").is_empty() and _named("defeated")[-1][1].target_id == "adv_dummy", "and publishes defeated")

    # ---- the GM approves an agent's raise when the system asks for approval
    var rules: Dictionary = GMSheetComponent._systems.heroic_fantasy.advancement
    rules["approval"] = "gm"
    sheet.gain_xp(4000.0)
    var asked: Dictionary = sheet.raise_rating("skill", "perception", "agent")
    _check(asked.ok and bool(asked.get("pending", false)) and sheet.pending.size() == 1 and int(sheet.skills.get("perception", 0)) == 0, "with approval gm, an agent's raise waits")
    _check(sheet.raise_rating("skill", "survival", "player").ok, "the player's raises never wait")
    GMAgents._dispatch({"kind": "gm_advance", "entity_id": "adv_fighter", "op": "approve", "index": 0})
    _check(int(sheet.skills.get("perception", 0)) == 1 and sheet.pending.is_empty() and bool(_named("gm_advance.result")[-1][1].ok), "the GM approves it through the bridge")
    rules["approval"] = "auto"

    # ---- agents spend their own points; the GM awards experience
    GMAgents._assigned["adv_fighter"] = {"agent_id": "adv_agent", "control_mode": "autonomous"}
    var spent: Dictionary = GMAgents._agent_action("adv_fighter", "advance", {"kind": "skill", "id": "lore"})
    _check(spent.ok and int(sheet.skills.get("lore", 0)) == 1, "an agent raises its own skill with the advance action")
    var st: Dictionary = GMAgents._state("adv_fighter").sheet
    _check(st.level == sheet.level and st.progress.has("points") and st.skills.lore == 1, "the agent's state carries level, progress, and skills")
    var before_gm := float(sheet.progress.xp)
    GMAgents._dispatch({"kind": "gm_award", "entity_id": "adv_fighter", "amount": 125, "reason": "a fine speech"})
    _check(is_equal_approx(float(sheet.progress.xp), before_gm + 125.0), "the GM awards experience through the bridge")
    GMAgents._assigned.erase("adv_fighter")

    # ---- the spend model: experience is the currency
    var elder := await _spawn("adv_elder", GMSheetComponent.values_for("gothic_nocturne", "elder", 1, {"strength": 2, "dexterity": 2, "stamina": 2,
        "charisma": 3, "manipulation": 3, "composure": 4, "intelligence": 3, "wits": 2, "resolve": 2}, {"brawl": 2}))
    var es := GMAgents._component(elder, "sheet")
    es.gain_xp(20.0)
    _check(es.level == 1 and es.raise_rating("attribute", "strength").ok and is_equal_approx(float(es.progress.spent), 15.0), "raising Strength to 3 costs 15 experience")
    _check(not es.raise_rating("skill", "brawl").ok, "brawl to 3 costs 9 and only 5 is left")

    # ---- successful checks earn experience where the system says so (neon street: 2)
    var fixer := await _spawn("adv_fixer", GMSheetComponent.values_for("neon_street", "fixer", 1, {"INT": 6, "REF": 6, "DEX": 6, "TECH": 4, "COOL": 8,
        "WILL": 5, "LUCK": 4, "MOVE": 5, "BODY": 6, "EMP": 6}, {"bribery": 4}))
    var fs := GMAgents._component(fixer, "sheet")
    var successes := 0
    for i in 10:
        var r: Dictionary = fs.check({"attribute": "COOL", "skill": "bribery", "dc": 10})
        successes += 1 if bool(r.success) else 0
    _check(successes > 0 and is_equal_approx(float(fs.progress.xp), successes * 2.0), "each successful check earns 2 experience (%d successes)" % successes)
    _check(not fs.raise_rating("attribute", "COOL").ok, "this system never raises attributes")

    # ---- casting onto a live avatar gives it a sheet (gm_sheet)
    var extra := GMWorld.spawn_entity("res://scenes/guard.tscn", world, "adv_extra", {"components": [
        {"type": "movement", "component_id": "movement", "values": {"speed": 80}}]}, {"blueprint_id": "test", "name": "Somebody"}, {}) as Node2D
    await get_tree().process_frame
    GMAgents._assigned["adv_extra"] = {"agent_id": "extra_agent", "control_mode": "autonomous"}
    _check(GMAgents.missing_sheets() == ["adv_extra"], "an agent-played NPC without a sheet is reported")
    GMAgents._dispatch({"kind": "gm_sheet", "entity_id": "adv_extra", "name": "Wenna Hale", "components": {
        "sheet": GMSheetComponent.values_for("heroic_fantasy", "warrior", 2, {"STR": 12, "DEX": 12, "CON": 12, "INT": 12, "WIS": 12, "CHA": 12}, {}),
        "effects": {"effects": []}, "bogus": {"x": 1}}})
    var attached := GMAgents._component(extra, "sheet")
    var stored: Array = (extra.get_meta("gm_entity_definition") as Dictionary).components
    _check(attached != null and attached.level == 2 and GMAgents._component(extra, "movement") != null, "gm_sheet attaches a sheet and keeps the avatar's other components")
    _check(stored.map(func(c: Dictionary) -> String: return str(c.type)) == ["movement", "sheet", "effects"], "the stored definition carries them, so saves and respawns keep the sheet")
    _check(str(extra.get_meta("gm_blueprint_context").name) == "Wenna Hale" and GMAgents.missing_sheets().is_empty(), "the avatar takes the character's name; nothing is missing")
    GMAgents._dispatch({"kind": "gm_sheet", "entity_id": "adv_extra", "components": {"sheet": GMSheetComponent.values_for("heroic_fantasy", "warrior", 5, {"STR": 12}, {})}})
    _check(GMAgents._component(extra, "sheet").level == 5 and (extra.get_meta("gm_entity_definition") as Dictionary).components.size() == 3, "casting again replaces the sheet, not adds a second")
    GMAgents._assigned.erase("adv_extra")
    GMWorld.despawn_entity("adv_extra")

    # ---- persistence
    var saved: Dictionary = sheet.capture_state()
    var level_saved: int = sheet.level
    sheet.gain_xp(100000.0)
    sheet.restore_state(saved)
    _check(sheet.level == level_saved and _close(sheet.progress, saved.progress), "capture and restore keep level and progress")

    # ---- the player's sheet and screen
    var player_values := GMSheetComponent.player_values()
    _check(player_values.system_id == "heroic_fantasy" and player_values.attributes.STR == 15, "the player's starting sheet loads from content/characters/player.json")
    var hero := await _spawn("adv_hero", player_values, [{"type": "health", "component_id": "health", "values": {"max_health": 100, "current_health": 100}}])
    GMAgents.player = hero
    var hs := GMAgents._component(hero, "sheet")
    hs.gain_xp(300.0)
    GMUI.open_screen("character_sheet")
    _check(str(GMUI.get_value("sheet.title")).contains("level 2") and str(GMUI.get_value("sheet.progress")).contains("1 skill point"), "the character screen shows level and points")
    var skills_list: Array = GMUI.get_value("sheet.skills")
    _check(skills_list.size() == 19 and str(skills_list[0].text) == "Athletics 1  (+1: 1 pt)", "skills list each rating with the price of a raise")
    _check(not GMUI.dispatch({"action": "sheet_raise"}) and str(GMUI.get_value("sheet.message")).contains("Select"), "Raise needs a selection")
    GMUI.dispatch({"action": "sheet_select"}, "skill:stealth")
    _check(GMUI.dispatch({"action": "sheet_raise"}) and int(hs.skills.stealth) == 1, "selecting a skill and pressing Raise spends the point")
    GMUI.close_all()
    GMAgents.player = null
    for id in ["adv_fighter", "adv_dummy", "adv_elder", "adv_fixer", "adv_hero"]:
        GMWorld.despawn_entity(id)
    _finished = true
