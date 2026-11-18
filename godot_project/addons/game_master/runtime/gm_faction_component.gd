extends "gm_runtime_component.gd"
class_name GMFactionComponent

var faction_id := "neutral"
var relationships: Dictionary = {}

func initialize(owner_entity: Node, values: Dictionary) -> void:
    super.initialize(owner_entity, values)
    faction_id = str(config.get("faction_id", "neutral"))
    relationships = config.get("relationships", {}).duplicate(true)

func relation_to(other: Node) -> String:
    if not is_instance_valid(other):
        return "unknown"
    var runtime: GMEntityRuntime = null
    for child in other.get_children():
        if child is GMEntityRuntime:
            runtime = child
            break
    if runtime == null:
        return "neutral"
    var other_faction := runtime.get_component_by_type("faction") as GMFactionComponent
    if other_faction == null:
        return "neutral"
    if other_faction.faction_id == faction_id:
        return "friendly"
    return str(relationships.get(other_faction.faction_id, "neutral"))

func is_hostile_to(other: Node) -> bool:
    return relation_to(other) == "hostile"

func capture_state() -> Dictionary:
    return {"faction_id": faction_id}

func restore_state(state: Dictionary) -> void:
    faction_id = str(state.get("faction_id", faction_id))
    mark_changed()
