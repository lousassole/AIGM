extends RefCounted
class_name GMMagic
## Spells in the game (docs/MAGIC.md). A sheet system's `magic` rules module sets the resource casting spends
## (any id and name; a tracker on the sheet), schools, the parameters spell effects carry (any names; `role`
## ties one to value, duration, or area), deliveries, area shapes, and the formulas for cost, chance, failure,
## cooldown, concentration, and spellmaking. Costs and chances match mcp_server/magic.py:
## tests/fixtures/magic_vectors.json checks both.
## Casting: GMMagic.cast(caster, spell_id, {target: Node} or {point: Vector2}). Spellmaking: make_spell.

const BOLT_SCRIPT := "res://addons/game_master/runtime/gm_spell_bolt.gd"
const ROLES := ["value", "duration", "area"]

# ------------------------------------------------------------------ rules

static func _sheet(node: Node) -> GMSheetComponent:
    return GMItemDatabase._comp(node, "sheet") as GMSheetComponent if is_instance_valid(node) else null

## The magic module of a character's sheet system, or {}.
static func module_for(node: Node) -> Dictionary:
    var sheet := _sheet(node)
    return GMRules.for_system(sheet.system_id, "magic") if sheet != null else {}

static func effects_of(module: Dictionary) -> Dictionary:
    return GMRules.module("effects", str(module.get("effects", "")))

static func _eval(text: Variant, names: Dictionary) -> float:
    return GMAdvancement.evaluate(str(text), names)

## Each parameter as a number (a range counts as its middle), with <p>_min and <p>_max.
static func param_values(module: Dictionary, given: Dictionary) -> Dictionary:
    var out := {}
    var params: Dictionary = module.get("params", {}) if module.get("params") is Dictionary else {}
    for pid in params:
        var v: Variant = given.get(pid, (params[pid] as Dictionary).get("min", 0))
        var lo := float(v[0]) if v is Array and not (v as Array).is_empty() else float(v)
        var hi := float(v[-1]) if v is Array and not (v as Array).is_empty() else float(v)
        out[pid] = (lo + hi) / 2.0
        out["%s_min" % pid] = lo
        out["%s_max" % pid] = hi
    return out

## The parameter that plays a role (value, duration, area), or "".
static func role_param(module: Dictionary, role: String) -> String:
    var params: Dictionary = module.get("params", {}) if module.get("params") is Dictionary else {}
    for pid in params:
        if str((params[pid] as Dictionary).get("role", "")) == role:
            return str(pid)
    return ""

static func effect_cost(module: Dictionary, effects: Dictionary, entry: Dictionary, level := 1.0) -> float:
    var e := GMRules.effect(effects, str(entry.get("effect", "")))
    var names := param_values(module, entry.get("params", {}) if entry.get("params") is Dictionary else {})
    names["base_cost"] = float(e.get("base_cost", 1))
    names["level"] = level
    return maxf(0.0, _eval((module.get("cost", {}) as Dictionary).get("effect", "base_cost"), names))

static func spell_cost(module: Dictionary, effects: Dictionary, spell: Dictionary) -> float:
    var level := float(spell.get("level", 1))
    var list: Array = spell.get("effects", []) if spell.get("effects") is Array else []
    var total := 0.0
    for x in list:
        total += effect_cost(module, effects, x, level)
    var delivery: Dictionary = (module.get("deliveries", {}) as Dictionary).get(str(spell.get("delivery", "self")), {})
    var dmul := _eval(delivery.get("cost", "1"), {"level": level, "count": float(list.size())})
    return maxf(0.0, _eval((module.get("cost", {}) as Dictionary).get("spell", "effects * delivery"),
        {"effects": total, "delivery": dmul, "count": float(list.size()), "level": level}))

## The spell's school, else the school of its costliest effect.
static func school_of(module: Dictionary, effects: Dictionary, spell: Dictionary) -> String:
    if not str(spell.get("school", "")).is_empty():
        return str(spell.school)
    var best := {}
    var top := -1.0
    for x in spell.get("effects", []):
        var c := effect_cost(module, effects, x, float(spell.get("level", 1)))
        if c > top:
            top = c
            best = x
    return str(GMRules.effect(effects, str(best.get("effect", ""))).get("school", ""))

