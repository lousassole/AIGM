extends Node
## Headless test: the game clock, resident schedules (suggested routines, agent overrides, mandatory events,
## attendance), and quests (offers, objectives, rewards, deadlines, persistence, Director hooks).
## Run: godot --headless --path godot_project res://tests/time_quests_test.tscn

const ROOT := "user://time_quests_test"
var failures: Array[String] = []
var demo: Node2D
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
    GMCheckpoints.request_checkpoint("pc", "time_quests", false, "time_quests")
    var start := Time.get_ticks_msec()
    while _event.is_empty() and Time.get_ticks_msec() - start < 8000:
        await get_tree().process_frame
    return _event

func _frames(n: int) -> void:
    for i in n:
        await get_tree().physics_frame

func _ready() -> void:
    GMCheckpoints.file_dirs = ["user://time_quests_files/agents", "user://time_quests_files/director_memory"]
    GMCheckpoints.checkpoint_completed.connect(func(i: Dictionary) -> void: _event = "completed"; _info = i)
    GMCheckpoints.checkpoint_failed.connect(func(r: String) -> void: _event = "failed"; _info = {"reason": r})
    GMEvents.event_published.connect(func(name: StringName, payload: Dictionary) -> void: _events.append([String(name), payload]))
    var pid := "t_time_quests_%d" % (Time.get_ticks_usec() % 1000000)
    GMProfiles.create_profile(pid, "Time Quests Test")
    GMProfiles.set_active(pid)
    GMFileUtil.remove_dir_recursive(ROOT)
    await _run()
    _check(_finished, "the test ran to the end")
    if is_instance_valid(demo):
        demo.queue_free()
        await get_tree().process_frame
    GMRegions.stop()
    GMProfiles.delete_profile(pid, true)
    GMFileUtil.remove_dir_recursive(ROOT)
    GMFileUtil.remove_dir_recursive("user://time_quests_files")
    print("---")
    print("%d failure(s)" % failures.size())
    get_tree().quit(1 if not failures.is_empty() else 0)

func _named(event: String) -> Array:
    return _events.filter(func(e: Array) -> bool: return e[0] == event)

