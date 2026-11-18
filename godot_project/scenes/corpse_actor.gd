extends Node2D
## What is left of a fallen character: a cairn of stones over its gear. Open it with interact (E).
## A corpse decays inventory.corpse_decay_hours of game time after the death (0: never), with what it still holds.
## Once emptied, it goes inventory.empty_corpse_minutes of game time later (0: at once). Both are checked every
## inventory.corpse_check_seconds; a corpse in an unloaded region is checked when the region loads again.

var _emptied_at := -1.0

func _ready() -> void:
    var timer := Timer.new()
    timer.wait_time = maxf(GMTuning.number("inventory.corpse_check_seconds"), GMTuning.number("tuning.poll_seconds"))
    timer.autostart = true
    timer.timeout.connect(check)
    add_child(timer)
    check.call_deferred()

## Game minutes now, or -1 without a clock.
func _now() -> float:
    var clock := get_node_or_null("/root/GMClock")
    return float(clock.get("minutes")) if clock != null else -1.0

## Remove the corpse when it has decayed or has stood empty long enough. Returns whether it went.
func check() -> bool:
    if is_queued_for_deletion():
        return false
    var now := _now()
    var died: Variant = (get_meta("gm_blueprint_context", {}) as Dictionary).get("died_at")
    var decay := GMTuning.number("inventory.corpse_decay_hours")
    if now >= 0.0 and decay > 0.0 and (died is float or died is int) and now - float(died) >= decay * 60.0:
        return _go("decayed")
    var inv := GMItems._comp(self, "inventory") as GMInventoryComponent
    if inv == null or not inv.items.is_empty():
        _emptied_at = -1.0
        return false
    if _emptied_at < 0.0:
        _emptied_at = now
    if now - _emptied_at >= GMTuning.number("inventory.empty_corpse_minutes"):
        return _go("emptied")
    return false

func _go(why: String) -> bool:
    var events := get_node_or_null("/root/GMEvents")
    if events != null and events.has_method("publish"):
        events.publish(&"corpse.removed", {"id": str(get_meta("gm_save_id", name)), "why": why})
    var world := get_node_or_null("/root/GMWorld")
    if world != null and world.despawn_entity(self):
        return true
    queue_free()
    return true

func _draw() -> void:
    draw_circle(Vector2(0, 4), 16.0, Color(0, 0, 0, 0.25))
    for p in [Vector2(-8, 4), Vector2(7, 5), Vector2(0, -3), Vector2(-3, 8), Vector2(5, -2)]:
        draw_circle(p, 6.0, Color(0.42, 0.40, 0.38))
        draw_arc(p, 6.0, 0.0, TAU, 12, Color(0.25, 0.24, 0.23), 1.0)
    draw_line(Vector2(-10, -10), Vector2(10, 10), Color(0.78, 0.76, 0.70), 2.0)
