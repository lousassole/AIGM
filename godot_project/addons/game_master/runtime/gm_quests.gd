extends Node
class_name GMQuestsManager
## Quests (autoload GMQuests; see docs/QUESTS.md).
##
## A resident offers a quest when the player talks to it (talk_to). The quest is built from what the world
## holds near the giver: a raider camp, a dungeon or cave with levels below, another town, a shrine's
## offering, or a lore beast's lair. content/quests/templates.json defines the kinds. A target region is
## frozen when a quest points at it, so the ids the quest names always exist.
##
## Objectives run in order. Types: destroy and collect (entity ids leave the world), reach_bottom (the
## player stands on the lowest level under a region), talk (the player talks to an entity). A quest with
## `return` ends by talking to the giver again. Rewards go to the player's inventory.
## States: offered, active, done, failed (the deadline passed), declined, abandoned.
##
## Agents: an agent-driven giver may prepare an offer (action offer_quest) and speak the pitch itself; it
## sees the quests it gave in its state and observes their events (the giver is the entity_id). The
## Director's propose_quest and the GM's quest_offer tool prepare offers the same way.

signal quests_changed
signal offer_opened(quest_id: String)

const STATES := ["offered", "active", "done", "failed", "declined", "abandoned"]
var templates_path := "res://content/quests/templates.json"
var templates := {}
var quests := {}           # quest_id -> quest
var counter := 0
var offered_day := {}      # giver entity_id -> day of its last offer (one offer per giver per day)
var current_offer := ""    # the quest shown on the offer screen
var selected := ""         # the quest selected in the quest log
var message := ""
var _check_timer := 0.0

func _ready() -> void:
    load_templates()
    var checkpoints := get_node_or_null("/root/GMCheckpoints")
    if checkpoints != null:
        checkpoints.register_provider("quests", capture, restore, validate)
    var saves := get_node_or_null("/root/GMSaves")
    if saves != null:
        saves.register_extra("quests", capture, restore)
    var world := get_node_or_null("/root/GMWorld")
    if world != null:
        world.entity_despawned.connect(_on_gone)
    var ui := get_node_or_null("/root/GMUI")
    if ui != null:
        ui.register_getter("quests.offer.title", func() -> Variant: return str(quests.get(current_offer, {}).get("title", "")))
        ui.register_getter("quests.offer.text", func() -> Variant: return offer_text(current_offer))
        ui.register_getter("quests.list", func() -> Variant: return list_items())
        ui.register_getter("quests.detail", func() -> Variant: return detail_text(selected))
        ui.register_getter("quests.message", func() -> Variant: return message)
        ui.register_action("quest_accept", func(_args: Dictionary, _sel: String) -> bool: return accept(current_offer).ok)
        ui.register_action("quest_decline", func(_args: Dictionary, _sel: String) -> bool: return decline(current_offer).ok)
        ui.register_action("quest_select", func(_args: Dictionary, sel: String) -> bool:
            selected = sel
            return quests.has(sel))
        ui.register_action("quest_abandon", func(_args: Dictionary, _sel: String) -> bool: return abandon(selected).ok)
    var director := get_node_or_null("/root/GMDirector")
    if director != null:
        director.register_action_handler("propose_quest", _director_quest)
        director.register_action_handler("request_encounter", _director_encounter)

func load_templates() -> bool:
    var data: Variant = GMFileUtil.read_json(templates_path) if FileAccess.file_exists(templates_path) else null
    templates = data if data is Dictionary and data.get("kinds") is Dictionary else {"kinds": {}}
    return data is Dictionary