func _run() -> void:
    # ---- clock
    GMClock.running = false
    GMClock.set_time(1, 22, 30)
    _check(GMClock.text() == "Day 1, 22:30" and GMClock.phase() == "night", "set_time and the readable time")
    _events.clear()
    GMClock.advance(150.0)
    var hours: Array = _named("clock.hour").map(func(e: Array) -> int: return int(e[1].hour))
    _check(hours == [23, 0, 1] and _named("clock.day").size() == 1 and GMClock.day() == 2 and GMClock.text() == "Day 2, 01:00", "advancing announces every hour and the new day")
    _check(GMClockManager.parse("06:30") == 390 and GMClockManager.parse("25:00") == -1 and GMClockManager.format(1500) == "01:00", "parse and format")
    _check(GMClockManager.within(30, 1320, 360) and not GMClockManager.within(400, 1320, 360) and GMClockManager.within(500, 480, 720), "spans that wrap past midnight")
    var saved := GMClock.capture()
    GMClock.set_time(5, 12)
    _check(GMClock.restore(saved) and GMClock.text() == "Day 2, 01:00" and not GMClock.validate({"minutes": -5}), "the clock captures and restores")

    # ---- routines and events, by role and time
    var s := GMSchedules
    _check(s.plan_for("shopkeeper", 1, 600).doing == "minding the shop" and s.plan_for("shopkeeper", 1, 600).at == "work", "a shopkeeper minds the shop at 10:00")
    _check(s.plan_for("resident", 1, 60).at == "home" and s.plan_for("resident", 1, 23 * 60).doing == "sleeping", "residents sleep at home across midnight")
    _check(s.plan_for("innkeeper", 1, 60).doing == "serving", "an innkeeper serves past midnight")
    var muster := s.plan_for("guard", 4, 6 * 60 + 10)
    _check(bool(muster.mandatory) and muster.event == "muster" and muster.at == "square", "the guards' morning muster is mandatory")
    _check(s.plan_for("shopkeeper", 3, 600).event == "market_day" and s.plan_for("shopkeeper", 4, 600).event == "", "market day comes every seventh day (day 3, not day 4)")
    _check(s.plan_for("resident", 3, 600).event == "market_crowd" and not bool(s.plan_for("resident", 3, 600).mandatory), "residents may come to market; it is not mandatory for them")
    _check(s.plan_for("resident", 5, 18 * 60 + 30).event == "town_meeting" and bool(s.plan_for("resident", 5, 18 * 60 + 30).mandatory), "the town meeting binds every role")
    _check(s.plan_for("nobody_role", 1, 600).doing == "errands", "an unknown role follows the resident routine")

    # ---- the demo town lives its day
    GMRegions.region_root = ROOT.path_join("regions")
    GMClock.set_time(1, 10, 0)
    demo = load("res://scenes/open_world.tscn").instantiate()
    add_child(demo)
    await _frames(6)
    var town: Dictionary = GMRegions.manifest_of("r_0_0")
    _check(bool(town.get("settlement", false)) and (town.residents as Array).all(func(r: Dictionary) -> bool: return r.has("home") and r.has("work")), "every resident has a home and a workplace")
    var shopkeeper := ""
    var guard := ""
    var townsman := ""
    for slot in town.residents:
        if slot.role == "shopkeeper" and shopkeeper.is_empty():
            shopkeeper = str(slot.id)
        if slot.role == "guard" and guard.is_empty():
            guard = str(slot.id)
        if slot.role == "resident" and townsman.is_empty():
            townsman = str(slot.id)
    _check(not shopkeeper.is_empty() and not guard.is_empty() and not townsman.is_empty(), "the town has a shopkeeper, a guard, and a townsman")
    var floor_of := func(building_id: String) -> Rect2:
        for b in town.buildings:
            if str(b.id) == building_id:
                return Rect2(float(b.floor[0]), float(b.floor[1]), float(b.floor[2]), float(b.floor[3]))
        return Rect2()
    var slot_of := func(id: String) -> Dictionary:
        return (town.residents as Array).filter(func(r: Dictionary) -> bool: return r.id == id)[0]
    var shop_slot: Dictionary = slot_of.call(shopkeeper)
    var plan: Dictionary = s.plan_of(shopkeeper)
    _check(plan.get("doing", "") == "minding the shop" and (plan.points as Array).all(func(p: Vector2) -> bool: return floor_of.call(str(shop_slot.work)).has_point(p)), "at 10:00 the shopkeeper's AI heads into the shop")
    var sm: Node = GMAgents._component(GMAgents._find(shopkeeper), "state_machine")
    _check(sm != null and Vector2(float(sm.config.patrol_points[0][0]), float(sm.config.patrol_points[0][1])) == plan.points[0], "the plan drives the state machine's patrol points")
    GMClock.set_time(1, 23, 0)
    s.refresh()
    plan = s.plan_of(shopkeeper)
    _check(plan.get("doing", "") == "sleeping" and floor_of.call(str(shop_slot.home)).has_point(plan.points[0]), "at 23:00 the shopkeeper goes home to sleep")
    var walker := GMAgents._find(shopkeeper) as Node2D
    var before := walker.global_position
    GMClock.running = false
    await _frames(30)
    _check(walker.global_position.distance_to(plan.points[0]) < before.distance_to(plan.points[0]), "and walks toward home")

    # ---- an agent may change the day; the routine stays a suggestion
    GMAgents._assigned[townsman] = {"agent_id": "test_agent", "control_mode": "autonomous"}
    GMAgents._pending.erase(townsman)
    GMClock.set_time(2, 7, 59)
    s.refresh()
    GMClock.set_time(2, 8, 1)
    s.refresh()
    var seen: Array = (GMAgents._pending.get(townsman, []) as Array).filter(func(o: Dictionary) -> bool: return o.event == "schedule.changed")
    _check(not seen.is_empty() and seen[-1].payload.doing == "errands" and not bool(seen[-1].payload.mandatory) and str(seen[-1].payload.note).contains("suggestion"), "the agent hears its new block, marked as a suggestion")
    var state: Dictionary = GMAgents._state(townsman)
    _check(state.get("schedule", {}).get("now", {}).get("doing", "") == "errands" and state.get("time", {}).get("clock", "") == "08:01", "the agent's state carries its schedule and the time")
    var townsman_node := GMAgents._find(townsman) as Node2D
    var away := GMAgents._agent_action(townsman, "move", {"x": townsman_node.global_position.x + 64.0, "y": townsman_node.global_position.y})
    _check(away.ok and not GMAgents.is_following(townsman) and bool(GMAgents._component(townsman_node, "state_machine").suspended), "an agent's own move takes over from the routine")
    _check(GMAgents._agent_action(townsman, "schedule", {"op": "follow"}).ok and GMAgents.is_following(townsman), "schedule follow hands the NPC back to its routine")
    _check(not GMAgents._agent_action(townsman, "schedule", {"op": "nap"}).ok, "unknown schedule ops are refused")

    # ---- mandatory events: attendance, excuses
    var guards: Array = (town.residents as Array).filter(func(r: Dictionary) -> bool: return r.role == "guard").map(func(r: Dictionary) -> String: return str(r.id))
    GMClock.set_time(3, 6, 0)
    _events.clear()
    s.refresh()
    _check(bool(s.plan_of(guard).get("mandatory", false)), "at 06:00 the guard is due at the muster")
    (GMAgents._find(guard) as Node2D).global_position = s.plan_of(guard).points[0]
    s._watch_attendance()
    if guards.size() > 1:
        GMAgents._assigned[guards[1]] = {"agent_id": "test_agent_2", "control_mode": "autonomous"}
        (GMAgents._find(guards[1]) as Node2D).global_position = Vector2(-4000, -4000)
        _check(GMAgents._agent_action(guards[1], "schedule", {"op": "excuse", "reason": "nursing a wound"}).ok, "an agent can excuse its NPC from a mandatory event")
    _check(not GMAgents._agent_action(townsman, "schedule", {"op": "excuse", "reason": "busy"}).ok, "no excuse is needed when nothing mandatory is due")
    GMClock.set_time(3, 6, 35)
    s.refresh()
    var records: Array = _named("schedule.attendance").map(func(e: Array) -> Dictionary: return e[1])
    var mine: Array = records.filter(func(r: Dictionary) -> bool: return r.entity_id == guard)
    _check(mine.size() == 1 and mine[0].result == "attended" and mine[0].event == "muster", "a guard who reached the square attended")
    if guards.size() > 1:
        var other: Array = records.filter(func(r: Dictionary) -> bool: return r.entity_id == guards[1])
        _check(other.size() == 1 and other[0].result == "excused" and other[0].excuse == "nursing a wound", "an absent guard with an excuse is excused")
        GMAgents._assigned.erase(guards[1])

    # ---- any agent-controllable entity can follow a schedule
    var base: Vector2 = demo.player.global_position
    var wild: Node = GMAgents.spawn_avatar("wild_1", "res://scenes/guard.tscn", "guard_patrol", base + Vector2(200, 160))
    await get_tree().process_frame
    _check(wild != null and GMSchedules.schedule_of(wild).get("role", "") == "raider", "an entity outside a town follows its blueprint's routine")
    var own := [{"from": "00:00", "to": "12:00", "at": "post", "doing": "keeping watch"}, {"from": "12:00", "to": "00:00", "at": "home", "doing": "resting"}]
    var post := base + Vector2(260, 220)
    GMClock.set_time(3, 9, 0)
    _check(not GMSchedules.set_schedule("wild_1", {"routine": "astronaut"}).ok, "an unknown routine without blocks is refused")
    _check(GMSchedules.set_schedule("wild_1", {"routine": "sentry", "blocks": own, "places": {"post": [post.x, post.y]}}).ok, "any entity can be given a schedule of its own")
    var wplan: Dictionary = GMSchedules.plan_of("wild_1")
    _check(wplan.get("doing", "") == "keeping watch" and (wplan.points[0] as Vector2) == post, "its own block sends it to its own place")
    var wsm: Node = GMAgents._component(wild, "state_machine")
    _check(Vector2(float(wsm.config.patrol_points[0][0]), float(wsm.config.patrol_points[0][1])) == post, "through its component AI")
    GMClock.set_time(3, 13, 0)
    GMSchedules.refresh()
    var home_pt: Array = GMSchedules.schedule_of(wild).home
    _check(GMSchedules.plan_of("wild_1").doing == "resting" and (GMSchedules.plan_of("wild_1").points[0] as Vector2).distance_to(Vector2(float(home_pt[0]), float(home_pt[1]))) < 1.0, "a place the schedule does not name falls back to where it stood")
    GMAgents._dispatch({"kind": "gm_schedule", "entity_id": "wild_1", "op": "set", "schedule": {"routine": "guard", "places": {}}})
    _check(GMSchedules.describe("wild_1").role == "guard" and not _named("gm_schedule.result").is_empty() and bool(_named("gm_schedule.result")[-1][1].ok), "the GM's bridge command assigns a routine")
    GMClock.set_time(4, 6, 10)
    GMSchedules.refresh()
    _check(bool(GMSchedules.plan_of("wild_1").get("mandatory", false)), "an assigned guard joins the guards' mandatory muster")
    GMAgents._dispatch({"kind": "gm_schedule", "entity_id": "wild_1", "op": "clear"})
    _check(GMSchedules.schedule_of(wild).get("role", "") == "raider" and GMSchedules.describe("wild_1").role == "raider", "clearing returns it to its blueprint's routine")

    # An entity with movement but no component AI walks its schedule through scheduled moves.
    var bare := GMWorld.spawn_entity("res://scenes/guard.tscn", demo.world, "bare_1", {"components": [
        {"type": "movement", "component_id": "movement", "values": {"speed": 120}}]}, {"blueprint_id": "bare"}, {}) as Node2D
    bare.global_position = base + Vector2(-120, 140)
    await get_tree().process_frame
    var spot: Vector2 = bare.global_position + Vector2(-96, 0)
    GMClock.set_time(4, 9, 0)
    _check(GMSchedules.set_schedule("bare_1", {"routine": "own", "blocks": [{"from": "00:00", "to": "00:00", "at": "spot", "doing": "standing about"}], "places": {"spot": [spot.x, spot.y]}}).ok, "an entity without component AI takes a schedule")
    GMSchedules._drive()
    _check(GMAgents.is_schedule_moving("bare_1") and GMAgents.is_following("bare_1"), "it gets a scheduled move, and still counts as following")
    var start_d := bare.global_position.distance_to(spot)
    await _frames(30)
    _check(bare.global_position.distance_to(spot) < start_d, "and walks toward its place")
    GMAgents._assigned["bare_1"] = {"agent_id": "bare_agent", "control_mode": "autonomous"}
    var wait: Dictionary = GMAgents._agent_action("bare_1", "wait", {})
    _check(wait.ok and not GMAgents.is_schedule_moving("bare_1"), "any agent action takes over from the scheduled move")
    GMAgents._agent_action("bare_1", "move", {"x": bare.global_position.x, "y": bare.global_position.y + 64.0})
    GMSchedules._drive()
    _check(not GMAgents.is_schedule_moving("bare_1") and not GMAgents.is_following("bare_1"), "while the agent drives, the schedule waits")
    _check(GMAgents._agent_action("bare_1", "schedule", {"op": "follow"}).ok, "schedule follow works for it too")
    GMSchedules._drive()
    _check(GMAgents.is_schedule_moving("bare_1"), "and the schedule resumes")
    _check(GMAgents._state("bare_1").get("schedule", {}).get("now", {}).get("doing", "") == "standing about", "its agent sees its schedule")
    GMAgents._assigned.erase("bare_1")

    # A blueprint may carry a default schedule in metadata.schedule.
    var bp_dir := ROOT.path_join("blueprints")
    DirAccess.make_dir_recursive_absolute(bp_dir)
    GMFileUtil.write_atomic(bp_dir.path_join("night_watch.json"), JSON.stringify({"blueprint_id": "night_watch", "metadata": {"schedule": {"routine": "patron"}}}).to_utf8_buffer())
    var old_root := GMSchedules.blueprint_root
    GMSchedules.blueprint_root = bp_dir
    GMSchedules._blueprint_cache.clear()
    var watcher := GMWorld.spawn_entity("res://scenes/guard.tscn", demo.world, "watch_1", {"components": [
        {"type": "movement", "component_id": "movement", "values": {"speed": 90}}]}, {"blueprint_id": "night_watch"}, {}) as Node2D
    watcher.global_position = base + Vector2(40, 200)
    await get_tree().process_frame
    _check(GMSchedules.schedule_of(watcher).get("role", "") == "patron" and not GMSchedules.plan_of("watch_1").is_empty(), "a blueprint's default schedule applies on spawn")
    _check(GMSchedules.set_schedule("watch_1", {"routine": "guard"}).ok and GMSchedules.schedule_of(watcher).role == "guard", "an assignment overrides the blueprint default")

    # Assignments are saved.
    var saved_assigned := GMSchedules.capture()
    GMSchedules.assigned.clear()
    _check(GMSchedules.restore(saved_assigned) and GMSchedules.assigned.has("watch_1") and GMSchedules.plan_of("watch_1").is_empty(), "assignments come back with a restore, and plans are made afresh")
    await get_tree().process_frame
    _check(not GMSchedules.plan_of("watch_1").is_empty(), "the next refresh points them again")
    GMSchedules.blueprint_root = old_root
    GMSchedules._blueprint_cache.clear()
    for gone in ["wild_1", "bare_1", "watch_1"]:
        GMSchedules.clear_schedule(gone)
        GMWorld.despawn_entity(gone)

    # ---- raiders live a day too; a cast resident keeps its home
    var wild_raiders := get_tree().get_nodes_in_group("gm_persistent").filter(func(n: Node) -> bool:
        var ctx: Variant = n.get_meta("gm_blueprint_context", {})
        return ctx is Dictionary and str(ctx.get("blueprint_id", "")) == "guard_patrol" and not ctx.has("role"))
    _check(not wild_raiders.is_empty() and wild_raiders.all(func(n: Node) -> bool: return GMSchedules.schedule_of(n).get("role", "") == "raider"), "wild raiders follow the raider blueprint's routine (%d)" % wild_raiders.size())
    GMClock.set_time(5, 3, 0)
    var cast_slot: Dictionary = slot_of.call(townsman)
    _check(GMSchedules.set_schedule(townsman, {"routine": "fixer"}).ok, "a resident can be cast with another routine")
    var cast_spec := GMSchedules.schedule_of(GMAgents._find(townsman))
    _check(cast_spec.places.home == str(cast_slot.home) and GMSchedules.plan_of(townsman).doing == "sleeping" and floor_of.call(str(cast_slot.home)).has_point(GMSchedules.plan_of(townsman).points[0]), "and keeps its own home for that routine")
    GMSchedules.set_schedule(townsman, {"routine": "fixer", "places": {"home": [10.0, 20.0]}})
    _check(GMSchedules.plan_of(townsman).points[0] == Vector2(10, 20), "unless the assignment names another")
    GMSchedules.clear_schedule(townsman)
    _check(GMSchedules.schedule_of(GMAgents._find(townsman)).role == "resident", "clearing returns it to its resident routine")

    # ---- quests: an offer from a townsman
    GMClock.set_time(4, 10, 0)
    s.refresh()
    var giver := GMAgents._find(townsman)
    var talk := GMQuests.talk_to(giver)
    _check(talk.ok and talk.has("quest_id") and GMUI.is_open("quest_offer"), "talking to a resident opens a quest offer")
    var offer: Dictionary = GMQuests.quests[talk.quest_id]
    _check(offer.state == "offered" and not str(offer.pitch).is_empty() and not (offer.objectives as Array).is_empty() and GMQuests.offer_text(offer.id).contains("Reward:"), "the offer has a pitch, objectives, and a reward")
    var target_c := Vector2i(int(offer.target.region[0]), int(offer.target.region[1]))
    _check(FileAccess.file_exists(GMRegions.manifest_path(target_c)), "the target region is frozen when the quest names it")
    _check(GMQuests.talk_to(giver).quest_id == offer.id, "talking again shows the same offer")
    _check(GMUI.dispatch({"action": "quest_decline"}) and offer.state == "declined" and not GMUI.is_open("quest_offer"), "declining closes the offer")
    _check(not GMQuests.prepare_offer(townsman).ok, "one offer per giver per day")
    _check(GMAgents._state(townsman).get("quests_given", []).size() == 1, "the giver's agent sees the quests it gave")

    # ---- every kind the world supports, end to end
    var made := {}
    var camp := GMQuests.prepare_offer(shopkeeper, "clear_camp", "gm")
    if camp.ok:
        made["clear_camp"] = camp.quest_id
        GMQuests.current_offer = camp.quest_id
        _check(GMQuests.accept(camp.quest_id).ok and not GMUI.is_open("quest_offer"), "accept the camp quest")
    _check(made.has("clear_camp"), "a camp quest is available near the start")
    if made.has("clear_camp"):
        var q: Dictionary = GMQuests.quests[made.clear_camp]
        var ids: Array = q.objectives[0].ids
        _check(q.state == "active" and ids.size() >= 1 and q.objectives[0].need == ids.size(), "the camp quest names every raider at the camp")
        _check(not GMQuests.targets().is_empty() and not (GMRegions.map_data(8).targets as Array).is_empty(), "the map marks where the quest points")
        GMWorld.destroyed_ids[ids[0]] = true  # one raider died before: it counts at once
        GMQuests._catch_up(q)
        _check(int(q.objectives[0].have) == 1, "targets already gone count at once")
        for id in ids.slice(1):
            GMWorld.entity_despawned.emit(id)
        _check(bool(q.objectives[0].done) and q.state == "active" and GMQuests._current(q).type == "talk", "with the raiders gone, the quest turns to the giver")
        var inv := GMAgents._component(demo.player, "inventory")
        var items_before: int = inv.items.size()
        var report := GMQuests.talk_to(GMAgents._find(shopkeeper))
        _check(report.ok and q.state == "done" and inv.items.size() == items_before + 1, "reporting back completes the quest and pays the reward")
        _check(is_equal_approx(float(GMAgents._component(demo.player, "sheet").progress.xp), 300.0), "a finished quest earns the player its system's quest experience")
        _check(not _named("quest.completed").is_empty() and _named("quest.completed")[-1][1].entity_id == shopkeeper, "quest.completed names the giver, so its agent hears of it")
        _check(GMCanon.journal().any(func(e: Dictionary) -> bool: return str(e.text).begins_with("Completed:")), "the journal records the quest")

    # ---- a delivery: the letter goes in, comes out at the other town
    var letter := GMQuests.prepare_offer(townsman, "deliver", "gm")
    if not letter.ok:  # the townsman's giver slot is busy; any resident will do
        letter = GMQuests.prepare_offer(guards[-1], "deliver", "gm")
    _check(letter.ok, "a delivery quest is available")
    if letter.ok:
        var dq: Dictionary = GMQuests.quests[letter.quest_id]
        GMQuests.accept(dq.id)
        var inv := GMAgents._component(demo.player, "inventory")
        _check(inv.items.any(func(it: Dictionary) -> bool: return it.id == "sealed_letter"), "accepting a delivery hands over the letter")
        var dest := Vector2i(int(dq.target.region[0]), int(dq.target.region[1]))
        demo.player.global_position = Vector2(dest) * 1024.0 + Vector2(512, 512)
        await _frames(6)
        var person := GMAgents._find(str(dq.objectives[0].entity_id))
        _check(person != null and GMQuests.involving(str(dq.objectives[0].entity_id)).size() == 1, "the person to deliver to is in the other town, and knows a quest is about them")
        var done := GMQuests.talk_to(person) if person != null else {}
        _check(dq.state == "done" and not inv.items.any(func(it: Dictionary) -> bool: return it.id == "sealed_letter"), "talking to them takes the letter and finishes the quest")
        demo.player.global_position = Vector2(512, 512)
        await _frames(6)

    # ---- deadlines, abandoning
    var timed := GMQuests.prepare_offer(guard, "clear_camp", "gm")
    if timed.ok:
        var tq: Dictionary = GMQuests.quests[timed.quest_id]
        GMQuests.accept(tq.id)
        _check(float(tq.deadline) > GMClock.minutes, "a timed quest has a deadline")
        GMClock.advance(73.0 * 60.0)
        GMQuests._check_timer = 1.0
        GMQuests._process(0.0)
        _check(tq.state == "failed" and not _named("quest.failed").is_empty(), "the deadline passing fails the quest")
    var later := GMQuests.prepare_offer(shopkeeper, "recover", "gm")
    if later.ok:
        GMQuests.accept(later.quest_id)
        GMUI.open_screen("quests")
        var listed: Array = GMUI.get_value("quests.list")
        _check(listed.size() >= 2 and str(listed[0].id) == later.quest_id, "the quest log lists active quests first")
        _check(GMUI.dispatch({"action": "quest_select"}, later.quest_id) and str(GMUI.get_value("quests.detail")).contains("[ ]"), "selecting shows its objectives")
        _check(GMUI.dispatch({"action": "quest_abandon"}) and GMQuests.quests[later.quest_id].state == "abandoned", "abandon from the quest log")
        GMUI.close_all()

    # ---- persistence
    var stay := GMQuests.prepare_offer(townsman, "delve", "gm")
    if stay.ok:
        GMQuests.accept(stay.quest_id)
    var count_before := GMQuests.quests.size()
    var time_before := GMClock.minutes
    _check(await _checkpoint() == "completed", "checkpoint with quests and the clock")
    var cp: Dictionary = _info
    GMQuests.quests.clear()
    GMClock.set_time(9, 9)
    _check(GMCheckpoints.restore_checkpoint(str(cp.id)), "restore")
    _check(GMQuests.quests.size() == count_before and absf(GMClock.minutes - time_before) < 1.0, "quests and the time come back")
    if stay.ok:
        _check(GMQuests.quests[stay.quest_id].state == "active", "an active quest stays active")

    # ---- the Director
    var proposed: Dictionary = GMQuests._director_quest({"kind": "recover"})
    _check(proposed.has("ok"), "the Director can propose a quest through the nearest resident")
    var spawned: Dictionary = GMQuests._director_encounter({"blueprint": "guard_patrol", "count": 2, "name": "Ambushers"})
    var ambush := get_tree().get_nodes_in_group("gm_persistent").filter(func(n: Node) -> bool: return str(n.get_meta("gm_save_id", "")).begins_with("enc_"))
    _check(spawned.ok and ambush.size() == 2 and ambush.all(func(n: Node) -> bool: return (n as Node2D).global_position.distance_to(demo.player.global_position) > 300.0), "request_encounter spawns out of sight near the player")
    _check(not GMQuests._director_encounter({"blueprint": "../evil"}).ok, "an unsafe blueprint is refused")
    _check(GMDirector.has_action_handler("propose_quest") and GMDirector.has_action_handler("request_encounter"), "the Director's quest and encounter actions have handlers")
    _finished = true
