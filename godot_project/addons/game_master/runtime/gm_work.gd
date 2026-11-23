extends Node
## GMWork: timed actions with tools (docs/TOOLS.md). A sheet system's `actions` rules module lists world object
## types (GMRegions places and keeps them) and actions on an object, a door, a corpse, the ground, or nothing
## (an item recipe). An action needs tool functions (all of some, any of others), consumes items, may need a lit
## fire near, takes `seconds` (moving or getting hurt cancels it), may call for a check, wears the tools it used,
## yields items (fixed bases or ingredients by source and biome), changes its target, and trains its skill.
## Targets are named "object:<id>", "piece:<id>", "door:<id>", "corpse:<id>", "water", "ground", "cell:<x>,<y>,<facing>"
## (building; docs/BUILDING.md), or "" (recipes).
## The work screen (F) lists every action here, with the reason each one cannot be done.

var jobs := {}          # actor id -> {node, action, target, seconds, elapsed, from, health}
var choice := ""        # "<action>|<target>" selected on the work screen
var message := ""

func _ready() -> void:
    var ui := get_node_or_null("/root/GMUI")
    if ui == null:
        return
    ui.register_getter("work.options", func() -> Variant: return option_rows())
    ui.register_getter("work.status", func() -> Variant: return status_text())
    ui.register_action("work_choose", func(_args: Dictionary, sel: String) -> bool:
        choice = sel
        return true)
    ui.register_action("work_do", func(_args: Dictionary, _sel: String) -> bool:
        var parts := choice.split("|")
        if parts.size() != 2:
            message = "Choose an action."
            return false
        var r := start(player(), parts[0], parts[1])
        message = str(r.detail)
        return bool(r.ok))
    ui.register_action("work_stop", func(_args: Dictionary, _sel: String) -> bool:
        cancel(player(), "stopped")
        return true)

func player() -> Node:
    var agents := get_node_or_null("/root/GMAgents")
    var p: Variant = agents.get("player") if agents != null else null
    return p if is_instance_valid(p) else null

static func _id(node: Node) -> String:
    return str(node.get_meta("gm_save_id", node.name))

## The actions module of a character's sheet system, or {} (absent or switched off).
static func module_for(node: Node) -> Dictionary:
    var sheet := GMItemDatabase._comp(node, "sheet") as GMSheetComponent if is_instance_valid(node) else null
    var m := GMRules.for_system(sheet.system_id, "actions") if sheet != null else {}
    return m if not m.is_empty() and bool(m.get("enabled", true)) else {}

func _regions() -> Node:
    return get_node_or_null("/root/GMRegions")

# ------------------------------------------------------------------ targets and requirements

## What a character can work on within reach: objects, doors, corpses; "ground" and "" always.
func targets_near(node: Node) -> Array:
    var out: Array = [{"id": "", "name": "", "kind": ""}, {"id": "ground", "name": "the ground", "kind": "ground"}]
    if not (node is Node2D):
        return out
    var at := (node as Node2D).global_position
    var reach := GMTuning.number("work.reach")
    var regions := _regions()
    if regions != null and bool(regions.get("active")):
        for o in regions.objects_near(at, reach * GMTuning.number("build.piece_reach_scale")):
            if bool(o.get("piece", false)):
                var r := Rect2(float(o.rect[0]), float(o.rect[1]), float(o.rect[2]), float(o.rect[3]))
                if GMRegionManager._distance_to_rect(at, r) <= reach:
                    out.append({"id": "piece:%s" % str(o.id), "name": str(o.name).to_lower(), "kind": "piece", "info": o})
                    out.append({"id": "object:%s" % str(o.id), "name": str(o.name).to_lower(), "kind": "object", "info": o})
            elif float(o.distance) <= reach:
                out.append({"id": "object:%s" % str(o.id), "name": str(o.name).to_lower(), "kind": "object", "info": o})
        for d in regions.doors_near(at, reach):
            out.append({"id": "door:%s" % str(d.id), "name": "the door", "kind": "door", "info": d})
        if _water_near(regions, at, reach):
            out.append({"id": "water", "name": "the water", "kind": "water"})
    for other in node.get_tree().get_nodes_in_group("gm_persistent"):
        if other is Node2D and other != node and str((other.get_meta("gm_blueprint_context", {}) as Dictionary).get("blueprint_id", "")) == "corpse" \
                and (other as Node2D).global_position.distance_to(at) <= reach:
            out.append({"id": "corpse:%s" % _id(other), "name": str((other.get_meta("gm_blueprint_context", {}) as Dictionary).get("name", "the remains")), "kind": "corpse", "node": other})
    return out

