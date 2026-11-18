extends "gm_runtime_component.gd"
class_name GMStateMachineComponent

signal state_changed(previous: String, current: String)
var current_state := "idle"
var states: Dictionary = {}
var transitions: Array = []
var current_target: Node
var _bus: GMEventBus
var _movement: GMMovementComponent
var _combat: GMCombatComponent
var _attack_range := 0.0
var _move_speed_scale := 0.0
var _patrol_speed_scale := 0.0
var _patrol_index := 0
## Set by GMAgents while an agent or the GM drives this entity. Transitions still track events;
## movement and attacks pause. Not saved: control is runtime-only.
var suspended := false

func initialize(owner_entity: Node, values: Dictionary) -> void:
    super.initialize(owner_entity, values)
    current_state = str(config.get("initial_state", "idle"))
    states = config.get("states", {}).duplicate(true)
    transitions = config.get("transitions", []).duplicate(true)
    _attack_range = maxf(1.0, float(setting("attack_range")))
    _move_speed_scale = maxf(0.0, float(setting("move_speed_scale")))
    _patrol_speed_scale = maxf(0.0, float(setting("patrol_speed_scale")))
    _bus = get_node_or_null("/root/GMEvents") as GMEventBus
    if _bus != null:
        _bus.event_published.connect(_on_event)
    var runtime := _get_runtime(entity)
    if runtime != null:
        _movement = runtime.get_component_by_type("movement") as GMMovementComponent
        _combat = runtime.get_component_by_type("combat") as GMCombatComponent
    set_physics_process(true)
    _run_state_action()

## Point the patrol at new places (schedules use this). home becomes the first point; patrol resumes from it.
func set_patrol(points: Array, enter_patrol := true) -> void:
    if points.is_empty():
        return
    var plain: Array = points.map(func(p: Variant) -> Array: return [p.x, p.y] if p is Vector2 else p)
    config["patrol_points"] = plain
    config["home_position"] = plain[0]
    _patrol_index = 0
    mark_changed()
    if enter_patrol and current_state != "patrol" and states.has("patrol"):
        transition_to("patrol")

func transition_to(next_state: String) -> bool:
    if not states.has(next_state) or next_state == current_state:
        return false
    var previous := current_state
    current_state = next_state
    mark_changed()
    state_changed.emit(previous, current_state)
    emit_event(&"ai_state_changed", {"previous": previous, "current": current_state})
    _run_state_action()
    return true

func _on_event(event_name: StringName, payload: Dictionary) -> void:
    if payload.has("entity_path") and str(payload.get("entity_path", "")) != str(entity.get_path()):
        return
    if payload.has("target"):
        var target_path := str(payload.get("target", ""))
        if not target_path.is_empty() and is_instance_valid(entity):
            current_target = entity.get_tree().root.get_node_or_null(NodePath(target_path))
    for rule in transitions:
        if not rule is Dictionary or str(rule.get("from", current_state)) != current_state:
            continue
        if str(rule.get("event", "")) != String(event_name):
            continue
        var filter: Dictionary = rule.get("filter", {})
        var matches := true
        for key in filter:
            if payload.get(key) != filter[key]:
                matches = false
                break
        if matches and transition_to(str(rule.get("to", ""))):
            break

