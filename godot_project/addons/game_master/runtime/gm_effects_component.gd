extends "gm_runtime_component.gd"
class_name GMEffectsComponent
## Buffs, debuffs, and status effects. An effect:
## {id, name, kind: buff|debuff|status, duration (seconds, 0 = until removed), source,
##  modifiers: {"movement.speed": {"add": n, "mul": n}, "attr.STR": {"add": n}}, tick: {"health": per second}}
## Component modifiers rewrite the sibling component's field from its value before any effect; attribute
## modifiers go to the sheet component. Ticks heal (positive) or harm (negative) every second.
## Events: effect_added, effect_removed, effect_expired.

var effects: Array = []
var _base: Dictionary = {}   # "component.field" -> value before effects
var _tick_accum := 0.0

func initialize(owner_entity: Node, values: Dictionary) -> void:
    super.initialize(owner_entity, values)
    for e in config.get("effects", []):
        if e is Dictionary:
            effects.append(_clean(e))
    set_physics_process(true)
    _apply.call_deferred()

func _clean(e: Dictionary) -> Dictionary:
    var duration := maxf(0.0, float(e.get("duration", 0.0)))
    return {"id": str(e.get("id", e.get("name", "effect"))), "name": str(e.get("name", e.get("id", "effect"))),
        "kind": str(e.get("kind", "status")) if str(e.get("kind", "status")) in ["buff", "debuff", "status"] else "status",
        "duration": duration, "remaining": float(e.get("remaining", duration)), "source": str(e.get("source", "")),
        "modifiers": (e.get("modifiers", {}) as Dictionary).duplicate(true) if e.get("modifiers", {}) is Dictionary else {},
        "tick": (e.get("tick", {}) as Dictionary).duplicate(true) if e.get("tick", {}) is Dictionary else {},
        "condition": str(e.get("condition", ""))}

## Add or refresh an effect (same id replaces it). Returns the stored effect.
## An effect naming a condition (docs/COMBAT.md) takes the condition's modifiers when it brings none.
func add_effect(e: Dictionary) -> Dictionary:
    var clean := _clean(e)
    if not str(clean.condition).is_empty() and (clean.modifiers as Dictionary).is_empty():
        var c := GMCombatRules.condition_def(GMCombatRules.module_for(entity), str(clean.condition))
        if c.get("modifiers") is Dictionary:
            clean["modifiers"] = (c.modifiers as Dictionary).duplicate(true)
        if str(e.get("name", "")).is_empty() and c.has("name"):
            clean["name"] = str(c.name)
    remove_effect(clean.id, false)
    effects.append(clean)
    _apply()
    mark_changed()
    emit_event(&"effect_added", {"effect": clean.id, "name": clean.name, "kind": clean.kind, "duration": clean.duration})
    return clean

func remove_effect(id: String, announce := true) -> bool:
    for i in effects.size():
        if str(effects[i].id) == id:
            var gone: Dictionary = effects[i]
            effects.remove_at(i)
            _apply()
            mark_changed()
            if announce:
                emit_event(&"effect_removed", {"effect": id, "name": gone.name})
            return true
    return false

func has_effect(id: String) -> bool:
    return effects.any(func(e: Dictionary) -> bool: return str(e.id) == id)

## What an agent is told: name, kind, seconds left.
func summary() -> Array:
    return effects.map(func(e: Dictionary) -> Dictionary:
        return {"id": e.id, "name": e.name, "kind": e.kind, "remaining": snappedf(float(e.remaining), 0.1) if float(e.duration) > 0 else 0})

func _runtime() -> Node:
    return entity.get_node_or_null("RuntimeComponents") if is_instance_valid(entity) else null

func _apply() -> void:
    var runtime := _runtime()
    if runtime == null:
        return
    var adds := {}
    var muls := {}
    var attrs := {}
    for e in effects:
        for target in e.modifiers:
            var m: Dictionary = e.modifiers[target] if e.modifiers[target] is Dictionary else {}
            if str(target).begins_with("attr."):
                var a := str(target).substr(5)
                attrs[a] = float(attrs.get(a, 0.0)) + float(m.get("add", 0.0))
                continue
            adds[target] = float(adds.get(target, 0.0)) + float(m.get("add", 0.0))
            muls[target] = float(muls.get(target, 1.0)) * float(m.get("mul", 1.0))
    var sheet := runtime.get_component_by_type("sheet") as GMSheetComponent
    if sheet != null:
        sheet.set_modifier("effects", attrs)
    var targets: Array = _base.keys()
    for t in adds:
        if not targets.has(t):
            targets.append(t)
    for target in targets:
        var parts := str(target).split(".")
        if parts.size() != 2:
            continue
        var comp: GMRuntimeComponent = runtime.get_component_by_type(parts[0])
        if comp == null or not (parts[1] in comp):
            continue
        if not _base.has(target):
            _base[target] = float(comp.get(parts[1]))
        var value := maxf(0.0, float(_base[target]) * float(muls.get(target, 1.0)) + float(adds.get(target, 0.0)))
        comp.set(parts[1], value)
        comp.mark_changed()
        if not adds.has(target):
            _base.erase(target)

func _physics_process(delta: float) -> void:
    if effects.is_empty() or not initialized:
        return
    _tick_accum += delta
    var whole := _tick_accum >= 1.0
    if whole:
        _tick_accum -= 1.0
    var expired: Array = []
    for e in effects:
        if float(e.duration) > 0.0:
            e.remaining = float(e.remaining) - delta
            if float(e.remaining) <= 0.0:
                expired.append(e)
        if whole and (e.tick as Dictionary).has("health"):
            var health := _runtime().get_component_by_type("health") as GMHealthComponent if _runtime() != null else null
            if health != null:
                var amount := float(e.tick.health)
                if amount < 0.0:
                    health.apply_damage(-amount, &"effect")
                else:
                    health.heal(amount)
    if whole:
        mark_changed()
    for e in expired:
        effects.erase(e)
        _apply()
        mark_changed()
        emit_event(&"effect_expired", {"effect": e.id, "name": e.name})

func capture_state() -> Dictionary:
    return {"effects": effects.duplicate(true), "base": _base.duplicate(true)}

func restore_state(state: Dictionary) -> void:
    effects = []
    for e in state.get("effects", []):
        if e is Dictionary:
            effects.append(_clean(e))
    _base = (state.get("base", {}) as Dictionary).duplicate(true)
    _apply()
    mark_changed()