## Whether open water (a river, a coast, a lake) lies within reach.
static func _water_near(regions: Node, at: Vector2, reach: float) -> bool:
    var loaded: Dictionary = regions.get("_loaded")
    for key in loaded:
        for w in (loaded[key].manifest as Dictionary).get("walls", []):
            if str(w.get("kind", "")) == "water":
                var r: Array = w.rect
                if GMRegionManager._distance_to_rect(at, Rect2(float(r[0]), float(r[1]), float(r[2]), float(r[3]))) <= reach:
                    return true
    return false

func _target(node: Node, target_id: String) -> Dictionary:
    if target_id.begins_with("cell:"):
        var parts := target_id.substr(5).split(",")
        if parts.size() != 3:
            return {}
        return {"id": target_id, "kind": "cell", "name": "", "center": Vector2(float(parts[0]), float(parts[1])), "facing": parts[2]}
    for t in targets_near(node):
        if str(t.id) == target_id:
            return t
    return {}

## An action by id; "build:<piece>" is building a piece of the construction module (docs/BUILDING.md).
func action_for(node: Node, id: String) -> Dictionary:
    if id.begins_with("build:"):
        return GMBuild.action_for(node, id.substr(6))
    return action_of(module_for(node), id)

static func action_of(module: Dictionary, id: String) -> Dictionary:
    for a in module.get("actions", []):
        if str(a.get("id", "")) == id:
            return a
    return {}

func _fits(a: Dictionary, t: Dictionary) -> bool:
    var want := str(a.get("target", ""))
    match str(t.kind):
        "":
            return want.is_empty()
        "ground":
            return want == "ground"
        "door":
            return want == "door"
        "corpse":
            return want == "corpse"
        "water":
            return want == "water"
        "piece":
            return want == "piece"
        "cell":
            return want == "cell"
        "object":
            return want.begins_with("object:") and (want.substr(7).split(",") as Array).has(str(t.info.type))
    return false

func _names(node: Node, t: Dictionary) -> Dictionary:
    var names := GMItemDatabase._names(node, {})
    names.erase("item_level")
    if str(t.get("kind", "")) == "object":
        names["uses"] = float(t.info.uses)
    return names

static func _ingredients_of(items_module: Dictionary, sources: Array, biome := "") -> Array:
    return (items_module.get("bases", []) as Array).filter(func(b: Dictionary) -> bool:
        return b.get("ingredient") is Dictionary and sources.has(str(b.ingredient.get("source", ""))) \
            and (biome.is_empty() or (b.ingredient.get("biomes", []) as Array).has(biome)))

func _carried(node: Node, c: Dictionary, t: Dictionary = {}) -> Array:
    ## The carried base ids that meet a consume entry, most first. piece_material: the piece's first material.
    var inv := GMItemDatabase._comp(node, "inventory")
    if bool(c.get("piece_material", false)):
        var mats: Array = (t.get("info", {}) as Dictionary).get("def", {}).get("materials", [])
        return [str(mats[0].base)] if not mats.is_empty() else []
    if c.has("base"):
        return [str(c.base)]
    var ids: Array = _ingredients_of(GMCrafting.items_module_for(node), (c.get("ingredient", {}) as Dictionary).get("sources", [])).map(func(b: Dictionary) -> String: return str(b.id))
    return ids.filter(func(id: String) -> bool: return GMCrafting.count_of(inv, id) > 0)

