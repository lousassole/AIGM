extends Node
class_name GMSchedulesManager
## Daily schedules for any entity an agent can control (autoload GMSchedules; see docs/TIME_AND_SCHEDULES.md).
##
## A schedule names a routine (time blocks from content/schedules/routines.json, or its own `blocks`) and the
## places its blocks use. An entity gets one from, in order:
## 1. an assignment (set_schedule: the GM's schedule_assign tool, casting, or a game script); saved;
## 2. its settlement resident slot (routine = its role; home and work = its buildings);
## 3. its blueprint's `metadata.schedule`.
## Places resolve from the schedule's `places` (a point, an area, a list of points, or a building id), then
## from the town around the entity (street, square, patrol, tavern, watch_house, shop), then from its home:
## where it stood when it was first scheduled.
##
## Every few game minutes the scheduler points each scheduled entity at the place of its current block:
## through its component AI (the state machine's patrol), or, for an entity without one, through scheduled
## moves that GMAgents runs while nothing else drives it. An NPC with no agent simply lives its day.
##
## Agents: a routine is a suggestion. An agent changes its NPC's day as needed by acting (a move, a
## routine, a macro); those layers override the schedule. The agent sees its schedule in its state and
## gets a `schedule.changed` observation at every new block. `schedule follow` hands the NPC back to it.
##
## Mandatory events replace the routine for their roles. The NPC heads there on its own; an agent should
## make a best effort to attend. Attendance is recorded when the event ends (`schedule.attendance`, with
## any excuse the agent gave through `schedule excuse`).

signal plan_changed(entity_id: String, plan: Dictionary)

# Distances, intervals, and limits: schedules.* in GMTuning.
const TOWN_PLACES := ["street", "square", "patrol", "tavern", "watch_house", "shop", "work"]
var routines_path := "res://content/schedules/routines.json"
var blueprint_root := "res://content/blueprints"
var routines := {}
var enabled := true
var assigned := {}       # entity_id -> schedule {routine, blocks?, places}: assignments, saved
var _homes := {}         # entity_id -> [x, y]: where it stood when first scheduled, saved
var _plans := {}         # entity_id -> current plan {key, doing, at, from, until, mandatory, event, name, points}
var _driving := {}       # entity_id -> index of the next point, for entities without component AI
var _attending := {}     # "entity_id|event_key" -> {event, name, entity_id, seen, excuse, points}
var _blueprint_cache := {}
var attendance: Array = []
var _last_check := -1
var _drive_timer := 0.0

func _ready() -> void:
    load_routines()
    var clock := get_node_or_null("/root/GMClock")
    if clock != null:
        clock.hour_changed.connect(func(_d: int, _h: int) -> void: refresh())
    var world := get_node_or_null("/root/GMWorld")
    if world != null:
        world.entity_spawned.connect(func(_id: String, entity: Node) -> void: _plan_one.call_deferred(entity))
    var checkpoints := get_node_or_null("/root/GMCheckpoints")
    if checkpoints != null:
        checkpoints.register_provider("schedules", capture, restore, validate)
    var saves := get_node_or_null("/root/GMSaves")
    if saves != null:
        saves.register_extra("schedules", capture, restore)

func load_routines() -> bool:
    var data: Variant = GMFileUtil.read_json(routines_path) if FileAccess.file_exists(routines_path) else null
    routines = data if data is Dictionary and data.get("routines") is Dictionary else {"routines": {}, "events": []}
    return data is Dictionary

func _process(delta: float) -> void:
    var clock := get_node_or_null("/root/GMClock")
    if not enabled or clock == null:
        return
    var slot := int(clock.minutes) / maxi(1, GMTuning.integer("schedules.check_minutes"))
    if slot != _last_check:
        _last_check = slot
        refresh()
    elif not _attending.is_empty():
        _watch_attendance()
    _drive_timer += delta
    if _drive_timer >= GMTuning.number("schedules.drive_seconds"):
        _drive_timer = 0.0
        _drive()

## A spawned entity gets its plan at once, not at the next check. A respawn starts from a fresh plan.
func _plan_one(spawned: Variant) -> void:
    # Untyped: the call is deferred, and an entity freed meanwhile (a region unloading) arrives as a freed object.
    var clock := get_node_or_null("/root/GMClock")
    if clock == null or not is_instance_valid(spawned) or not (spawned is Node) or not (spawned as Node).is_inside_tree():
        return
    var entity: Node = spawned
    var spec := schedule_of(entity)
    if not spec.is_empty():
        _plans.erase(str(entity.get_meta("gm_save_id", "")))
        _apply(entity, spec, clock)

