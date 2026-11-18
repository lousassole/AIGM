class_name GMTriggerComponent
extends "gm_runtime_component.gd"

signal triggered(event_id: String, activator: Node)

var event_id := ""
var activation := "enter"
var once := false
var conditions: Array = []
var _fired := false

func initialize(owner_entity: Node, values: Dictionary) -> void:
    super.initialize(owner_entity, values)
    event_id = str(config.get("event_id", ""))
    activation = str(config.get("activation", "enter"))
    once = bool(config.get("once", false))
    conditions = (config.get("conditions", []) as Array).duplicate(true)

func activate(activator: Node = null, activation_kind: String = "signal") -> bool:
    if not initialized or event_id.is_empty() or (once and _fired) or activation_kind != activation:
        return false
    _fired = true
    triggered.emit(event_id, activator)
    emit_event(&"triggered", {"event_id": event_id, "activation": activation})
    return true
