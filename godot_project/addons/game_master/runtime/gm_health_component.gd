extends "gm_runtime_component.gd"
class_name GMHealthComponent

signal health_changed(current: float, maximum: float)
signal died

var max_health := 0.0
var current_health := 1.0
var armor := 0.0
var death_threshold := 0.0

func initialize(owner_entity: Node, values: Dictionary) -> void:
    super.initialize(owner_entity, values)
    max_health = maxf(0.001, float(setting("max_health")))
    current_health = clampf(float(config.get("current_health", max_health)), 0.0, max_health)
    armor = maxf(0.0, float(setting("armor")))
    death_threshold = maxf(0.0, float(setting("death_threshold")))

func apply_damage(amount: float, damage_type: StringName = &"physical") -> float:
    if not initialized or amount <= 0.0 or current_health <= death_threshold:
        return 0.0
    amount = GMItems.absorb(entity, amount, damage_type)  # worn pieces where the blow lands (hit locations)
    var applied := maxf(0.0, amount - armor)
    current_health = maxf(0.0, current_health - applied)
    mark_changed()
    health_changed.emit(current_health, max_health)
    emit_event(&"damaged", {"amount": applied, "damage_type": String(damage_type), "health": current_health})
    if current_health <= death_threshold:
        died.emit()
        emit_event(&"died", {})
    return applied

func heal(amount: float) -> float:
    if not initialized or amount <= 0.0 or current_health <= death_threshold:
        return 0.0
    var before := current_health
    current_health = minf(max_health, current_health + amount)
    mark_changed()
    var restored := current_health - before
    if restored > 0.0:
        health_changed.emit(current_health, max_health)
        emit_event(&"healed", {"amount": restored, "health": current_health})
    return restored

func capture_state() -> Dictionary:
    return {"current_health": current_health}

func restore_state(state: Dictionary) -> void:
    current_health = clampf(float(state.get("current_health", current_health)), 0.0, max_health)
    mark_changed()
    health_changed.emit(current_health, max_health)