## Re-plan every scheduled entity in the world now.
func refresh() -> void:
    var clock := get_node_or_null("/root/GMClock")
    if clock == null:
        return
    for node in get_tree().get_nodes_in_group("gm_persistent"):
        var spec := schedule_of(node)
        if not spec.is_empty():
            _apply(node, spec, clock)
    _close_attendance(clock)

# ---------------------------------------------------------------- schedules

## Give an entity a schedule: {routine (a routine id, also its role for events), blocks? (its own time
## blocks), places? {name: [x, y] | [x, y, w, h] | [[x, y], ...] | "bld_..."}}. Returns {ok, detail}.
func set_schedule(entity_id: String, spec: Dictionary) -> Dictionary:
    var problems := check(spec)
    if not problems.is_empty():
        return {"ok": false, "detail": "; ".join(problems)}
    if not assigned.has(entity_id) and assigned.size() >= GMTuning.integer("schedules.max_assigned"):
        return {"ok": false, "detail": "too many assigned schedules"}
    assigned[entity_id] = spec.duplicate(true)
    _plans.erase(entity_id)
    _plan_now(entity_id)
    return {"ok": true, "detail": "%s follows the %s routine" % [entity_id, str(spec.get("routine", "own"))]}

## Remove an assignment. A resident or a blueprint default applies again, if there is one.
func clear_schedule(entity_id: String) -> Dictionary:
    var had := assigned.erase(entity_id)
    _plans.erase(entity_id)
    _driving.erase(entity_id)
    _plan_now(entity_id)
    return {"ok": had, "detail": "cleared" if had else "%s had no assigned schedule" % entity_id}

func _plan_now(entity_id: String) -> void:
    var agents := get_node_or_null("/root/GMAgents")
    var clock := get_node_or_null("/root/GMClock")
    var node: Node = agents._find(entity_id) if agents != null else null
    if node != null and clock != null:
        var spec := schedule_of(node)
        if not spec.is_empty():
            _apply(node, spec, clock)

## Problems with a schedule spec. Empty means it can run.
func check(spec: Dictionary) -> Array[String]:
    var errors: Array[String] = []
    var routine := str(spec.get("routine", ""))
    var blocks: Variant = spec.get("blocks")
    if blocks == null and not routines.get("routines", {}).has(routine):
        errors.append("unknown routine %s and no blocks of its own" % routine)
    if blocks != null:
        if not (blocks is Array) or (blocks as Array).is_empty():
            errors.append("blocks must be a non-empty list")
        else:
            for b in blocks:
                if not (b is Dictionary) or GMClockManager.parse(str(b.get("from", ""))) < 0 or GMClockManager.parse(str(b.get("to", ""))) < 0 or str(b.get("at", "")).is_empty():
                    errors.append("each block needs from, to (HH:MM), at, and doing")
                    break
    if not (spec.get("places", {}) is Dictionary):
        errors.append("places must map names to points, areas, or building ids")
    return errors

## The schedule an entity follows: an assignment, its resident slot, or its blueprint's default; {} for none.
## The result always carries `id`, `role`, `places`, and `home` (a point).
func schedule_of(node: Node) -> Dictionary:
    var id := str(node.get_meta("gm_save_id", ""))
    if id.is_empty():
        return {}
    var spec := {}
    if assigned.has(id):
        spec = (assigned[id] as Dictionary).duplicate(true)
        var home_slot := resident_slot(node)
        if not home_slot.is_empty():  # a cast resident keeps its home and workplace unless the assignment names others
            var places: Dictionary = {"home": str(home_slot.get("home", "")), "work": str(home_slot.get("work", ""))}
            places.merge(spec.get("places", {}) if spec.get("places") is Dictionary else {}, true)
            spec["places"] = places
    else:
        var slot := resident_slot(node)
        if not slot.is_empty():
            spec = {"routine": str(slot.role), "places": {"home": str(slot.get("home", "")), "work": str(slot.get("work", ""))}}
        else:
            var context: Variant = node.get_meta("gm_blueprint_context", {})
            var bp := str(context.get("blueprint_id", "")) if context is Dictionary else ""
            var default: Variant = _blueprint_schedule(bp)
            if default is Dictionary and check(default).is_empty():
                spec = (default as Dictionary).duplicate(true)
    if spec.is_empty():
        return {}
    if not _homes.has(id):
        _homes[id] = _start_point(node)
    spec["id"] = id
    spec["role"] = str(spec.get("routine", "own"))
    if not (spec.get("places") is Dictionary):
        spec["places"] = {}
    spec["home"] = _homes[id]
    return spec

