extends GMRuntimeComponent
class_name GMAutoCombat

signal target_locked(target: Node2D)

@export var scan_range: float = 200.0
@export var fire_rate: float = 1.2 
var _cooldown: float = 0.0

func _process(delta: float) -> void:
    _cooldown += delta
    if _cooldown >= (1.0 / fire_rate):
        var target = _scan_for_threats()
        if target:
            _fire_weapon(target)
            _cooldown = 0.0

func _scan_for_threats() -> Node2D:
    var node = get_parent()
    if not (node is Node2D): return null
    
    var targets = get_tree().get_nodes_in_group("threats")
    var nearest: Node2D = null
    var min_dist := scan_range
    
    for t in targets:
        if t is Node2D:
            var dist = node.global_position.distance_to(t.global_position)
            if dist < min_dist:
                min_dist = dist
                nearest = t
    return nearest

func _fire_weapon(target: Node2D) -> void:
    target_locked.emit(target)
