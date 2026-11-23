extends RefCounted
class_name GMRest
## Resting (docs/PROGRESSION.md). A sheet system's `rest` rules module, when enabled, lets a character rest for
## whole game hours: the clock advances an hour at a time, `per_hour` formulas restore component fields
## (health.current_health) and trackers (tracker.mana), and an `interrupt` chance (percent per hour) can cut the
## rest short. No rest begins with a hostile within `hostile_radius`. Resting `long_rest.hours` or more clears the
## listed conditions and restores the `full` targets completely.

static func module_for(node: Node) -> Dictionary:
    var sheet := GMItemDatabase._comp(node, "sheet") as GMSheetComponent if is_instance_valid(node) else null
    if sheet == null:
        return {}
    var m := GMRules.for_system(sheet.system_id, "rest")
    return m if not m.is_empty() and bool(m.get("enabled", true)) else {}

## A hostile within the module's radius, or null.
static func threat_near(node: Node2D, radius: float) -> Node:
    var mine := GMItemDatabase._comp(node, "faction") as GMFactionComponent
    for group in ["gm_persistent", "actors"]:
        for other in node.get_tree().get_nodes_in_group(group):
            if other == node or not (other is Node2D) or (other as Node2D).global_position.distance_to(node.global_position) > radius:
                continue
            var health := GMItemDatabase._comp(other, "health") as GMHealthComponent
            if health != null and health.current_health <= health.death_threshold:
                continue
            var theirs := GMItemDatabase._comp(other, "faction") as GMFactionComponent
            if (mine != null and mine.is_hostile_to(other)) or (theirs != null and theirs.is_hostile_to(node)):
                return other
    return null

static func _names(node: Node) -> Dictionary:
    var sheet := GMItemDatabase._comp(node, "sheet") as GMSheetComponent
    var names := GMMagic.caster_names(node, GMMagic.module_for(node)) if not GMMagic.module_for(node).is_empty() else {}
    for k in sheet.effective_attributes():
        names[k] = float(sheet.effective_attributes()[k])
    for k in sheet.skills:
        names[k] = float(sheet.skills[k])
    for k in sheet.trackers:
        if not names.has(k):
            names[k] = float(sheet.trackers[k])
    names["level"] = float(sheet.level)
    names.merge(GMItemDatabase.tool_names(node), true)  # tool_camp and the like (docs/TOOLS.md)
    var work := (Engine.get_main_loop() as SceneTree).root.get_node_or_null("GMWork")
    names["near_fire"] = 1.0 if work != null and work._near_tag(node, "fire") else 0.0
    names["near_bed"] = 1.0 if work != null and work._near_tag(node, "bed") else 0.0
    var health := GMItemDatabase._comp(node, "health") as GMHealthComponent
    names["health"] = health.current_health if health != null else 0.0
    names["health_max"] = health.max_health if health != null else 0.0
    return names

## The most a target holds: health's maximum, a tracker's max, or the magic resource's maximum. INF without one.
static func _top(node: Node, target: String) -> float:
    if target == "health.current_health":
        var health := GMItemDatabase._comp(node, "health") as GMHealthComponent
        return health.max_health if health != null else INF
    if target.begins_with("tracker."):
        var id := target.get_slice(".", 1)
        var res := GMMagic.resource(node)
        if not res.is_empty() and str(res.id) == id:
            return float(res.max)
        var sheet := GMItemDatabase._comp(node, "sheet") as GMSheetComponent
        for t in GMSheetComponent.load_system(sheet.system_id).get("trackers", []):
            if str(t.get("id", "")) == id:
                return float(t.get("max", INF))
    return INF

static func _value(node: Node, target: String) -> float:
    if target.begins_with("tracker."):
        var sheet := GMItemDatabase._comp(node, "sheet") as GMSheetComponent
        return float(sheet.trackers.get(target.get_slice(".", 1), 0.0))
    var comp := GMItemDatabase._comp(node, target.get_slice(".", 0)) as GMRuntimeComponent
    return float(comp.get(target.get_slice(".", 1))) if comp != null and target.get_slice(".", 1) in comp else 0.0