func _start_point(node: Node) -> Array:
    var agents := get_node_or_null("/root/GMAgents")
    var sm: Node = agents._component(node, "state_machine") if agents != null else null
    var home: Variant = sm.config.get("home_position") if sm != null else null
    if home is Array and (home as Array).size() >= 2:
        return [float(home[0]), float(home[1])]
    if node is Node2D:
        return [(node as Node2D).global_position.x, (node as Node2D).global_position.y]
    return [0.0, 0.0]

func _blueprint_schedule(blueprint_id: String) -> Variant:
    if blueprint_id.is_empty() or not GMRegionManager._safe_id(blueprint_id):
        return null
    if not _blueprint_cache.has(blueprint_id):
        var path := blueprint_root.path_join(blueprint_id + ".json")
        var bp: Variant = GMFileUtil.read_json(path) if FileAccess.file_exists(path) else null
        _blueprint_cache[blueprint_id] = bp.get("metadata", {}).get("schedule") if bp is Dictionary and bp.get("metadata", {}) is Dictionary else null
    return _blueprint_cache[blueprint_id]

## The resident slot behind an entity, or {} when it is not a settlement resident.
func resident_slot(node: Node) -> Dictionary:
    var context: Variant = node.get_meta("gm_blueprint_context", {})
    if not (context is Dictionary) or not context.has("role") or not context.has("region"):
        return {}
    var regions := get_node_or_null("/root/GMRegions")
    if regions == null:
        return {}
    var id := str(node.get_meta("gm_save_id", ""))
    for slot in regions.manifest_of(str(context.region)).get("residents", []):
        if str(slot.id) == id:
            return slot
    return {}

# --------------------------------------------------------------------- plans

## The plan for a role at a time: the active event for that role if any, else the routine block.
## `blocks` replaces the role's routine. Returns {key, doing, at, from, until, mandatory, event, name}.
func plan_for(role: String, day: int, minute: int, blocks: Variant = null) -> Dictionary:
    for event in routines.get("events", []):
        if event is Dictionary and _event_on(event, role, day, minute):
            var key := "%s@%d" % [event.id, day if GMClockManager.parse(str(event.from)) <= minute else day - 1]
            return {"key": key, "doing": str(event.get("name", event.id)), "at": str(event.at), "from": str(event.from), "until": str(event.to),
                "mandatory": bool(event.get("mandatory", false)), "event": str(event.id), "name": str(event.get("name", event.id))}
    var list: Array = blocks if blocks is Array else routines.get("routines", {}).get(role, routines.get("routines", {}).get("resident", []))
    for i in list.size():
        var b: Dictionary = list[i]
        if GMClockManager.within(minute, GMClockManager.parse(str(b.from)), GMClockManager.parse(str(b.to))):
            return {"key": "%s#%d" % [role, i], "doing": str(b.get("doing", "")), "at": str(b.at), "from": str(b.from), "until": str(b.to),
                "mandatory": false, "event": "", "name": ""}
    return {}

func _plan_of_spec(spec: Dictionary, day: int, minute: int) -> Dictionary:
    return plan_for(str(spec.role), day, minute, spec.get("blocks"))

func _event_on(event: Dictionary, role: String, day: int, minute: int) -> bool:
    var roles: Array = event.get("roles", []) if event.get("roles", []) is Array else []
    if not roles.is_empty() and not roles.has(role):
        return false
    var from := GMClockManager.parse(str(event.get("from", "")))
    var to := GMClockManager.parse(str(event.get("to", "")))
    if from < 0 or to < 0 or not GMClockManager.within(minute, from, to):
        return false
    var started := day if minute >= from else day - 1  # a window past midnight belongs to the day it began
    var every := maxi(1, int(event.get("every_days", 1)))
    return posmod(started - int(event.get("day_offset", 0)), every) == 0