func _process(delta: float) -> void:
    _check_timer += delta
    if _check_timer < GMTuning.number("quests.check_seconds"):
        return
    _check_timer = 0.0
    var clock := get_node_or_null("/root/GMClock")
    for q in quests.values():
        if str(q.state) != "active":
            continue
        if float(q.get("deadline", -1.0)) >= 0.0 and clock != null and float(clock.minutes) > float(q.deadline):
            _finish(q, "failed", "the time ran out")
            continue
        var obj := _current(q)
        if not obj.is_empty() and str(obj.type) == "reach_bottom":
            var regions := get_node_or_null("/root/GMRegions")
            var player := _player()
            if regions != null and player != null and regions.key_at(player.global_position) == GMRegionGenerator.level_key(Vector2i(int(obj.region[0]), int(obj.region[1])), int(obj.depth)):
                _tick(q, obj, 1)

# ------------------------------------------------------------------ talking

## The player talks to an entity: hand over a delivery, report back, or hear an offer. Returns {ok, detail, quest_id}.
func talk_to(entity: Node) -> Dictionary:
    var id := str(entity.get_meta("gm_save_id", "")) if entity != null else ""
    if id.is_empty():
        return {"ok": false, "detail": "nobody to talk to"}
    var events := get_node_or_null("/root/GMEvents")
    if events != null:
        events.publish(&"npc.talked", {"entity_id": id})
    var agents := get_node_or_null("/root/GMAgents")
    if agents != null and agents.is_agent_driven(id):
        agents.observe(id, "player.addressed", {"quests": given_by(id)})
    for q in quests.values():  # deliveries and reports first
        var obj := _current(q) if str(q.state) == "active" else {}
        if not obj.is_empty() and str(obj.type) == "talk" and str(obj.entity_id) == id:
            if not str(q.get("take", "")).is_empty():
                _take_item(str(q.take))
            _tick(q, obj, 1)
            return {"ok": true, "detail": "%s: %s" % [_name_of(entity), obj.done_text if obj.has("done_text") else "\"Thank you.\""], "quest_id": q.id}
    for q in quests.values():
        if str(q.state) == "offered" and str(q.giver) == id:
            return _open_offer(q)
    var made := prepare_offer(id)
    if not made.ok:
        return {"ok": true, "detail": "%s has nothing for you today." % _name_of(entity)}
    return _open_offer(quests[made.quest_id])

func _open_offer(q: Dictionary) -> Dictionary:
    current_offer = str(q.id)
    var ui := get_node_or_null("/root/GMUI")
    if ui != null and not ui.is_open("quest_offer"):
        ui.open_screen("quest_offer")
    offer_opened.emit(current_offer)
    return {"ok": true, "detail": "%s: \"%s\"" % [q.giver_name, q.pitch], "quest_id": q.id}

## Build an offer from `giver` (a resident in a loaded region). kind "" tries every kind the giver's role
## may give, in a seeded order. One offer per giver per game day. Returns {ok, detail, quest_id}.
func prepare_offer(giver_id: String, kind := "", source := "resident") -> Dictionary:
    var agents := get_node_or_null("/root/GMAgents")
    var regions := get_node_or_null("/root/GMRegions")
    var clock := get_node_or_null("/root/GMClock")
    var giver: Node = agents._find(giver_id) if agents != null else null
    if giver == null or regions == null:
        return {"ok": false, "detail": "no such giver here"}
    for q in quests.values():
        if str(q.giver) == giver_id and (str(q.state) == "offered" or str(q.state) == "active"):
            return {"ok": false, "detail": "%s already has a quest out: %s" % [giver_id, q.title]}
    var day: int = clock.day() if clock != null else 1
    if source == "resident" and int(offered_day.get(giver_id, 0)) == day:
        return {"ok": false, "detail": "%s offered something today already" % giver_id}
    var context: Dictionary = giver.get_meta("gm_blueprint_context", {})
    var role := str(context.get("role", ""))
    var kinds: Array = []
    var all_kinds: Dictionary = templates.get("kinds", {})
    if not kind.is_empty():
        if not all_kinds.has(kind):
            return {"ok": false, "detail": "unknown quest kind %s" % kind}
        kinds = [kind]
    else:
        for k in all_kinds:
            var givers: Array = all_kinds[k].get("givers", [])
            if givers.is_empty() or givers.has(role):
                kinds.append(k)
    var rng := RandomNumberGenerator.new()
    rng.seed = ("%s|%d|%d" % [giver_id, day, regions.world_seed]).hash()
    for i in range(kinds.size() - 1, 0, -1):  # seeded shuffle
        var j := rng.randi_range(0, i)
        var t: Variant = kinds[i]
        kinds[i] = kinds[j]
        kinds[j] = t
    var home: Vector2i = regions.region_of((giver as Node2D).global_position) if giver is Node2D else Vector2i.ZERO
    for k in kinds:
        var built := _build(str(k), all_kinds[k], giver_id, _name_of(giver), home, rng)
        if built.is_empty():
            continue
        counter += 1
        built["id"] = "q_%d" % counter
        built["source"] = source
        built["created_day"] = day
        quests[built.id] = built
        offered_day[giver_id] = day
        _publish(&"quest.offered", built)
        _changed()
        return {"ok": true, "detail": "%s: %s" % [built.title, built.pitch], "quest_id": built.id}
    return {"ok": false, "detail": "nothing near %s fits a quest" % giver_id}