## Why a character cannot do an action on a target now ("" when it can).
func why_not(node: Node, a: Dictionary, t: Dictionary) -> String:
    var inv := GMItemDatabase._comp(node, "inventory")
    if inv == null:
        return "carries nothing"
    match str(t.kind):
        "object":
            if int(t.info.uses) <= 0:
                return "spent; it grows back"
            if str(a.get("unless", "")) == "lit" and bool(t.info.lit):
                return "already burning"
        "door":
            var d: Dictionary = t.info
            match str(a.get("when", "")):
                "locked":
                    if not bool(d.locked) or bool(d.get("barricaded", false)):
                        return "not locked"
                "closed":
                    if bool(d.open) or bool(d.get("barricaded", false)):
                        return "must be closed, not barricaded"
                "barricaded":
                    if not bool(d.get("barricaded", false)):
                        return "not barricaded"
        "corpse":
            if bool((t.node.get_meta("gm_blueprint_context", {}) as Dictionary).get("skinned", false)):
                return "already butchered"
        "piece":
            if str(a.get("when", "")) == "damaged" and float(t.info.hp) >= float(t.info.max_hp):
                return "not damaged"
            if str(a.get("piece", "")) == "dismantle" and not GMBuild.crate_empty(t.info):
                return "empty it first"
        "cell":
            var problem := GMBuild.problem(node, str(a.get("build", "")), t.center, str(t.facing))
            if not problem.is_empty():
                return problem
    var tools: Dictionary = a.get("tools", {}) if a.get("tools") is Dictionary else {}
    for f in tools.get("all", []):
        if GMItemDatabase.tool_for(node, str(f)).is_empty():
            return "needs a tool to %s" % str(f).replace("_", " ")
    var any: Array = tools.get("any", [])
    if not any.is_empty() and any.all(func(f: Variant) -> bool: return GMItemDatabase.tool_for(node, str(f)).is_empty()):
        return "needs a tool to %s" % " or ".join(any.map(func(f: Variant) -> String: return str(f).replace("_", " ")))
    for c in a.get("consume", []):
        var have := 0
        for id in _carried(node, c, t):
            have += GMCrafting.count_of(inv, str(id))
        if have < int(c.get("count", 1)):
            var want_base := str(c.get("base", "")) if c.has("base") else (str(_carried(node, c, t)[0]) if not _carried(node, c, t).is_empty() else "")
            var label := str(GMItemDatabase._base(GMCrafting.items_module_for(node), want_base).get("name", want_base))
            if c.has("ingredient"):
                label = "%s ingredient" % "/".join((c.ingredient.get("sources", []) as Array))
            return "needs %d %s" % [int(c.get("count", 1)), label]
    for tag in a.get("near", []):
        if not _near_tag(node, str(tag)):
            return "needs a %s nearby" % str(tag)
    return ""

func _near_tag(node: Node, tag: String) -> bool:
    var regions := _regions()
    if regions == null or not bool(regions.get("active")) or not (node is Node2D):
        return false
    for o in regions.objects_near((node as Node2D).global_position, GMTuning.number("work.reach") * 2.0):
        if (o.tags as Array).has(tag):
            return true
    return false

func seconds_of(node: Node, a: Dictionary, t: Dictionary) -> float:
    return maxf(0.0, GMAdvancement.evaluate(str(a.get("seconds", "1")), _names(node, t))) * GMTuning.number("work.time_scale")

## Every action here for a character: [{action, target, name, ok, why, seconds}].
func options(node: Node) -> Array:
    var module := module_for(node)
    var out: Array = []
    if module.is_empty():
        return out
    var targets := targets_near(node)
    for a in module.get("actions", []):
        for t in targets:
            if _fits(a, t):
                var why := why_not(node, a, t)
                out.append({"action": str(a.id), "target": str(t.id), "name": "%s%s" % [str(a.name), " (%s)" % str(t.name) if not str(t.name).is_empty() and str(t.kind) != "ground" else ""],
                    "ok": why.is_empty(), "why": why, "seconds": snappedf(seconds_of(node, a, t), 0.1)})
    return out

# ------------------------------------------------------------------ doing

