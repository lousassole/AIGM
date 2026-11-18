class_name GMAIBehaviorComponent
extends "gm_runtime_component.gd"

signal behavior_changed(previous: String, current: String)

var behavior := "passive"
var perception_range := 0.0
var memory_seconds := 0.0
var behavior_profile := ""
var current_target: Node

func initialize(owner_entity: Node, values: Dictionary) -> void:
    super.initialize(owner_entity, values)
    behavior = str(config.get("behavior", "passive"))
    perception_range = maxf(0.0, float(setting("perception_range")))
    memory_seconds = maxf(0.0, float(setting("memory_seconds")))
    behavior_profile = str(config.get("behavior_profile", ""))

func set_behavior(next_behavior: String) -> void:
    if behavior == next_behavior:
        return
    var previous := behavior
    behavior = next_behavior
    behavior_changed.emit(previous, behavior)
    emit_event(&"behavior_changed", {"from": previous, "to": behavior})

func set_target(target: Node) -> void:
    current_target = target
    emit_event(&"target_changed", {"target": str(target.get_path()) if is_instance_valid(target) else ""})