## Fill a template from the nearest fitting target within search_radius regions of `home`.
func _build(kind: String, t: Dictionary, giver_id: String, giver_name: String, home: Vector2i, rng: RandomNumberGenerator) -> Dictionary:
    var regions := get_node_or_null("/root/GMRegions")
    var span := GMTuning.ints("quests.search_radius")
    var radius := clampi(int(templates.get("search_radius", span[1])), span[0], span[1])
    var found := {}
    for ring in range(0 if str(t.get("target", "")) == "levels" else 1, radius + 1):
        var cells: Array = []
        for y in range(-ring, ring + 1):
            for x in range(-ring, ring + 1):
                if maxi(absi(x), absi(y)) == ring:
                    cells.append(home + Vector2i(x, y))
        for c in cells:
            found = _target_in(str(t.get("target", "")), regions.peek_manifest(c), giver_id, rng)
            if not found.is_empty():
                found["region"] = [c.x, c.y]
                break
        if not found.is_empty():
            break
    if found.is_empty():
        return {}
    var c := Vector2i(int(found.region[0]), int(found.region[1]))
    regions.get_manifest(c)  # freeze the target: its ids must stay as the quest names them
    var words := {"$target": str(found.name), "$person": str(found.get("person", "")), "$beast": str(found.get("beast", "")),
        "$giver": giver_name, "$direction": _direction(c - home), "$distance": _distance(c - home)}
    var fill := func(text: String) -> String:
        for w in words:
            text = text.replace(w, str(words[w]))
        return text
    var objectives: Array = []
    for o in t.get("objectives", []):
        var obj := {"id": "o%d" % (objectives.size() + 1), "type": str(o.type), "text": fill.call(str(o.get("text", ""))), "need": 1, "have": 0, "done": false,
            "region": [c.x, c.y]}
        match str(o.type):
            "destroy", "collect":
                obj["ids"] = found.ids
                obj["need"] = (found.ids as Array).size()
            "reach_bottom":
                obj["depth"] = int(found.depth)
            "talk":
                obj["entity_id"] = str(found.entity_id)
        objectives.append(obj)
    if bool(t.get("return", false)):
        objectives.append({"id": "o%d" % (objectives.size() + 1), "type": "talk", "text": "Return to %s" % giver_name, "entity_id": giver_id,
            "need": 1, "have": 0, "done": false, "region": [home.x, home.y], "done_text": "\"You did it. Here, as promised.\""})
    var reward: Dictionary = (t.get("reward", {}) as Dictionary).duplicate(true)
    reward["text"] = fill.call(str(reward.get("text", "")))
    return {"kind": kind, "title": fill.call(str(t.get("title", kind))), "pitch": fill.call(str(t.get("pitch", ""))), "giver": giver_id,
        "giver_name": giver_name, "giver_region": [home.x, home.y], "state": "offered", "objectives": objectives, "reward": reward,
        "give": (t.get("give", []) as Array).duplicate(true), "take": str(t.get("take", "")), "hours": int(t.get("hours", 0)),
        "target": {"region": [c.x, c.y], "name": str(found.name)}, "deadline": -1.0}

