extends GMRuntimeComponent
class_name GMHubMovement

@export var walk_speed: float = 300.0
var input_dir := Vector2.ZERO

func _process(delta: float) -> void:
    var node = get_parent()
    if not (node is Node2D): return
    
    if not input_dir.is_zero_approx():
        node.global_position += input_dir.normalized() * walk_speed * delta

func set_input(dir: Vector2) -> void:
    input_dir = dir