static func school(module: Dictionary, id: String) -> Dictionary:
    for s in module.get("schools", []):
        if s is Dictionary and str(s.get("id", "")) == id:
            return s
    return {}

## Formula names of a caster from its values: attributes, skills, level, the resource and its maximum.
static func names_from(module: Dictionary, attributes: Dictionary, skills: Dictionary, level: float, trackers: Dictionary) -> Dictionary:
    var names := {}
    for k in attributes:
        names[k] = float(attributes[k])
    for k in skills:
        names[k] = float(skills[k])
    names["level"] = level
    var r: Dictionary = module.get("resource", {}) if module.get("resource") is Dictionary else {}
    var rid := str(r.get("id", ""))
    if not rid.is_empty():
        var top := resource_max(module, names)
        names["%s_max" % rid] = top
        names[rid] = float(trackers.get(rid, top if str(r.get("start", "max")) == "max" else 0.0))
    return names

static func caster_names(node: Node, module: Dictionary) -> Dictionary:
    var sheet := _sheet(node)
    if sheet == null:
        return {}
    return names_from(module, sheet.effective_attributes(), sheet.skills, float(sheet.level), sheet.trackers)

static func resource_max(module: Dictionary, names: Dictionary) -> float:
    var r: Dictionary = module.get("resource", {}) if module.get("resource") is Dictionary else {}
    if not bool(r.get("enabled", true)) or str(r.get("id", "")).is_empty():
        return 0.0
    return maxf(0.0, _eval(r.get("max", "0"), names))

static func cast_names(module: Dictionary, effects: Dictionary, spell: Dictionary, caster: Dictionary) -> Dictionary:
    var names := caster.duplicate()
    var s := school(module, school_of(module, effects, spell))
    names["skill"] = float(caster.get(str(s.get("skill", "")), 0.0)) if not str(s.get("skill", "")).is_empty() else 0.0
    names["cost"] = spell_cost(module, effects, spell)
    return names

static func chance(module: Dictionary, effects: Dictionary, spell: Dictionary, caster: Dictionary) -> float:
    return clampf(_eval((module.get("casting", {}) as Dictionary).get("chance", "100"), cast_names(module, effects, spell, caster)), 0.0, 100.0)

static func fail_cost(module: Dictionary, effects: Dictionary, spell: Dictionary, caster: Dictionary) -> float:
    return maxf(0.0, _eval((module.get("casting", {}) as Dictionary).get("fail_cost", "0"), cast_names(module, effects, spell, caster)))

static func price(module: Dictionary, effects: Dictionary, spell: Dictionary, caster: Dictionary) -> float:
    var names := caster.duplicate()
    names["cost"] = spell_cost(module, effects, spell)
    return maxf(0.0, _eval((module.get("spellmaking", {}) as Dictionary).get("price", "0"), names))

# ------------------------------------------------------------------ the caster

## {id, name, current, max} of a character's casting resource, or {} when its magic spends none.
static func resource(node: Node) -> Dictionary:
    var module := module_for(node)
    var r: Dictionary = module.get("resource", {}) if module.get("resource") is Dictionary else {}
    var sheet := _sheet(node)
    if sheet == null or str(r.get("id", "")).is_empty() or not bool(r.get("enabled", true)):
        return {}
    var names := caster_names(node, module)
    return {"id": str(r.id), "name": str(r.get("name", r.id)), "current": float(names[str(r.id)]), "max": float(names["%s_max" % str(r.id)])}

## Put the resource on the sheet (full, or empty with start "zero") when it is missing.
static func ensure_resource(sheet: GMSheetComponent) -> void:
    var module := GMRules.for_system(sheet.system_id, "magic")
    var r: Dictionary = module.get("resource", {}) if module.get("resource") is Dictionary else {}
    var rid := str(r.get("id", ""))
    if rid.is_empty() or sheet.trackers.has(rid):
        return
    var names := names_from(module, sheet.effective_attributes(), sheet.skills, float(sheet.level), {})
    sheet.trackers[rid] = float(names[rid])
    sheet.mark_changed()