## What a manifest offers as a target of this kind: {name, ids | depth | entity_id, person, beast}; {} when nothing.
func _target_in(target: String, m: Dictionary, giver_id: String, _rng: RandomNumberGenerator) -> Dictionary:
    if m.is_empty() or str(m.kind) == "sea":
        return {}
    var lm: Dictionary = m.get("landmark", {}) if m.get("landmark", {}) is Dictionary else {}
    var near_landmark := func(blueprints: Array) -> Array:
        var r := Rect2(float(lm.rect[0]), float(lm.rect[1]), float(lm.rect[2]), float(lm.rect[3])).grow(float(m.cell) * GMTuning.number("quests.landmark_margin_cells"))
        return (m.spawns as Array).filter(func(sp: Dictionary) -> bool:
            return blueprints.has(str(sp.blueprint)) and r.has_point(Vector2(float(sp.position[0]), float(sp.position[1])))).map(func(sp: Dictionary) -> String: return str(sp.id))
    match target:
        "camp":
            if str(lm.get("kind", "")) == "camp":
                var ids: Array = near_landmark.call(["guard_patrol"])
                if not ids.is_empty():
                    return {"name": str(lm.name).to_lower(), "ids": ids}
        "relic":
            if ["shrine", "stone_ring"].has(str(lm.get("kind", ""))):
                var ids: Array = near_landmark.call(["loot_cache"])
                if not ids.is_empty():
                    return {"name": str(lm.name), "ids": [ids[0]]}
        "levels":
            if int(m.get("below", 0)) > 0:
                var name := str(lm.name) if not lm.is_empty() else (str(m.place_name) if not str(m.get("place_name", "")).is_empty() else "the old dungeon")
                return {"name": name, "depth": int(m.below)}
        "settlement":
            if bool(m.get("settlement", false)):
                for slot in m.get("residents", []):
                    if str(slot.id) != giver_id and str(slot.role) != "guard":
                        return {"name": str(m.place_name), "entity_id": str(slot.id), "person": str(slot.name)}
        "beast":
            for sp in m.get("spawns", []):
                if str(sp.get("lore_ref", "")).begins_with("beast"):
                    return {"name": str(m.place_name), "ids": [str(sp.id)], "beast": str(sp.get("name", "the beast"))}
    return {}

static func _direction(d: Vector2i) -> String:
    if d == Vector2i.ZERO:
        return "right here"
    var ns := "north" if d.y < 0 else ("south" if d.y > 0 else "")
    var ew := "west" if d.x < 0 else ("east" if d.x > 0 else "")
    if absi(d.x) > 2 * absi(d.y):
        ns = ""
    elif absi(d.y) > 2 * absi(d.x):
        ew = ""
    return ns + ("-" if not ns.is_empty() and not ew.is_empty() else "") + ew

static func _distance(d: Vector2i) -> String:
    var n := maxi(absi(d.x), absi(d.y))
    return "a short walk" if n <= 1 else ("a few hours' walk" if n <= 3 else "a long walk")

# ------------------------------------------------------------------ lifecycle

func accept(quest_id: String) -> Dictionary:
    var q: Dictionary = quests.get(quest_id, {})
    if q.is_empty() or str(q.state) != "offered":
        return {"ok": false, "detail": "no offer to accept"}
    var clock := get_node_or_null("/root/GMClock")
    q.state = "active"
    q["accepted_at"] = float(clock.minutes) if clock != null else 0.0
    if int(q.get("hours", 0)) > 0 and clock != null:
        q.deadline = float(clock.minutes) + int(q.hours) * 60.0
    for item in q.get("give", []):
        _give_item(item)
    current_offer = ""
    message = "Accepted: %s" % q.title
    _close("quest_offer")
    _publish(&"quest.accepted", q)
    _catch_up(q)
    _note("Quest accepted: %s. %s" % [q.title, _current(q).get("text", "")])
    _changed()
    return {"ok": true, "detail": message}

