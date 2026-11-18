extends "gm_runtime_component.gd"
class_name GMNavigationComponent

signal destination_reached
signal navigation_failed(reason: String)

var target_position := Vector3.ZERO
var active := false
var navigation_agent: Node
var speed := 0.0
var stop_distance := 0.0

func initialize(owner_entity: Node, values: Dictionary) -> void:
    super.initialize(owner_entity, values)
    speed = maxf(0.0, float(setting("speed")))
    stop_distance = maxf(0.0, float(setting("stop_distance")))
    navigation_agent = entity.get_node_or_null(str(config.get("agent_path", "NavigationAgent3D")))
    if navigation_agent == null:
        navigation_agent = entity.get_node_or_null("NavigationAgent2D")
    if navigation_agent == null:
        emit_event(&"navigation_unavailable", {"reason": "NavigationAgent2D/3D node not found"})
        return
    if navigation_agent is NavigationAgent3D:
        (navigation_agent as NavigationAgent3D).target_desired_distance = stop_distance
    elif navigation_agent is NavigationAgent2D:
        (navigation_agent as NavigationAgent2D).target_desired_distance = stop_distance
    set_physics_process(true)

func set_destination(position: Variant) -> bool:
    if not initialized or navigation_agent == null:
        return false
    if navigation_agent is NavigationAgent3D and position is Vector3:
        (navigation_agent as NavigationAgent3D).target_position = position
    elif navigation_agent is NavigationAgent2D and position is Vector2:
        (navigation_agent as NavigationAgent2D).target_position = position
    else:
        return false
    active = true
    emit_event(&"navigation_started", {"destination": str(position)})
    return true

func stop() -> void:
    active = false

func _physics_process(_delta: float) -> void:
    if not active or not is_instance_valid(navigation_agent) or not is_instance_valid(entity):
        return
    if navigation_agent.is_navigation_finished():
        active = false
        destination_reached.emit()
        emit_event(&"destination_reached", {})
        return
    var next_position: Variant = navigation_agent.get_next_path_position()
    if entity is CharacterBody3D and next_position is Vector3:
        var body := entity as CharacterBody3D
        var direction: Vector3 = (next_position - body.global_position).normalized()
        body.velocity.x = direction.x * speed
        body.velocity.z = direction.z * speed
        body.move_and_slide()
    elif entity is CharacterBody2D and next_position is Vector2:
        var body := entity as CharacterBody2D
        var direction: Vector2 = (next_position - body.global_position).normalized()
        body.velocity = direction * speed
        body.move_and_slide()
    elif entity is Node3D and next_position is Vector3:
        (entity as Node3D).global_position = (entity as Node3D).global_position.move_toward(next_position, speed * get_physics_process_delta_time())
    elif entity is Node2D and next_position is Vector2:
        (entity as Node2D).global_position = (entity as Node2D).global_position.move_toward(next_position, speed * get_physics_process_delta_time())