## One second of recovery: resource.regen, up to the maximum.
static func regenerate(sheet: GMSheetComponent, seconds: float) -> void:
    var module := GMRules.for_system(sheet.system_id, "magic")
    var r: Dictionary = module.get("resource", {}) if module.get("resource") is Dictionary else {}
    var rid := str(r.get("id", ""))
    if rid.is_empty() or not bool(r.get("enabled", true)) or not sheet.trackers.has(rid):
        return
    var names := names_from(module, sheet.effective_attributes(), sheet.skills, float(sheet.level), sheet.trackers)
    var top := float(names["%s_max" % rid])
    var now := float(sheet.trackers[rid])
    var next := minf(top, now + maxf(0.0, _eval(r.get("regen", "0"), names)) * seconds) if now < top else now
    if not is_equal_approx(next, now):
        sheet.trackers[rid] = next
        sheet.mark_changed()
        sheet.tracker_changed.emit(rid, next)

## A spell the character knows: its own (spellbook) first, then the module's. {} when unknown.
static func spell_of(node: Node, id: String) -> Dictionary:
    var sheet := _sheet(node)
    if sheet == null or not sheet.spells.has(id):
        return {}
    if sheet.spellbook.has(id) and sheet.spellbook[id] is Dictionary:
        return sheet.spellbook[id]
    return module_spell(module_for(node), id)

static func module_spell(module: Dictionary, id: String) -> Dictionary:
    for s in module.get("spells", []):
        if s is Dictionary and str(s.get("id", "")) == id:
            return s
    return {}

## What the character knows, with cost and chance: [{id, name, school, cost, chance, delivery}].
static func known(node: Node) -> Array:
    var sheet := _sheet(node)
    var module := module_for(node)
    if sheet == null or module.is_empty():
        return []
    var effects := effects_of(module)
    var caster := caster_names(node, module)
    var out: Array = []
    for id in sheet.spells:
        var sp := spell_of(node, str(id))
        if not sp.is_empty():
            out.append({"id": str(id), "name": str(sp.get("name", id)), "school": school_of(module, effects, sp), "delivery": str(sp.get("delivery", "self")),
                "cost": snappedf(spell_cost(module, effects, sp), 0.1), "chance": snappedf(chance(module, effects, sp, caster), 0.1)})
    return out

## Effect ids a character may use in spellmaking: those of the spells it knows.
static func known_effects(node: Node) -> Array:
    var out: Array = []
    var sheet := _sheet(node)
    for id in (sheet.spells if sheet != null else []):
        for x in spell_of(node, str(id)).get("effects", []):
            if not out.has(str(x.get("effect", ""))):
                out.append(str(x.get("effect", "")))
    return out

## Teach or forget a spell. A spell of the character's own spellbook goes with it when forgotten.
static func grant(node: Node, id: String, revoke := false) -> Dictionary:
    var sheet := _sheet(node)
    if sheet == null:
        return {"ok": false, "detail": "no sheet"}
    if revoke:
        if not sheet.spells.has(id):
            return {"ok": false, "detail": "does not know %s" % id}
        sheet.spells.erase(id)
        sheet.spellbook.erase(id)
        sheet.mark_changed()
        return {"ok": true, "detail": "forgot %s" % id}
    if module_spell(module_for(node), id).is_empty() and not sheet.spellbook.has(id):
        return {"ok": false, "detail": "no spell %s in this system's magic" % id}
    if not sheet.spells.has(id):
        sheet.spells.append(id)
        sheet.mark_changed()
    sheet.emit_event(&"spell_learned", {"spell": id})
    return {"ok": true, "detail": "learned %s" % id}

# ------------------------------------------------------------------ casting

static func _now() -> float:
    return Time.get_ticks_msec() / 1000.0