func decline(quest_id: String) -> Dictionary:
    var q: Dictionary = quests.get(quest_id, {})
    if q.is_empty() or str(q.state) != "offered":
        return {"ok": false, "detail": "no offer to decline"}
    current_offer = ""
    _close("quest_offer")
    _finish(q, "declined", "")
    return {"ok": true, "detail": "declined"}

func abandon(quest_id: String) -> Dictionary:
    var q: Dictionary = quests.get(quest_id, {})
    if q.is_empty() or str(q.state) != "active":
        return {"ok": false, "detail": "no active quest selected"}
    _finish(q, "abandoned", "")
    return {"ok": true, "detail": "abandoned %s" % q.title}

func _on_gone(stable_id: String) -> void:
    for q in quests.values():
        var obj := _current(q) if str(q.state) == "active" else {}
        if not obj.is_empty() and (str(obj.type) == "destroy" or str(obj.type) == "collect") and (obj.ids as Array).has(stable_id):
            _tick(q, obj, 1)

## Targets gone before the quest began (raiders already killed) count at once.
func _catch_up(q: Dictionary) -> void:
    var world := get_node_or_null("/root/GMWorld")
    var obj := _current(q)
    if world != null and not obj.is_empty() and (str(obj.type) == "destroy" or str(obj.type) == "collect"):
        var gone := (obj.ids as Array).filter(func(id: String) -> bool: return world.destroyed_ids.has(id)).size()
        if gone > int(obj.have):
            _tick(q, obj, gone - int(obj.have))

func _tick(q: Dictionary, obj: Dictionary, amount: int) -> void:
    obj.have = mini(int(obj.need), int(obj.have) + amount)
    if int(obj.have) >= int(obj.need):
        obj.done = true
        _publish(&"quest.objective", q, {"objective": str(obj.text)})
        var next := _current(q)
        if next.is_empty():
            _finish(q, "done", "")
            return
        message = "%s — next: %s" % [q.title, next.text]
        _catch_up(q)
    _changed()

func _finish(q: Dictionary, state: String, why: String) -> void:
    q.state = state
    if state == "done":
        for item in q.reward.get("items", []):
            _give_item(item)
        var player := _player()
        var agents := get_node_or_null("/root/GMAgents")
        var sheet: Node = agents._component(player, "sheet") if player != null and agents != null else null
        if sheet != null:  # experience: the system's quest award, scaled by the template's reward.experience
            sheet.award("quest", float(q.reward.get("experience", 1.0)), "quest: %s" % q.title)
        message = "Completed: %s. %s" % [q.title, q.reward.get("text", "")]
        _note(message)
        _publish(&"quest.completed", q, {"objective": str(q.title)})
    elif state == "failed":
        message = "Failed: %s (%s)" % [q.title, why]
        _note(message)
        _publish(&"quest.failed", q, {"reason": why})
    else:
        _publish(StringName("quest." + state), q)
    _trim()
    _changed()

func _current(q: Dictionary) -> Dictionary:
    for obj in q.get("objectives", []):
        if not bool(obj.done):
            return obj
    return {}

func _trim() -> void:
    var closed := quests.keys().filter(func(id: String) -> bool: return not ["offered", "active"].has(str(quests[id].state)))
    while closed.size() > GMTuning.integer("quests.max_kept"):
        quests.erase(closed.pop_front())

# ------------------------------------------------------------------ views

## Quests a giver handed out: [{id, title, state, objective}].
func given_by(entity_id: String) -> Array:
    var out: Array = []
    for q in quests.values():
        if str(q.giver) == entity_id:
            out.append({"id": q.id, "title": q.title, "state": q.state, "objective": str(_current(q).get("text", ""))})
    return out