func _physics_process(delta: float) -> void:
    if not initialized or not is_instance_valid(entity) or suspended:
        return
    if current_state == "patrol" and _movement != null:
        var patrol_points: Array = config.get("patrol_points", [])
        if not patrol_points.is_empty() and entity is Node2D:
            var point_value: Variant = patrol_points[_patrol_index % patrol_points.size()]
            var point := Vector2.ZERO
            if point_value is Vector2:
                point = point_value
            elif point_value is Array and point_value.size() >= 2:
                point = Vector2(float(point_value[0]), float(point_value[1]))
            var patrol_delta := point - (entity as Node2D).global_position
            if patrol_delta.length() < float(setting("arrive_tolerance")):
                _patrol_index = (_patrol_index + 1) % patrol_points.size()
            else:
                _walk_toward(point, patrol_delta, delta * _patrol_speed_scale)
    elif current_state == "pursue" and is_instance_valid(current_target):
        var distance := INF
        var direction := Vector2.ZERO
        if entity is Node2D and current_target is Node2D:
            direction = (current_target as Node2D).global_position - (entity as Node2D).global_position
            distance = direction.length()
        elif entity is Node3D and current_target is Node3D:
            var direction3 := (current_target as Node3D).global_position - (entity as Node3D).global_position
            distance = direction3.length()
            direction = Vector2(direction3.x, direction3.z)
        if distance <= _attack_range:
            transition_to("attack")
        elif _movement != null:
            if current_target is Node2D:
                _walk_toward((current_target as Node2D).global_position, direction, delta * _move_speed_scale)
            else:
                _movement.move_direction(Vector3(direction.x, direction.y, 0.0), delta * _move_speed_scale)
    elif current_state == "attack" and is_instance_valid(current_target):
        if _combat != null and _combat.attack(current_target):
            transition_to("pursue")
    elif current_state == "return" and _movement != null:
        var home_value: Variant = config.get("home_position", Vector2.ZERO)
        var home := Vector2.ZERO
        if home_value is Vector2:
            home = home_value
        elif home_value is Array and home_value.size() >= 2:
            home = Vector2(float(home_value[0]), float(home_value[1]))
        if entity is Node2D:
            var delta_home := home - (entity as Node2D).global_position
            if delta_home.length() < float(setting("arrive_tolerance")):
                transition_to("patrol")
            else:
                _walk_toward(home, delta_home, delta)

## Walk toward a point. With GMAgents present the AI follows a path around walls and opens doors on
## the way; a point it cannot reach makes it stand still rather than walk through a wall.
func _walk_toward(point: Vector2, straight: Vector2, step: float) -> void:
    var direction := straight
    var agents := get_node_or_null("/root/GMAgents")
    if agents != null and entity is Node2D and agents.has_method("ai_direction"):
        direction = agents.ai_direction(entity as Node2D, point)
    if direction.length() > 0.01:
        _movement.move_direction(Vector3(direction.x, direction.y, 0.0), step)

func _run_state_action() -> void:
    var state_config: Dictionary = states.get(current_state, {})
    var action: Dictionary = state_config.get("action", {})
    if action.is_empty():
        return
    var runtime := _get_runtime(entity)
    if runtime == null:
        return
    var target: Node = current_target if is_instance_valid(current_target) else null
    match str(action.get("type", "")):
        "stop_navigation":
            var nav := runtime.get_component_by_type("navigation") as GMNavigationComponent
            if nav != null:
                nav.stop()
        "attack_target":
            var combat := runtime.get_component_by_type("combat") as GMCombatComponent
            if combat != null and is_instance_valid(target):
                if combat.attack(target):
                    call_deferred("transition_to", str(state_config.get("then", "pursue")))
        "interact_target":
            var interaction := runtime.get_component_by_type("interaction") as GMInteractionComponent
            if interaction != null and is_instance_valid(target):
                interaction.interact(target)

func _get_runtime(node: Node) -> GMEntityRuntime:
    if not is_instance_valid(node):
        return null
    for child in node.get_children():
        if child is GMEntityRuntime:
            return child as GMEntityRuntime
    return null

func shutdown() -> void:
    if _bus != null and _bus.event_published.is_connected(_on_event):
        _bus.event_published.disconnect(_on_event)
    _bus = null
    _movement = null
    _combat = null
    super.shutdown()

func capture_state() -> Dictionary:
    return {"current_state": current_state}

func restore_state(state: Dictionary) -> void:
    var restored := str(state.get("current_state", current_state))
    if states.has(restored):
        current_state = restored
        mark_changed()
        _run_state_action()