## Cast a known spell. aim: {target: Node} or {point: Vector2}; self spells need neither.
## Returns {ok, detail, failed?}.
static func cast(caster: Node, spell_id: String, aim: Dictionary = {}) -> Dictionary:
    var sheet := _sheet(caster)
    var module := module_for(caster)
    if sheet == null or module.is_empty():
        return {"ok": false, "detail": "this character has no magic"}
    var spell := spell_of(caster, spell_id)
    if spell.is_empty():
        return {"ok": false, "detail": "does not know %s" % spell_id}
    if not GMCombatRules.can_act(caster):
        return {"ok": false, "detail": "cannot act (a condition)"}
    if _now() < sheet.cast_ready_at:
        return {"ok": false, "detail": "still recovering from the last spell"}
    var inv := GMItemDatabase._comp(caster, "inventory")
    for req in spell.get("requires", []):
        if inv == null or _find_base(inv, str(req.get("item", ""))).is_empty():
            return {"ok": false, "detail": "%s needs %s" % [str(spell.get("name", spell_id)), str(req.get("item", ""))]}
    var effects := effects_of(module)
    var caster_n := caster_names(caster, module)
    var cost := spell_cost(module, effects, spell)
    var res := resource(caster)
    if not res.is_empty() and float(res.current) + 0.0001 < cost:
        return {"ok": false, "detail": "not enough %s (%s of %s)" % [str(res.name), _num(float(res.current)), _num(cost)]}
    var casting: Dictionary = module.get("casting", {}) if module.get("casting") is Dictionary else {}
    var names := cast_names(module, effects, spell, caster_n)
    sheet.cast_ready_at = _now() + maxf(0.0, _eval(casting.get("cooldown", "0"), names))
    var rng := sheet._rng()
    var odds := chance(module, effects, spell, caster_n)
    if rng.randf() * 100.0 >= odds:
        var lost := fail_cost(module, effects, spell, caster_n)
        if not res.is_empty():
            sheet.adjust_tracker(str(res.id), -minf(lost, float(res.current)))
        sheet.emit_event(&"spell_failed", {"spell": spell_id, "name": str(spell.get("name", spell_id)), "chance": snappedf(odds, 0.1), "lost": lost})
        return {"ok": false, "failed": true, "detail": "%s fizzles (%s%% chance)" % [str(spell.get("name", spell_id)), _num(odds)]}
    if not res.is_empty():
        sheet.adjust_tracker(str(res.id), -cost)
    GMProgression.used(sheet, "cast", str(school(module, school_of(module, effects, spell)).get("skill", "")), {"cost": cost})
    for req in spell.get("requires", []):
        if bool(req.get("consume", false)):
            inv.consume(str(_find_base(inv, str(req.item)).get("uid", "")))
    if bool(spell.get("concentration", false)):
        end_concentration(caster)
        sheet.concentrating = spell_id
    var from := (caster as Node2D).global_position if caster is Node2D else Vector2.ZERO
    var point: Vector2 = (aim.target as Node2D).global_position if aim.get("target") is Node2D and is_instance_valid(aim.target) else Vector2(aim.get("point", from))
    sheet.emit_event(&"spell_cast", {"spell": spell_id, "name": str(spell.get("name", spell_id)), "cost": cost, "delivery": str(spell.get("delivery", "self")),
        "tags": spell.get("tags", []), "x": point.x, "y": point.y})
    match str(spell.get("delivery", "self")):
        "target":
            var d: Dictionary = (module.get("deliveries", {}) as Dictionary).get("target", {})
            var bolt := Node2D.new()
            bolt.set_script(load(BOLT_SCRIPT))
            var dir := (point - from).normalized() if point.distance_to(from) > 1.0 else Vector2.RIGHT
            bolt.call("launch", caster, spell, dir, float(d.get("speed", GMTuning.number("magic.bolt_speed"))), float(d.get("range", GMTuning.number("magic.bolt_range"))),
                _color(module, effects, spell))
            caster.get_parent().add_child(bolt)
            bolt.global_position = from
        "touch":
            var d: Dictionary = (module.get("deliveries", {}) as Dictionary).get("touch", {})
            var reach := float(d.get("reach", GMTuning.number("magic.touch_reach")))
            var target: Node = aim.target if aim.get("target") is Node2D and is_instance_valid(aim.target) and (aim.target as Node2D).global_position.distance_to(from) <= reach else _nearest(caster, point, reach)
            if target == null:
                sheet.emit_event(&"spell_missed", {"spell": spell_id, "why": "nothing within reach"})
                return {"ok": true, "detail": "%s touches nothing" % str(spell.get("name", spell_id))}
            impact(caster, spell, (target as Node2D).global_position, target)
        _:
            impact(caster, spell, from if str(spell.get("shape", "")) not in ["cone", "line"] else point, caster if str(spell.get("delivery", "self")) == "self" and str(spell.get("shape", "")).is_empty() else null)
    return {"ok": true, "detail": "cast %s" % str(spell.get("name", spell_id))}