## What an entity's day looks like now: {role, now, next, mandatory_today, following}; {} without a schedule.
func describe(entity_id: String) -> Dictionary:
    var clock := get_node_or_null("/root/GMClock")
    var agents := get_node_or_null("/root/GMAgents")
    var node: Node = agents._find(entity_id) if agents != null else null
    if clock == null or node == null:
        return {}
    var spec := schedule_of(node)
    if spec.is_empty():
        return {}
    var now: Dictionary = _plan_of_spec(spec, clock.day(), clock.minute_of_day())
    var next := {}
    var later: int = clock.minute_of_day()
    var step := maxi(1, GMTuning.integer("schedules.lookahead_step"))
    for _i in GMTuning.integer("schedules.lookahead_minutes") / step:  # look ahead for the next different plan
        later += step
        var p: Dictionary = _plan_of_spec(spec, clock.day() + later / 1440, later % 1440)
        if not p.is_empty() and str(p.key) != str(now.get("key", "")):
            next = p
            break
    var today: Array = []
    for event in routines.get("events", []):
        if event is Dictionary and bool(event.get("mandatory", false)):
            var roles: Array = event.get("roles", [])
            var every := maxi(1, int(event.get("every_days", 1)))
            if (roles.is_empty() or roles.has(spec.role)) and posmod(clock.day() - int(event.get("day_offset", 0)), every) == 0:
                today.append({"event": str(event.id), "name": str(event.get("name", event.id)), "from": str(event.from), "to": str(event.to), "at": str(event.at)})
    return {"role": spec.role, "now": _public(now), "next": _public(next), "mandatory_today": today, "following": agents.is_following(entity_id)}

static func _public(plan: Dictionary) -> Dictionary:
    if plan.is_empty():
        return {}
    var out := {"doing": plan.doing, "at": plan.at, "from": plan.from, "until": plan.until, "mandatory": plan.mandatory}
    if not str(plan.event).is_empty():
        out["event"] = plan.event
    return out

func _apply(node: Node, spec: Dictionary, clock: Node) -> void:
    var id := str(spec.id)
    var plan: Dictionary = _plan_of_spec(spec, clock.day(), clock.minute_of_day())
    if plan.is_empty():
        return
    var old: Dictionary = _plans.get(id, {})
    if str(old.get("key", "")) == str(plan.key) and old.has("points"):
        return
    var points := place_points(node, spec, str(plan.at), str(plan.key))
    if points.is_empty():
        return
    plan["points"] = points
    _plans[id] = plan
    _driving[id] = 0
    var agents := get_node_or_null("/root/GMAgents")
    var sm: Node = agents._component(node, "state_machine") if agents != null else null
    # a restored entity already carries this plan and its own state (a chase, say): leave both alone
    if sm != null and not _same_points(sm.config.get("patrol_points", []), points):
        sm.set_patrol(points)
    if bool(plan.mandatory):
        var k := "%s|%s" % [id, plan.key]
        if not _attending.has(k):
            _attending[k] = {"entity_id": id, "event": str(plan.event), "name": str(plan.name), "key": str(plan.key), "seen": false, "excuse": "",
                "points": points}
    if agents != null and agents.is_agent_driven(id) and not old.is_empty():
        agents.observe(id, "schedule.changed", {"doing": plan.doing, "at": plan.at, "until": plan.until, "mandatory": plan.mandatory,
            "note": "a mandatory event: make a best effort to attend, or give an excuse" if plan.mandatory else "a suggestion: keep to it or change your day as you need"})
    plan_changed.emit(id, _public(plan))

func _same_points(have: Variant, points: Array) -> bool:
    if not (have is Array) or (have as Array).size() != points.size():
        return false
    for i in points.size():
        var p: Vector2 = points[i]
        var h: Variant = have[i]
        if not (h is Array and (h as Array).size() == 2 and Vector2(float(h[0]), float(h[1])).distance_to(p) < 0.01):
            return false
    return true