## Begin an action on a target. instant finishes it now (tests, the GM). Returns {ok, detail, seconds}.
func start(node: Node, action_id: String, target_id: String, instant := false) -> Dictionary:
    var a := action_for(node, action_id)
    if a.is_empty():
        return {"ok": false, "detail": "No such action."}
    var t := _target(node, target_id)
    if t.is_empty() or not _fits(a, t):
        return {"ok": false, "detail": "Nothing like that within reach."}
    var why := why_not(node, a, t)
    if not why.is_empty():
        return {"ok": false, "detail": "%s: %s." % [str(a.name), why]}
    var seconds := seconds_of(node, a, t)
    cancel(node, "replaced")
    var health := GMItemDatabase._comp(node, "health") as GMHealthComponent
    var job := {"node": weakref(node), "action": action_id, "target": target_id, "seconds": seconds, "elapsed": 0.0,
        "from": (node as Node2D).global_position if node is Node2D else Vector2.ZERO, "health": health.current_health if health != null else 0.0}
    if instant or seconds <= 0.0:
        return finish(node, job)
    jobs[_id(node)] = job
    GMEvents.publish(&"work_started", {"actor": _id(node), "action": action_id, "target": target_id, "seconds": seconds})
    return {"ok": true, "detail": "%s: %ss." % [str(a.name), GMItemDatabase._num(seconds)], "seconds": seconds}

func cancel(node: Node, why := "") -> void:
    if not is_instance_valid(node) or not jobs.has(_id(node)):
        return
    var job: Dictionary = jobs[_id(node)]
    jobs.erase(_id(node))
    GMEvents.publish(&"work_cancelled", {"actor": _id(node), "action": str(job.action), "why": why})
    if node == player() and why != "replaced":
        message = "Stopped: %s." % why

func _process(delta: float) -> void:
    for id in jobs.keys():
        var job: Dictionary = jobs[id]
        var node: Node = (job.node as WeakRef).get_ref()
        if not is_instance_valid(node):
            jobs.erase(id)
            continue
        var health := GMItemDatabase._comp(node, "health") as GMHealthComponent
        if node is Node2D and (node as Node2D).global_position.distance_to(job.from) > GMTuning.number("work.cancel_distance"):
            cancel(node, "moved")
            continue
        if health != null and health.current_health < float(job.health):
            cancel(node, "hurt")
            continue
        job["elapsed"] = float(job.elapsed) + delta
        if float(job.elapsed) >= float(job.seconds):
            jobs.erase(id)
            var r := finish(node, job)
            if node == player():
                message = str(r.detail)