static func _num(v: float) -> String:
    return str(snappedf(v, 0.1)).trim_suffix(".0")

static func _find_base(inv: GMInventoryComponent, base: String) -> Dictionary:
    for it in inv.items:
        if it is Dictionary and (str(it.get("base", "")) == base or str(it.get("id", "")) == base):
            return it
    return {}

static func _color(module: Dictionary, effects: Dictionary, spell: Dictionary) -> Color:
    var c := str(school(module, school_of(module, effects, spell)).get("color", ""))
    return Color.html(c) if Color.html_is_valid(c) else GMTuning.color("magic.bolt_color")

## Entities that can be struck: anything with health in the scene.
static func _bodies(from: Node) -> Array:
    var out: Array = []
    if from == null or not from.is_inside_tree():
        return out
    for group in ["gm_persistent", "actors"]:
        for n in from.get_tree().get_nodes_in_group(group):
            if n is Node2D and not out.has(n) and not n.is_queued_for_deletion() and GMItemDatabase._comp(n, "health") != null:
                out.append(n)
    return out

static func _nearest(caster: Node, point: Vector2, reach: float) -> Node:
    var best: Node = null
    var from := (caster as Node2D).global_position
    for n in _bodies(caster):
        if n != caster and (n as Node2D).global_position.distance_to(from) <= reach and (best == null or (n as Node2D).global_position.distance_to(point) < (best as Node2D).global_position.distance_to(point)):
            best = n
    return best

## The spell lands at `point`, striking `struck` (or nobody): every target the shape and area reach takes its effects.
static func impact(caster: Node, spell: Dictionary, point: Vector2, struck: Node) -> void:
    if not is_instance_valid(caster):
        return
    var module := module_for(caster)
    var effects := effects_of(module)
    var area_param := role_param(module, "area")
    var from := (caster as Node2D).global_position
    var dir := (point - from).normalized() if point.distance_to(from) > 1.0 else Vector2.RIGHT
    var shapes: Dictionary = module.get("shapes", {}) if module.get("shapes") is Dictionary else {}
    var shape := str(spell.get("shape", "sphere"))
    for x in spell.get("effects", []):
        var e := GMRules.effect(effects, str(x.get("effect", "")))
        var given: Dictionary = x.get("params", {}) if x.get("params") is Dictionary else {}
        var rolled := _roll(caster, given)
        var area := float(rolled.get(area_param, 0.0)) if not area_param.is_empty() else 0.0
        var targets: Array = []
        if area <= 0.0:
            if struck != null and is_instance_valid(struck):
                targets.append(struck)
        else:
            for n in _bodies(caster):
                var p := (n as Node2D).global_position
                var inside := false
                match shape:
                    "cone":
                        var half := deg_to_rad(float((shapes.get("cone", {}) as Dictionary).get("angle", GMTuning.number("magic.cone_angle")))) / 2.0
                        inside = p.distance_to(from) <= area and (p - from).length() > 0.0 and absf(dir.angle_to(p - from)) <= half
                    "line":
                        var along := (p - from).dot(dir)
                        inside = along >= 0.0 and along <= area and absf((p - from).cross(dir)) <= float((shapes.get("line", {}) as Dictionary).get("width", GMTuning.number("magic.line_width"))) / 2.0
                    _:
                        inside = p.distance_to(point) <= area
                if inside and not (n == caster and bool(e.get("harmful", false))):
                    targets.append(n)
        for t in targets:
            apply_effect(caster, t, spell, x, e, rolled, module)
    var hit_ids: Array = []
    if struck != null and is_instance_valid(struck):
        hit_ids.append(str(struck.get_meta("gm_save_id", struck.name)))
    var sheet := _sheet(caster)
    if sheet != null:
        sheet.emit_event(&"spell_landed", {"spell": str(spell.get("id", "")), "x": point.x, "y": point.y, "struck": hit_ids})

## Roll each parameter: a [low, high] range gives a value within it (whole when both ends are whole).
static func _roll(caster: Node, given: Dictionary) -> Dictionary:
    var out := {}
    var sheet := _sheet(caster)
    var rng := sheet._rng() if sheet != null else RandomNumberGenerator.new()
    for pid in given:
        var v: Variant = given[pid]
        if v is Array and (v as Array).size() == 2:
            var lo := float(v[0])
            var hi := float(v[1])
            out[pid] = float(rng.randi_range(int(lo), int(hi))) if lo == floorf(lo) and hi == floorf(hi) else rng.randf_range(lo, hi)
        else:
            out[pid] = float(v)
    return out