static func _restore(node: Node, target: String, amount: float) -> void:
    var now := _value(node, target)
    var next := minf(_top(node, target), now + maxf(0.0, amount))
    if is_equal_approx(next, now):
        return
    if target.begins_with("tracker."):
        var sheet := GMItemDatabase._comp(node, "sheet") as GMSheetComponent
        if sheet.trackers.has(target.get_slice(".", 1)):
            sheet.adjust_tracker(target.get_slice(".", 1), next - now)
        return
    var comp := GMItemDatabase._comp(node, target.get_slice(".", 0)) as GMRuntimeComponent
    if comp != null:
        comp.set(target.get_slice(".", 1), next)
        comp.mark_changed()
        if comp is GMHealthComponent:
            (comp as GMHealthComponent).health_changed.emit((comp as GMHealthComponent).current_health, (comp as GMHealthComponent).max_health)

## Hours of rest that restore every per_hour target, up to max_hours (at least 1).
static func hours_to_recover(node: Node) -> int:
    var module := module_for(node)
    if module.is_empty():
        return 0
    var per: Dictionary = module.get("per_hour", {})
    var hours := 1
    for target in per:
        var gain := GMAdvancement.evaluate(str(per[target]), _names(node))
        var missing := _top(node, str(target)) - _value(node, str(target))
        if gain > 0.0 and missing > 0.0 and missing != INF:
            hours = maxi(hours, ceili(missing / gain))
    return mini(hours, int(module.get("max_hours", 24)))

## Rest for whole hours. Returns {ok, detail, hours (rested), interrupted}.
static func rest(node: Node2D, hours: int) -> Dictionary:
    var module := module_for(node)
    if module.is_empty():
        return {"ok": false, "detail": "Resting is off for this character.", "hours": 0}
    hours = clampi(hours, 1, int(module.get("max_hours", 24)))
    var threat := threat_near(node, float(module.get("hostile_radius", 0)))
    if threat != null:
        return {"ok": false, "detail": "You cannot rest with enemies nearby.", "hours": 0}
    var sheet := GMItemDatabase._comp(node, "sheet") as GMSheetComponent
    var clock := node.get_tree().root.get_node_or_null("GMClock")
    var per: Dictionary = module.get("per_hour", {})
    var needs := node.get_tree().root.get_node_or_null("GMNeeds")
    if needs != null:
        needs.update(node)  # needs catch up before the rest (docs/NEEDS.md)
    sheet.emit_event(&"rest_started", {"hours": hours})
    var done := 0
    var interrupted := false
    for h in hours:
        var names := _names(node)
        if GMItemDatabase.rng.randf() * 100.0 < GMAdvancement.evaluate(str(module.get("interrupt", "0")), names):
            interrupted = true
            break
        for target in per:
            _restore(node, str(target), GMAdvancement.evaluate(str(per[target]), names))
        if clock != null:
            clock.advance(60.0)
        if needs != null:
            needs.apply_hours(node, 1.0, "rest")
        done += 1
    var long: Dictionary = module.get("long_rest", {}) if module.get("long_rest") is Dictionary else {}
    var cleared: Array = []
    if done >= int(long.get("hours", 1 << 30)):
        for target in long.get("full", []):
            _restore(node, str(target), INF if _top(node, str(target)) == INF else _top(node, str(target)))
        var fx := GMItemDatabase._comp(node, "effects") as GMEffectsComponent
        if fx != null:
            for e in fx.effects.duplicate():
                if (long.get("clears", []) as Array).has(str(e.get("condition", ""))):
                    fx.remove_effect(str(e.id))
                    cleared.append(str(e.condition))
    sheet.emit_event(&"rest_ended", {"hours": done, "interrupted": interrupted, "cleared": cleared})
    var text := "Rested %d hour%s%s." % [done, "" if done == 1 else "s", ", then something woke you" if interrupted else ""]
    return {"ok": done > 0, "detail": text, "hours": done, "interrupted": interrupted, "cleared": cleared}
