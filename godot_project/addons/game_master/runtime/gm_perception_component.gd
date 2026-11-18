extends "gm_runtime_component.gd"
class_name GMPerceptionComponent

signal target_detected(target: Node)
signal target_lost(target: Node)

var detection_range := 0.0
var detection_interval := 0.0
var target_group := "actors"
var require_line_of_sight := false
var current_targets: Array[Node] = []
var _scan_elapsed := 0.0

func initialize(owner_entity: Node, values: Dictionary) -> void:
    super.initialize(owner_entity, values)
    detection_range = maxf(0.0, float(setting("detection_range")))
    detection_interval = maxf(0.05, float(setting("detection_interval")))
    target_group = str(config.get("target_group", "actors"))
    require_line_of_sight = bool(config.get("require_line_of_sight", false))
    set_physics_process(true)

func scan() -> Array[Node]:
    var found: Array[Node] = []
    if not initialized or not is_instance_valid(entity) or not (entity is Node2D or entity is Node3D):
        return found
    var tree := entity.get_tree()
    if tree == null:
        return found
    for candidate in tree.get_nodes_in_group(target_group):
        if candidate == entity or not is_instance_valid(candidate):
            continue
        var distance := INF
        if entity is Node3D and candidate is Node3D:
            distance = (entity as Node3D).global_position.distance_to((candidate as Node3D).global_position)
        elif entity is Node2D and candidate is Node2D:
            distance = (entity as Node2D).global_position.distance_to((candidate as Node2D).global_position)
        if distance > detection_range:
            continue
        if require_line_of_sight and not _has_line_of_sight(candidate):
            continue
        found.append(candidate)
    for previous in current_targets:
        if is_instance_valid(previous) and not found.has(previous):
            target_lost.emit(previous)
            emit_event(&"target_lost", {"target": str(previous.get_path())})
    for candidate in found:
        if not current_targets.has(candidate):
            target_detected.emit(candidate)
            emit_event(&"target_detected", {"target": str(candidate.get_path())})
    current_targets = found
    return found

func _has_line_of_sight(candidate: Node) -> bool:
    if entity is Node3D and candidate is Node3D:
        var space := (entity as Node3D).get_world_3d().direct_space_state
        var query := PhysicsRayQueryParameters3D.create((entity as Node3D).global_position, (candidate as Node3D).global_position)
        query.exclude = [entity]
        var hit := space.intersect_ray(query)
        return hit.is_empty() or hit.get("collider") == candidate
    if entity is Node2D and candidate is Node2D:
        var space := (entity as Node2D).get_world_2d().direct_space_state
        var query := PhysicsRayQueryParameters2D.create((entity as Node2D).global_position, (candidate as Node2D).global_position)
        query.exclude = [entity]
        var hit := space.intersect_ray(query)
        return hit.is_empty() or hit.get("collider") == candidate
    return false

func _physics_process(delta: float) -> void:
    _scan_elapsed += delta
    if _scan_elapsed >= detection_interval:
        _scan_elapsed = 0.0
        scan()