## One effect on one target: the target's save, then what the effect's `apply` does.
static func apply_effect(caster: Node, target: Node, spell: Dictionary, entry: Dictionary, e: Dictionary, rolled: Dictionary, module: Dictionary) -> void:
    var value_param := role_param(module, "value")
    var duration_param := role_param(module, "duration")
    var value := float(rolled.get(value_param, 0.0)) * float(e.get("sign", 1)) if not value_param.is_empty() else 0.0
    var duration := float(rolled.get(duration_param, 0.0)) if not duration_param.is_empty() else 0.0
    var lasting := maxf(duration, float((module.get("casting", {}) as Dictionary).get("min_duration", GMTuning.number("magic.min_duration"))))
    var save: Dictionary = entry.get("save", {}) if entry.get("save") is Dictionary else {}
    var tsheet := _sheet(target)
    var saved := false
    if not save.is_empty() and tsheet != null and target != caster:
        var names := cast_names(module, effects_of(module), spell, caster_names(caster, module))
        names.merge(param_values(module, entry.get("params", {}) if entry.get("params") is Dictionary else {}), true)
        var result := tsheet.check({"attribute": str(save.get("attribute", "")), "skill": str(save.get("skill", "")), "dc": _eval(save.get("dc", "10"), names), "save": true})
        saved = bool(result.get("success", false))
        if saved and str(save.get("on_save", "half")) == "negate":
            _report(caster, target, spell, e, 0.0, true)
            return
        if saved:
            value /= 2.0
    var fx := GMItemDatabase._comp(target, "effects") as GMEffectsComponent
    var id := "spell:%s:%s" % [str(spell.get("id", "")), str(e.get("id", ""))]
    var kind := "debuff" if bool(e.get("harmful", false)) else "buff"
    var held := bool(spell.get("concentration", false))
    match str(e.get("apply", "")):
        "damage":
            if duration > 0.0 and fx != null:
                fx.add_effect({"id": id, "name": str(e.get("name", "")), "kind": "debuff", "duration": duration, "source": "spell", "tick": {"health": -absf(value)}})
            else:
                var hurtbox := GMItemDatabase._comp(target, "hurtbox") as GMHurtboxComponent
                var health := GMItemDatabase._comp(target, "health") as GMHealthComponent
                if hurtbox != null:
                    hurtbox.receive_damage(absf(value), caster, StringName(str(e.get("damage_type", "magic"))))
                elif health != null:
                    health.apply_damage(absf(value), StringName(str(e.get("damage_type", "magic"))))
        "heal":
            if duration > 0.0 and fx != null:
                fx.add_effect({"id": id, "name": str(e.get("name", "")), "kind": "buff", "duration": duration, "source": "spell", "tick": {"health": absf(value)}})
            elif GMItemDatabase._comp(target, "health") != null:
                (GMItemDatabase._comp(target, "health") as GMHealthComponent).heal(absf(value))
        "tick", "modifier":
            if fx != null:
                var parts := GMItemDatabase._effect_parts([{"effect": str(e.id), "value": value * float(e.get("sign", 1))}], effects_of(module))
                fx.add_effect({"id": id, "name": str(e.get("name", "")), "kind": kind, "duration": 0.0 if held else lasting, "source": "spell",
                    "modifiers": parts.modifiers, "tick": parts.tick})
                if held and _sheet(caster) != null:
                    _sheet(caster).held_effects.append({"target": weakref(target), "id": id})
        "change":
            _change(target, str(e.get("target", "")), value)
        "condition":
            if fx != null:
                fx.add_effect({"id": id, "name": str(e.get("name", "")), "kind": kind, "duration": 0.0 if held else lasting, "source": "spell",
                    "condition": str(e.get("condition", ""))})
                if held and _sheet(caster) != null:
                    _sheet(caster).held_effects.append({"target": weakref(target), "id": id})
        "event":
            var events := (Engine.get_main_loop() as SceneTree).root.get_node_or_null("GMEvents")
            if events != null:
                events.publish(&"magic.effect", {"effect": str(e.get("id", "")), "spell": str(spell.get("id", "")), "spell_name": str(spell.get("name", "")),
                    "caster": str(caster.get_meta("gm_save_id", caster.name)), "target": str(target.get_meta("gm_save_id", target.name)),
                    "params": rolled.duplicate(), "value": value, "duration": duration, "saved": saved, "tags": spell.get("tags", []), "spell_def": spell.duplicate(true)})
    _report(caster, target, spell, e, value, saved)