## Active quests whose current objective names this entity (someone the player must talk to or defeat).
func involving(entity_id: String) -> Array:
    var out: Array = []
    for q in quests.values():
        var obj := _current(q) if str(q.state) == "active" else {}
        if not obj.is_empty() and (str(obj.get("entity_id", "")) == entity_id or (obj.get("ids", []) as Array).has(entity_id)):
            out.append({"id": q.id, "title": q.title, "objective": obj.text})
    return out

## Where active quests point now, for the world map: [{x, y, name}].
func targets() -> Array:
    var out: Array = []
    for q in quests.values():
        var obj := _current(q) if str(q.state) == "active" else {}
        if not obj.is_empty():
            out.append({"x": int(obj.region[0]), "y": int(obj.region[1]), "name": str(q.title)})
    return out

func list_items() -> Array:
    var items: Array = []
    for state in ["active", "done", "failed", "abandoned"]:
        for q in quests.values():
            if str(q.state) == state:
                items.append({"id": q.id, "text": ("" if state == "active" else "(%s) " % state) + str(q.title)})
    return items

func offer_text(quest_id: String) -> String:
    var q: Dictionary = quests.get(quest_id, {})
    if q.is_empty():
        return ""
    var lines: Array = ["%s says: \"%s\"" % [q.giver_name, q.pitch], ""]
    for obj in q.objectives:
        lines.append("- " + str(obj.text))
    lines.append("")
    lines.append("Reward: " + str(q.reward.get("text", "")))
    if int(q.get("hours", 0)) > 0:
        lines.append("Time: %d hours" % int(q.hours))
    return "\n".join(lines)

func detail_text(quest_id: String) -> String:
    var q: Dictionary = quests.get(quest_id, {})
    if q.is_empty():
        return message if not message.is_empty() else "Select a quest."
    var lines: Array = ["%s (from %s, %s)" % [q.title, q.giver_name, q.state]]
    for obj in q.objectives:
        var count := " (%d/%d)" % [int(obj.have), int(obj.need)] if int(obj.need) > 1 else ""
        lines.append(("[x] " if bool(obj.done) else "[ ] ") + str(obj.text) + count)
    lines.append("Reward: " + str(q.reward.get("text", "")))
    var clock := get_node_or_null("/root/GMClock")
    if str(q.state) == "active" and float(q.get("deadline", -1.0)) >= 0.0 and clock != null:
        lines.append("Time left: %d hours" % maxi(0, int((float(q.deadline) - float(clock.minutes)) / 60.0)))
    return "\n".join(lines)

# ------------------------------------------------------------------ Director and GM

## Director propose_quest: {kind?, giver?}. Without a giver, the nearest resident to the player gives it.
func _director_quest(payload: Dictionary) -> Dictionary:
    var giver := str(payload.get("giver", ""))
    if giver.is_empty():
        giver = _nearest_resident()
    if giver.is_empty():
        return {"ok": false, "detail": "no resident near the player to give a quest"}
    var made := prepare_offer(giver, str(payload.get("kind", "")), "director")
    return {"ok": made.ok, "detail": made.detail}

## Director request_encounter: {blueprint, count (1-4), faction?, name?}. Spawns out of sight near the player.
func _director_encounter(payload: Dictionary) -> Dictionary:
    var agents := get_node_or_null("/root/GMAgents")
    var player := _player()
    var regions := get_node_or_null("/root/GMRegions")
    var bp := str(payload.get("blueprint", "guard_patrol"))
    if agents == null or player == null or regions == null or not GMRegionManager._safe_id(bp):
        return {"ok": false, "detail": "no player or no such blueprint"}
    var scene := str(regions._blueprint(bp).get("metadata", {}).get("runtime_scene", ""))
    if scene.is_empty():
        return {"ok": false, "detail": "blueprint %s cannot spawn" % bp}
    var count := clampi(int(payload.get("count", 1)), 1, 4)
    var rng := RandomNumberGenerator.new()
    rng.randomize()
    var made: Array = []
    for i in count:
        counter += 1
        var spot: Vector2 = agents.pathfinder.nearest_walkable(player.global_position + Vector2.from_angle(rng.randf() * TAU) * rng.randf_range(380.0, 520.0), get_tree())
        var overrides := {}
        if payload.has("faction"):
            overrides["faction"] = {"faction_id": str(payload.faction)}
        var node: Node = agents.spawn_avatar("enc_%d" % counter, scene, bp, spot, "encounter", overrides, str(payload.get("name", "")))
        if node != null:
            made.append("enc_%d" % counter)
    _changed()
    return {"ok": not made.is_empty(), "detail": "spawned %s" % ", ".join(made) if not made.is_empty() else "nothing spawned"}