## Complete an action: check, consume, wear, yield, change the target, train the skill.
func finish(node: Node, job: Dictionary) -> Dictionary:
    var a := action_for(node, str(job.action))
    var t := _target(node, str(job.target))
    if a.is_empty() or t.is_empty() or not _fits(a, t):
        return {"ok": false, "detail": "The work came to nothing: the target is gone."}
    var why := why_not(node, a, t)
    if not why.is_empty():
        return {"ok": false, "detail": "%s: %s." % [str(a.name), why]}
    var inv := GMItemDatabase._comp(node, "inventory")
    var sheet := GMItemDatabase._comp(node, "sheet") as GMSheetComponent
    var names := _names(node, t)
    var used := _wear(node, a)
    if sheet != null and not str(a.get("skill", "")).is_empty():
        GMProgression.used(sheet, "work", str(a.skill), {"seconds": float(job.seconds)})
    for c in a.get("consume", []):
        var left := int(c.get("count", 1))
        for id in _carried(node, c, t):
            var take := mini(left, GMCrafting.count_of(inv, str(id)))
            GMCrafting._take(inv, str(id), take)
            left -= take
    if a.get("check") is Dictionary and sheet != null:
        var r := sheet.check(GMItemDatabase._check_spec(sheet, a.check, {}))
        if not bool(r.get("success", false)):
            GMEvents.publish(&"work_done", {"actor": _id(node), "action": str(a.id), "target": str(job.target), "ok": false})
            return {"ok": false, "detail": "%s failed (%s)." % [str(a.name), str(r.get("text", ""))]}
    var got: Array = []
    var rng := sheet._rng() if sheet != null else RandomNumberGenerator.new()
    var items_module := GMCrafting.items_module_for(node)
    var biome := _biome_at(node)
    for y in a.get("yields", []):
        if rng.randf() * 100.0 >= float(y.get("chance", 100)):
            continue
        var count := int(floor(GMAdvancement.evaluate(str(y.get("count", "1")), names)))
        if count <= 0:
            continue
        var base := str(y.get("base", ""))
        if y.get("ingredient") is Dictionary:
            var pool := _ingredients_of(items_module, y.ingredient.get("sources", []), biome if bool(y.ingredient.get("biome", false)) else "")
            if pool.is_empty():
                pool = _ingredients_of(items_module, y.ingredient.get("sources", []))
            if pool.is_empty():
                continue
            base = str(pool[rng.randi() % pool.size()].id)
        var item := GMItemDatabase.generate(items_module, GMTuning.integer("items.max_level"), "%s:%s:%d" % [str(a.id), base, Time.get_ticks_usec()], base, [], "common")
        if item.is_empty():
            item = GMItemDatabase.generate(items_module, GMTuning.integer("items.max_level"), "%s:%s:%d" % [str(a.id), base, Time.get_ticks_usec()], base)
        if item.is_empty():
            continue
        item["count"] = count
        GMItemDatabase.receive(node, item)
        got.append("%d %s" % [count, str(item.get("name", base))])
    _change_target(node, a, t)
    GMEvents.publish(&"work_done", {"actor": _id(node), "action": str(a.id), "target": str(job.target), "ok": true, "yields": got, "tools": used})
    return {"ok": true, "detail": "%s%s." % [str(a.name), ": %s" % ", ".join(got) if not got.is_empty() else ""], "yields": got}

## Wear on the tools an action used (one per needed function). Returns their names.
func _wear(node: Node, a: Dictionary) -> Array:
    var tools: Dictionary = a.get("tools", {}) if a.get("tools") is Dictionary else {}
    var picked := {}
    for f in tools.get("all", []):
        var it := GMItemDatabase.tool_for(node, str(f))
        if not it.is_empty():
            picked[str(it.uid)] = it
    for f in tools.get("any", []):
        var it := GMItemDatabase.tool_for(node, str(f))
        if not it.is_empty():
            picked[str(it.uid)] = it
            break
    var loss := int(a.get("wear", 0))
    for uid in picked:
        var it: Dictionary = picked[uid]
        if loss > 0 and it.get("durability") is Dictionary:
            it.durability["current"] = maxi(0, int(it.durability.current) - loss)
            if int(it.durability.current) == 0:
                GMEvents.publish(&"item_broken", {"actor": _id(node), "uid": str(uid), "name": str(it.get("name", ""))})
    if loss > 0 and not picked.is_empty():
        (GMItemDatabase._comp(node, "inventory") as GMInventoryComponent).touch()
        GMItemDatabase.sync(node)
    return picked.values().map(func(it: Dictionary) -> String: return str(it.get("name", "")))

func _biome_at(node: Node) -> String:
    var regions := _regions()
    if regions == null or not bool(regions.get("active")) or not (node is Node2D):
        return ""
    var key: String = regions.key_at((node as Node2D).global_position)
    var loaded: Dictionary = regions.get("_loaded")
    if not loaded.has(key):
        return ""
    var manifest: Dictionary = loaded[key].manifest
    return "dungeon" if str(manifest.get("kind", "")) == "dungeon" else str(manifest.get("biome", ""))

