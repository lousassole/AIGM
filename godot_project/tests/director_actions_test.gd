extends Node
## Headless test: Director action handlers in the vertical slice, with results reported back.
## Run: godot --headless --path godot_project res://tests/director_actions_test.tscn

var failures: Array[String] = []
var results: Array = []
var result_events: Array = []

func _check(condition: bool, label: String) -> void:
    if condition:
        print("PASS  %s" % label)
    else:
        print("FAIL  %s" % label)
        failures.append(label)

func _ready() -> void:
    GMCheckpoints.file_dirs = ["user://dat_files/agents", "user://dat_files/director_memory"]
    GMDirector.director_action_result.connect(func(a: Dictionary, r: Dictionary) -> void: results.append({"type": a.type, "r": r}))
    GMEvents.event_published.connect(func(n: StringName, p: Dictionary) -> void:
        if String(n).begins_with("director_result."):
            result_events.append({"name": String(n), "payload": p}))
    await _run()
    print("---")
    print("%d failure(s)" % failures.size())
    get_tree().quit(1 if failures.size() > 0 else 0)

func _last() -> Dictionary:
    return results[-1].r if not results.is_empty() else {}

func _frames(n: int) -> void:
    for i in n:
        await get_tree().physics_frame

func _run() -> void:
    # Registry without the slice.
    _check(not GMDirector.has_action_handler("issue_agent_instruction"), "no handler by default")
    GMDirector.request_action("issue_agent_instruction", {"agent_id": "mara", "text": "guard the gate", "decision": "dec_9"})
    _check(_last().status == "unhandled", "an action with no handler reports unhandled")
    _check(result_events[-1].name == "director_result.unhandled" and result_events[-1].payload.decision == "dec_9", "result event carries the decision id")
    var custom := func(p: Dictionary) -> Dictionary: return {"ok": true, "detail": "told %s" % p.agent_id}
    GMDirector.register_action_handler("issue_agent_instruction", custom)
    GMDirector.request_action("issue_agent_instruction", {"agent_id": "mara"})
    _check(_last().status == "applied" and _last().detail == "told mara", "registered handler runs and reports")
    GMDirector.register_action_handler("issue_agent_instruction", func(_p: Dictionary) -> Variant: return 5)
    GMDirector.request_action("issue_agent_instruction", {})
    _check(_last().status == "failed", "a handler without a result dictionary counts as failed")
    GMDirector.unregister_action_handler("issue_agent_instruction")
    GMDirector.set_gm_override(true)
    var before := results.size()
    GMDirector.request_action("issue_agent_instruction", {})
    _check(results.size() == before, "GM override stops handlers from running")
    GMDirector.set_gm_override(false)

    # The slice.
    var slice: Node2D = load("res://scenes/vertical_slice.tscn").instantiate()
    add_child(slice)
    await _frames(2)
    GMDirector.permissions["request_encounter"] = true
    GMDirector.permissions["modify_world"] = true
    _check(GMDirector.has_action_handler("request_encounter") and GMDirector.has_action_handler("propose_quest"), "slice registers its handlers")

    GMDirector.request_action("propose_quest", {"title": "Clear the road", "count": 2})
    _check(_last().status == "failed" and "request an encounter" in _last().detail, "bounty needs raiders first")
    GMDirector.request_action("request_encounter", {"count": 2})
    _check(_last().status == "applied" and slice.raiders.size() == 2, "encounter spawns two raiders")
    _check(slice.raiders[0].global_position.distance_to(slice.player.global_position) > 100.0, "raiders spawn away from the player")
    GMDirector.request_action("request_encounter", {"count": 2})
    _check(slice.raiders.size() == 3 and "1 raider" in _last().detail, "the raider cap limits a second wave")
    GMDirector.request_action("request_encounter", {"count": 1})
    _check(_last().status == "failed", "a full camp refuses more raiders")

    GMDirector.request_action("propose_quest", {"title": "Clear the road", "count": 2, "decision": "dec_1"})
    _check(_last().status == "applied", "bounty posted")
    GMDirector.request_action("propose_quest", {"title": "Again", "count": 1})
    _check(_last().status == "failed" and "already active" in _last().detail, "one bounty at a time")
    GMDirector.request_action("propose_quest", {"objective": "fetch_water"})
    _check(_last().status == "failed", "unknown objective refused")
    slice._refresh_ui()
    _check("Clear the road: 0/2" in str(GMUI.get_value("quest.progress")), "HUD shows the bounty")

    # Save, change the world, load: raiders and bounty progress come back.
    _check(GMSaves.save_game("director_actions_test"), "save with raiders and bounty")
    var victim: Node2D = slice.raiders[0]
    slice._runtime_for(victim).get_component_by_type("health").apply_damage(9999.0)
    await _frames(2)
    _check(slice.raiders.size() == 2, "defeated raider leaves the list")
    slice._refresh_ui()
    _check("Clear the road: 1/2" in str(GMUI.get_value("quest.progress")), "bounty counts the kill")
    _check(GMSaves.load_game("director_actions_test"), "load")
    slice._rebind_runtime_references()
    slice._refresh_ui()
    _check("Defeat the raider 0/1" in str(GMUI.get_value("quest.progress")), "main quest shows whole numbers after load")
    slice._rebind_runtime_references()
    await _frames(2)
    slice._refresh_ui()
    _check(slice.raiders.size() == 3, "raiders restored and rebound after load")
    _check("Clear the road: 0/2" in str(GMUI.get_value("quest.progress")), "bounty progress restored after load")

    # The player strikes the nearest foe.
    var near: Node2D = slice.raiders[1]
    near.global_position = slice.player.global_position + Vector2(30, 0)
    var hp: float = slice._runtime_for(near).get_component_by_type("health").current_health
    for i in 20:  # d20 attacks can miss (docs/COMBAT.md)
        slice.player_combat.set("_cooldown_remaining", 0.0)
        slice._player_attack()
        if slice._runtime_for(near).get_component_by_type("health").current_health < hp:
            break
    _check(slice._runtime_for(near).get_component_by_type("health").current_health < hp, "attack hits the nearest raider")

    GMDirector.request_action("modify_world", {"time_of_day": "night"})
    _check(_last().status == "applied" and slice._shade.color == slice.TIMES_OF_DAY["night"], "night falls")
    GMDirector.request_action("modify_world", {"flood": true})
    _check(_last().status == "failed", "other world changes are refused")
    GMDirector.request_action("modify_world", {"time_of_day": "eclipse"})
    _check(_last().status == "failed", "unknown time of day refused")

    slice.queue_free()
    await _frames(2)
    _check(not GMDirector.has_action_handler("request_encounter"), "handlers leave with the slice")
    GMSaves.delete_save("director_actions_test") if GMSaves.has_method("delete_save") else null
