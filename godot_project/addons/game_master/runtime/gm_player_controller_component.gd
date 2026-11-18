extends "gm_runtime_component.gd"
class_name GMPlayerControllerComponent

var movement_component: GMMovementComponent
var input_prefix := "move"
var jump_action := "jump"
var enabled := true

func initialize(owner_entity: Node, values: Dictionary) -> void:
    super.initialize(owner_entity, values)
    input_prefix = str(config.get("input_prefix", "move"))
    jump_action = str(config.get("jump_action", "jump"))
    enabled = bool(config.get("enabled", true))
    _resolve_movement_component()
    set_process(true)

func _physics_process(_delta: float) -> void:
    if not initialized or not enabled:
        return
    if movement_component == null:
        _resolve_movement_component()
    if movement_component == null:
        return
    var right_action := input_prefix + "_right"
    var left_action := input_prefix + "_left"
    var down_action := input_prefix + "_down"
    var up_action := input_prefix + "_up"
    var x := (Input.get_action_strength(right_action) if InputMap.has_action(right_action) else 0.0) - (Input.get_action_strength(left_action) if InputMap.has_action(left_action) else 0.0)
    var y := (Input.get_action_strength(down_action) if InputMap.has_action(down_action) else 0.0) - (Input.get_action_strength(up_action) if InputMap.has_action(up_action) else 0.0)
    var direction := Vector3(x, y, 0.0) if entity is Node2D else Vector3(x, 0.0, y)
    movement_component.move_direction(direction, get_physics_process_delta_time())
    if InputMap.has_action(jump_action) and Input.is_action_just_pressed(jump_action):
        movement_component.jump()

func _resolve_movement_component() -> void:
    var runtime := entity.get_node_or_null("RuntimeComponents") as GMEntityRuntime
    if runtime != null:
        movement_component = runtime.get_component_by_type("movement") as GMMovementComponent