## Entities without component AI walk their plan through scheduled moves, only while nothing else drives them.
func _drive() -> void:
    var agents := get_node_or_null("/root/GMAgents")
    if agents == null:
        return
    for id in _plans:
        var node: Node = agents._find(id)
        if not (node is Node2D) or agents._component(node, "state_machine") != null or agents._component(node, "movement") == null:
            continue
        if not agents.is_following(id) or agents.is_schedule_moving(id):
            continue
        var points: Array = _plans[id].points
        var i := int(_driving.get(id, 0)) % points.size()
        if (node as Node2D).global_position.distance_to(points[i]) <= GMTuning.number("schedules.arrived"):
            i = (i + 1) % points.size()
            _driving[id] = i
        if (node as Node2D).global_position.distance_to(points[i]) > GMTuning.number("schedules.arrived"):
            agents.schedule_move(id, points[i])

# -------------------------------------------------------------------- places

## Points for a place: from the schedule's places, then the town, then the entity's home.
## Seeded by the entity and the plan, so the same block always sends it to the same spots.
func place_points(node: Node, spec: Dictionary, at: String, plan_key: String) -> Array:
    var rng := RandomNumberGenerator.new()
    rng.seed = ("%s|%s" % [str(spec.id), plan_key]).hash()
    var given: Variant = spec.places.get(at)
    var out := _resolve(given, rng)
    if not out.is_empty():
        return out
    var regions := get_node_or_null("/root/GMRegions")
    var context: Variant = node.get_meta("gm_blueprint_context", {})
    var m: Dictionary = regions.manifest_of(str(context.get("region", ""))) if regions != null and context is Dictionary else {}
    if bool(m.get("settlement", false)) and TOWN_PLACES.has(at):
        return _town_points(m, at, rng)
    var home := Vector2(float(spec.home[0]), float(spec.home[1]))
    if at == "patrol":
        var reach := GMTuning.number("schedules.patrol_reach")
        return [home + Vector2(-reach, 0), home + Vector2(0, -reach), home + Vector2(reach, 0), home + Vector2(0, reach)].map(_walkable)
    var jitter := GMTuning.number("schedules.idle_jitter")
    return [home, _walkable(home + Vector2(rng.randf_range(-jitter, jitter), rng.randf_range(-jitter, jitter)))]

func _walkable(p: Vector2) -> Vector2:
    var agents := get_node_or_null("/root/GMAgents")
    return agents.pathfinder.nearest_walkable(p, get_tree()) if agents != null else p

## A place value: [x, y] (a point), [x, y, w, h] (an area), [[x, y], ...] (points in turn), or "bld_..." (a building).
func _resolve(value: Variant, rng: RandomNumberGenerator) -> Array:
    if value is String and str(value).begins_with("bld_"):
        var regions := get_node_or_null("/root/GMRegions")
        if regions != null:
            for key in regions.loaded_keys():
                for b in regions.manifest_of(key).get("buildings", []):
                    if str(b.id) == str(value):
                        var f := Rect2(float(b.floor[0]), float(b.floor[1]), float(b.floor[2]), float(b.floor[3])).grow(-GMTuning.number("schedules.floor_inset"))
                        return [_inside(f, rng), _inside(f, rng)]
        return []
    if not (value is Array) or (value as Array).is_empty():
        return []
    var a: Array = value
    if a[0] is Array:
        return a.filter(func(p: Variant) -> bool: return p is Array and (p as Array).size() >= 2).map(func(p: Array) -> Vector2: return Vector2(float(p[0]), float(p[1])))
    if a.size() == 4:
        var r := Rect2(float(a[0]), float(a[1]), float(a[2]), float(a[3]))
        return [_inside(r, rng), _inside(r, rng)]
    if a.size() == 2:
        var p := Vector2(float(a[0]), float(a[1]))
        return [p, p + Vector2(24, 0)]
    return []

