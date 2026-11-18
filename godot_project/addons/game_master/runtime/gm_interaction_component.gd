class_name GMInteractionComponent
extends "gm_runtime_component.gd"

signal interaction_requested(actor: Node, interaction_id: String)

var prompt := "Interact"
var interaction_range := 0.0
var requires_line_of_sight := true
var interaction_id := ""

func initialize(owner_entity: Node, values: Dictionary) -> void:
    super.initialize(owner_entity, values)
    prompt = str(config.get("prompt", "Interact"))
    interaction_range = maxf(0.0, float(setting("range")))
    requires_line_of_sight = bool(config.get("requires_line_of_sight", true))
    interaction_id = str(config.get("interaction_id", ""))

func interact(actor: Node) -> bool:
    if not initialized or not is_instance_valid(actor):
        return false
    var distance := INF
    if entity is Node3D and actor is Node3D:
        distance = (entity as Node3D).global_position.distance_to((actor as Node3D).global_position)
    elif entity is Node2D and actor is Node2D:
        distance = (entity as Node2D).global_position.distance_to((actor as Node2D).global_position)
    if distance > interaction_range:
        return false
    if requires_line_of_sight and not _has_line_of_sight(actor):
        return false
    interaction_requested.emit(actor, interaction_id)
    emit_event(&"interacted", {"actor": actor.get_path(), "interaction_id": interaction_id})
    return true

func _has_line_of_sight(actor: Node) -> bool:
    if entity is Node3D and actor is Node3D:
        var space := (entity as Node3D).get_world_3d().direct_space_state
        var query := PhysicsRayQueryParameters3D.create((entity as Node3D).global_position, (actor as Node3D).global_position)
        query.exclude = [entity]
        var hit := space.intersect_ray(query)
        return hit.is_empty() or hit.get("collider") == actor
    if entity is Node2D and actor is Node2D:
        var space := (entity as Node2D).get_world_2d().direct_space_state
        var query := PhysicsRayQueryParameters2D.create((entity as Node2D).global_position, (actor as Node2D).global_position)
        query.exclude = [entity]
        var hit := space.intersect_ray(query)
        return hit.is_empty() or hit.get("collider") == actor
    return not requires_line_of_sight