static func _change(target: Node, path: String, value: float) -> void:
    var parts := path.split(".")
    if parts.size() != 2:
        return
    if parts[0] == "tracker":
        var sheet := _sheet(target)
        if sheet == null or not sheet.trackers.has(parts[1]):
            return
        var res := resource(target)
        var top := float(res.max) if not res.is_empty() and str(res.id) == parts[1] else INF
        sheet.adjust_tracker(parts[1], clampf(float(sheet.trackers[parts[1]]) + value, 0.0, top) - float(sheet.trackers[parts[1]]))
        return
    var comp := GMItemDatabase._comp(target, parts[0]) as GMRuntimeComponent
    if comp != null and parts[1] in comp:
        comp.set(parts[1], maxf(0.0, float(comp.get(parts[1])) + value))
        comp.mark_changed()

static func _report(caster: Node, target: Node, spell: Dictionary, e: Dictionary, value: float, saved: bool) -> void:
    var sheet := _sheet(caster)
    if sheet != null:
        sheet.emit_event(&"spell_hit", {"spell": str(spell.get("id", "")), "effect": str(e.get("id", "")), "target": str(target.get_meta("gm_save_id", target.name)),
            "value": snappedf(value, 0.01), "saved": saved})

## End the caster's concentration spell: the effects it holds on every target go.
static func end_concentration(caster: Node, why := "") -> void:
    var sheet := _sheet(caster)
    if sheet == null or sheet.concentrating.is_empty():
        return
    for h in sheet.held_effects:
        var t: Variant = (h.target as WeakRef).get_ref()
        if t != null and GMItemDatabase._comp(t, "effects") != null:
            (GMItemDatabase._comp(t, "effects") as GMEffectsComponent).remove_effect(str(h.id))
    var was := sheet.concentrating
    sheet.held_effects.clear()
    sheet.concentrating = ""
    sheet.mark_changed()
    if not why.is_empty():
        sheet.emit_event(&"concentration_broken", {"spell": was, "why": why})

## Damage taken while concentrating calls a check (casting.concentration); a failure ends the spell.
static func on_damaged(sheet: GMSheetComponent, amount: float) -> void:
    if sheet.concentrating.is_empty():
        return
    var conc: Dictionary = (GMRules.for_system(sheet.system_id, "magic").get("casting", {}) as Dictionary).get("concentration", {})
    if conc.is_empty() or not bool(conc.get("enabled", true)):
        return
    var result := sheet.check({"attribute": str(conc.get("attribute", "")), "skill": str(conc.get("skill", "")), "dc": _eval(conc.get("dc", "10"), {"damage": amount}), "save": true})
    if not bool(result.get("success", false)):
        end_concentration(sheet.entity, "damage")

# ------------------------------------------------------------------ spellmaking

## Spellmakers within reach: entities whose blueprint context lists "spellmaking" among its services.
static func spellmakers_near(node: Node2D, reach := -1.0) -> Array:
    if reach < 0.0:
        reach = GMTuning.number("magic.spellmaker_reach")
    var out: Array = []
    for other in node.get_tree().get_nodes_in_group("gm_persistent"):
        if other != node and other is Node2D and (other as Node2D).global_position.distance_to(node.global_position) <= reach:
            var services: Variant = (other.get_meta("gm_blueprint_context", {}) as Dictionary).get("services", [])
            if services is Array and (services as Array).has("spellmaking"):
                out.append(other)
    return out