func _town_points(m: Dictionary, at: String, rng: RandomNumberGenerator) -> Array:
    if ["tavern", "watch_house", "shop"].has(at):
        var options: Array = (m.get("buildings", []) as Array).filter(func(b: Dictionary) -> bool: return str(b.kind) == at)
        if not options.is_empty():
            var b: Dictionary = options[rng.randi_range(0, options.size() - 1)]
            var f := Rect2(float(b.floor[0]), float(b.floor[1]), float(b.floor[2]), float(b.floor[3])).grow(-GMTuning.number("schedules.floor_inset"))
            return [_inside(f, rng), _inside(f, rng)]
    var origin := Vector2(float(m.origin[0]), float(m.origin[1]))
    var size := float(m.size)
    var mid := origin + Vector2(size, size) * 0.5
    var cell := float(m.cell)
    match at:
        "patrol":
            var reach := size * 0.32
            return [mid + Vector2(-reach, 0), mid + Vector2(0, -reach), mid + Vector2(reach, 0), mid + Vector2(0, reach)]
        "square":
            return [mid + Vector2(rng.randf_range(-2.5, 2.5), rng.randf_range(-2.5, 2.5)) * cell, mid + Vector2(rng.randf_range(-2.5, 2.5), rng.randf_range(-2.5, 2.5)) * cell]
    # street, no workplace, or a building the town lacks: a stretch of the road cross
    var along := rng.randf_range(-size * 0.35, size * 0.35)
    var a := mid + (Vector2(along, 0) if rng.randf() < 0.5 else Vector2(0, along))
    var b := a + (Vector2(cell * 3, 0) if absf(a.y - mid.y) < 1.0 else Vector2(0, cell * 3))
    return [a, b]

static func _inside(r: Rect2, rng: RandomNumberGenerator) -> Vector2:
    return Vector2(rng.randf_range(r.position.x, r.end.x), rng.randf_range(r.position.y, r.end.y))

# ---------------------------------------------------------------- attendance

## An agent explains why its NPC cannot attend the mandatory event it is due at now.
func excuse(entity_id: String, reason: String) -> Dictionary:
    for k in _attending:
        if str(_attending[k].entity_id) == entity_id:
            _attending[k].excuse = reason.strip_edges().left(200)
            return {"ok": true, "detail": "excused from %s: %s" % [_attending[k].name, _attending[k].excuse]}
    return {"ok": false, "detail": "no mandatory event is due now"}

func _watch_attendance() -> void:
    var agents := get_node_or_null("/root/GMAgents")
    if agents == null:
        return
    for k in _attending:
        var rec: Dictionary = _attending[k]
        if bool(rec.seen):
            continue
        var node: Node = agents._find(str(rec.entity_id))
        if node is Node2D:
            for p in rec.points:
                if (node as Node2D).global_position.distance_to(p) <= GMTuning.number("schedules.at_place"):
                    rec.seen = true

## Events that are over: record who attended, who was excused, and who missed them.
func _close_attendance(clock: Node) -> void:
    _watch_attendance()
    var agents := get_node_or_null("/root/GMAgents")
    for k in _attending.keys():
        var rec: Dictionary = _attending[k]
        if agents != null and agents._find(str(rec.entity_id)) == null:
            _attending.erase(k)  # it left the world (its region unloaded): nobody saw whether it went
            continue
        if str(_plans.get(str(rec.entity_id), {}).get("key", "")) == str(rec.key):
            continue
        var result := "attended" if bool(rec.seen) else ("excused" if not str(rec.excuse).is_empty() else "missed")
        var entry := {"entity_id": rec.entity_id, "event": rec.event, "name": rec.name, "result": result, "excuse": rec.excuse, "day": clock.day()}
        attendance.append(entry)
        while attendance.size() > GMTuning.integer("schedules.max_records"):
            attendance.pop_front()
        _attending.erase(k)
        var events := get_node_or_null("/root/GMEvents")
        if events != null:
            events.publish(&"schedule.attendance", entry)

## The plan currently applied to an entity (with its points), for tests and tools.
func plan_of(entity_id: String) -> Dictionary:
    return _plans.get(entity_id, {})

# --------------------------------------------------------------- persistence

func capture() -> Dictionary:
    return {"assigned": assigned.duplicate(true), "homes": _homes.duplicate(true), "attendance": attendance.duplicate(true)}

func validate(data: Dictionary) -> bool:
    return data.get("assigned") is Dictionary and data.get("homes", {}) is Dictionary

## Entities come back with their blueprint patrol; drop the plans so the next refresh points them again.
func restore(data: Dictionary) -> bool:
    if not validate(data):
        return false
    assigned = (data.assigned as Dictionary).duplicate(true)
    _homes = (data.get("homes", {}) as Dictionary).duplicate(true)
    attendance = (data.get("attendance", []) as Array).duplicate(true) if data.get("attendance", []) is Array else []
    _plans.clear()
    _driving.clear()
    _attending.clear()
    refresh.call_deferred()
    return true
