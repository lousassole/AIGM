extends "gm_runtime_component.gd"
class_name GMQuestComponent

signal objective_updated(objective_id: String, current: int, target: int)
signal objective_completed(objective_id: String)
signal quest_completed

var objectives: Dictionary = {}
var completed := false
var _bus: GMEventBus

func initialize(owner_entity: Node, values: Dictionary) -> void:
    super.initialize(owner_entity, values)
    for item in config.get("objectives", []):
        if item is Dictionary:
            var oid := str(item.get("id", ""))
            if not oid.is_empty():
                objectives[oid] = {"event": str(item.get("event", "")), "target": maxi(1, int(item.get("target", 1))), "current": 0, "completed": false, "filter": item.get("filter", {})}
    _bus = get_node_or_null("/root/GMEvents") as GMEventBus
    if _bus != null:
        _bus.event_published.connect(_on_event)

func _on_event(event_name: StringName, payload: Dictionary) -> void:
    if completed:
        return
    for oid in objectives:
        var obj: Dictionary = objectives[oid]
        if obj.completed or obj.event != String(event_name):
            continue
        var matches := true
        for key in obj.filter:
            if payload.get(key) != obj.filter[key]:
                matches = false
                break
        if not matches:
            continue
        obj.current = mini(obj.target, int(obj.current) + 1)
        mark_changed()
        objective_updated.emit(oid, obj.current, obj.target)
        emit_event(&"objective_updated", {"objective_id": oid, "current": obj.current, "target": obj.target})
        if obj.current >= obj.target:
            obj.completed = true
            objective_completed.emit(oid)
            emit_event(&"objective_completed", {"objective_id": oid})
    _check_complete()

func _check_complete() -> void:
    if not objectives.is_empty() and not completed:
        for obj in objectives.values():
            if not obj.completed:
                return
        completed = true
        mark_changed()
        quest_completed.emit()
        emit_event(&"quest_completed", {})

func get_progress() -> Dictionary:
    return objectives.duplicate(true)

func shutdown() -> void:
    if _bus != null and _bus.event_published.is_connected(_on_event):
        _bus.event_published.disconnect(_on_event)
    _bus = null
    super.shutdown()

func capture_state() -> Dictionary:
    return {"objectives": objectives.duplicate(true), "completed": completed}

func restore_state(state: Dictionary) -> void:
    var restored_objectives: Dictionary = state.get("objectives", objectives)
    objectives = restored_objectives.duplicate(true)
    completed = bool(state.get("completed", completed))
    mark_changed()