## Check a spell a character wants to make. Returns problems ([] when it may be made).
static func check_made(node: Node, def: Dictionary) -> Array:
    var module := module_for(node)
    var making: Dictionary = module.get("spellmaking", {}) if module.get("spellmaking") is Dictionary else {}
    var problems: Array = []
    if module.is_empty() or not bool(making.get("enabled", false)):
        return ["this character's magic has no spellmaking"]
    var list: Array = def.get("effects", []) if def.get("effects") is Array else []
    if list.is_empty() or list.size() > int(making.get("max_effects", 1)):
        problems.append("a spell holds 1 to %d effects" % int(making.get("max_effects", 1)))
    var name := str(def.get("name", "")).strip_edges()
    if name.is_empty() or name.length() > GMTuning.integer("limits.spell_name_chars"):
        problems.append("a spell needs a name of 1 to %d characters" % GMTuning.integer("limits.spell_name_chars"))
    if not (module.get("deliveries", {}) as Dictionary).has(str(def.get("delivery", "self"))):
        problems.append("delivery must be one of %s" % ", ".join((module.get("deliveries", {}) as Dictionary).keys()))
    if not str(def.get("shape", "")).is_empty() and not (module.get("shapes", {}) as Dictionary).has(str(def.shape)):
        problems.append("shape must be one of %s" % ", ".join((module.get("shapes", {}) as Dictionary).keys()))
    var knows := known_effects(node)
    var effects := effects_of(module)
    var params: Dictionary = module.get("params", {}) if module.get("params") is Dictionary else {}
    for x in list:
        var id := str(x.get("effect", "")) if x is Dictionary else ""
        var e := GMRules.effect(effects, id)
        if e.is_empty() or not ["damage", "heal", "tick", "modifier", "change", "event", "condition"].has(str(e.get("apply", ""))):
            problems.append("%s cannot be cast" % id)
        elif bool(making.get("known_effects", true)) and not knows.has(id):
            problems.append("does not know %s" % str(e.get("name", id)))
        for pid in (x.get("params", {}) if x is Dictionary and x.get("params") is Dictionary else {}):
            var v: Variant = x.params[pid]
            var vals: Array = v if v is Array else [v]
            if not params.has(pid):
                problems.append("no parameter %s" % pid)
            elif vals.is_empty() or vals.size() > 2 or float(vals[0]) < float(params[pid].get("min", 0)) or float(vals[-1]) > float(params[pid].get("max", 0)) or float(vals[0]) > float(vals[-1]):
                problems.append("%s must be within %s to %s" % [pid, str(params[pid].get("min", 0)), str(params[pid].get("max", 0))])
    return problems

## Make a spell at a spellmaker: checked, paid for, and added to the character's own spellbook.
static func make_spell(node: Node, def: Dictionary, at_spellmaker := true) -> Dictionary:
    var sheet := _sheet(node)
    if sheet == null:
        return {"ok": false, "detail": "no sheet"}
    if at_spellmaker and (not (node is Node2D) or spellmakers_near(node as Node2D).is_empty()):
        return {"ok": false, "detail": "no spellmaker within reach"}
    var problems := check_made(node, def)
    if not problems.is_empty():
        return {"ok": false, "detail": "; ".join(problems)}
    var module := module_for(node)
    var effects := effects_of(module)
    var spell := {"name": str(def.name).strip_edges(), "delivery": str(def.get("delivery", "self")), "level": float(def.get("level", 1)),
        "effects": (def.effects as Array).duplicate(true), "made_by": str(node.get_meta("gm_save_id", node.name))}
    for k in ["shape", "school"]:
        if not str(def.get(k, "")).is_empty():
            spell[k] = str(def[k])
    var base := str(spell.name).to_lower().replace(" ", "_").validate_node_name()
    var id := "own_%s" % base
    var n := 1
    while sheet.spells.has(id):
        n += 1
        id = "own_%s_%d" % [base, n]
    spell["id"] = id
    var cost := price(module, effects, spell, caster_names(node, module))
    var pay := str((module.get("spellmaking", {}) as Dictionary).get("pay_with", ""))
    if not pay.is_empty() and cost > 0.0:
        if float(sheet.trackers.get(pay, 0.0)) < cost:
            return {"ok": false, "detail": "costs %s %s" % [_num(cost), pay]}
        sheet.adjust_tracker(pay, -cost)
    sheet.spellbook[id] = spell
    sheet.spells.append(id)
    sheet.mark_changed()
    sheet.emit_event(&"spell_made", {"spell": id, "name": spell.name, "price": cost})
    return {"ok": true, "detail": "made %s" % spell.name, "spell": spell}