func _change_target(node: Node, a: Dictionary, t: Dictionary) -> void:
    var regions := _regions()
    var effect := str(a.get("object", ""))
    match str(t.kind):
        "object":
            var info: Dictionary = t.info
            var defs: Dictionary = regions.object_defs()
            var oid := str(info.id)
            if effect == "remove":
                regions.change_object(oid, {"type": ""})
            elif effect == "deplete":
                var uses := int(info.uses) - 1
                if uses > 0:
                    regions.change_object(oid, {"uses": uses})
                elif defs.has(str(info.def.get("becomes", ""))):
                    var into := str(info.def.becomes)
                    var hours := float((defs[into] as Dictionary).get("regrow_hours", 0))
                    regions.change_object(oid, {"type": into, "uses": int(defs[into].get("uses", 1)), "regrow_at": regions._now() + hours * 60.0 if hours > 0.0 else 0.0})
                elif float(info.def.get("regrow_hours", 0)) > 0.0:
                    regions.change_object(oid, {"uses": 0, "regrow_at": regions._now() + float(info.def.regrow_hours) * 60.0})
                else:
                    regions.change_object(oid, {"type": ""})
            elif effect.begins_with("light:"):
                var hours := float(effect.substr(6))
                var until: float = maxf(regions._now(), float((regions.get("_objects") as Dictionary).get(oid, {}).get("lit_until", 0.0))) + hours * 60.0
                regions.change_object(oid, {"lit_until": until})
        "ground":
            if effect.begins_with("create:") and regions != null and bool(regions.get("active")) and node is Node2D:
                regions.create_object(effect.substr(7), (node as Node2D).global_position)
        "door":
            var d: Dictionary = t.info
            match str(a.get("door", "")):
                "unlock":
                    regions.set_door_flags(str(d.id), false, false)
                "barricade":
                    regions.set_door_flags(str(d.id), bool(d.locked), true)
                "unbarricade":
                    regions.set_door_flags(str(d.id), bool(d.locked), false)
        "cell":
            GMBuild.built(node, str(a.get("build", "")), t.center, str(t.facing))
        "piece":
            var info: Dictionary = t.info
            var eff := str(a.get("piece", ""))
            if eff == "dismantle":
                GMBuild.dismantle(node, info)
            elif eff == "bash":
                var combat := GMItemDatabase._comp(node, "combat") as GMCombatComponent
                regions.damage_object(str(info.id), combat.attack_power if combat != null else GMTuning.number("build.bash_damage"), _id(node))
            elif eff.begins_with("repair:"):
                regions.change_object(str(info.id), {"hp": minf(float(info.max_hp), float(info.hp) + float(info.max_hp) * float(eff.substr(7)) / 100.0)})
        "corpse":
            var ctx: Dictionary = (t.node.get_meta("gm_blueprint_context", {}) as Dictionary).duplicate()
            ctx["skinned"] = true
            t.node.set_meta("gm_blueprint_context", ctx)

# ------------------------------------------------------------------ the screen and agents

func option_rows() -> Array:
    var who := player()
    if not is_instance_valid(who):
        return []
    return options(who).map(func(o: Dictionary) -> Dictionary:
        return {"id": "%s|%s" % [o.action, o.target], "text": "%s   %ss%s" % [o.name, GMItemDatabase._num(float(o.seconds)), "" if bool(o.ok) else "   (%s)" % o.why],
            "color": "" if bool(o.ok) else "#8a8a8a"})

func status_text() -> String:
    var who := player()
    if is_instance_valid(who) and jobs.has(_id(who)):
        var job: Dictionary = jobs[_id(who)]
        var a := action_for(who, str(job.action))
        return "%s: %d%%" % [str(a.get("name", job.action)), int(100.0 * float(job.elapsed) / maxf(0.01, float(job.seconds)))]
    return message

## What an agent sees: doable actions here and its current job.
func summary(node: Node) -> Dictionary:
    var doable: Array = options(node).filter(func(o: Dictionary) -> bool: return bool(o.ok)).slice(0, GMTuning.integer("work.agent_options"))
    var job: Dictionary = jobs.get(_id(node), {})
    return {"can": doable.map(func(o: Dictionary) -> Dictionary: return {"action": o.action, "target": o.target, "name": o.name, "seconds": o.seconds}),
        "working": {} if job.is_empty() else {"action": str(job.action), "target": str(job.target), "left": snappedf(float(job.seconds) - float(job.elapsed), 0.1)}}