func _nearest_resident() -> String:
    var player := _player()
    var best := ""
    var best_d := INF
    if player == null:
        return ""
    for node in get_tree().get_nodes_in_group("gm_persistent"):
        var context: Variant = node.get_meta("gm_blueprint_context", {})
        if node is Node2D and context is Dictionary and context.has("role"):
            var d := (node as Node2D).global_position.distance_to(player.global_position)
            if d < best_d:
                best_d = d
                best = str(node.get_meta("gm_save_id", ""))
    return best

# ------------------------------------------------------------------ helpers

func _player() -> Node2D:
    var agents := get_node_or_null("/root/GMAgents")
    return agents.player as Node2D if agents != null and is_instance_valid(agents.player) and agents.player is Node2D else null

func _inventory() -> Node:
    var player := _player()
    var agents := get_node_or_null("/root/GMAgents")
    return agents._component(player, "inventory") if player != null and agents != null else null

func _give_item(item: Variant) -> void:
    var inv := _inventory()
    if inv != null and item is Dictionary:
        inv.add_item((item as Dictionary).duplicate(true))

func _take_item(item_id: String) -> void:
    var inv := _inventory()
    if inv != null:
        inv.remove_item(item_id)

func _name_of(node: Node) -> String:
    var context: Variant = node.get_meta("gm_blueprint_context", {}) if node != null else {}
    return str(context.get("name", node.name)) if context is Dictionary else str(node.name)

func _close(screen: String) -> void:
    var ui := get_node_or_null("/root/GMUI")
    if ui != null and ui.is_open(screen):
        ui.close_screen(screen)

func _note(text: String) -> void:
    var canon := get_node_or_null("/root/GMCanon")
    if canon != null:
        canon.note(text)

func _publish(event: StringName, q: Dictionary, extra: Dictionary = {}) -> void:
    var events := get_node_or_null("/root/GMEvents")
    if events != null:
        events.publish(event, {"quest_id": str(q.id), "title": str(q.title), "kind": str(q.kind), "entity_id": str(q.giver), "state": str(q.state)}.merged(extra))

## Write the quest list for the Python tools (quest_list) when an agent runtime is present.
func _changed() -> void:
    quests_changed.emit()
    var agents := get_node_or_null("/root/GMAgents")
    if agents != null and DirAccess.dir_exists_absolute(str(agents.bridge_root).path_join("outbox")):
        GMFileUtil.write_atomic(str(agents.bridge_root).path_join("quests.json"), JSON.stringify({"format": 1, "quests": quests.values()}, "  ").to_utf8_buffer())

# ------------------------------------------------------------------ persistence

func capture() -> Dictionary:
    return {"quests": quests.duplicate(true), "counter": counter, "offered_day": offered_day.duplicate()}

func validate(data: Dictionary) -> bool:
    return data.get("quests") is Dictionary and (data.get("counter") is int or data.get("counter") is float)

func restore(data: Dictionary) -> bool:
    if not validate(data):
        return false
    quests = (data.quests as Dictionary).duplicate(true)
    counter = int(data.counter)
    offered_day = (data.get("offered_day", {}) as Dictionary).duplicate() if data.get("offered_day", {}) is Dictionary else {}
    current_offer = ""
    _changed()
    return true
