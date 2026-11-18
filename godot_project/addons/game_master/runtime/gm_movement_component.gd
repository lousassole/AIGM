extends "gm_runtime_component.gd"
class_name GMMovementComponent

var mode := "ground"
var speed := 0.0
var acceleration := 0.0
var can_jump := false
var jump_velocity := 0.0
## Node2D entities have no physics body. They move by shape casts against the world layer (region walls,
## water, closed doors), sliding along what they hit. collision_radius 0 turns this off.
const WORLD_LAYER := 16
var collision_radius := 0.0
var _shape: CircleShape2D

func initialize(owner_entity: Node, values: Dictionary) -> void:
    super.initialize(owner_entity, values)
    mode = str(config.get("mode", "ground"))
    speed = maxf(0.0, float(setting("speed")))
    acceleration = maxf(0.0, float(setting("acceleration")))
    can_jump = bool(config.get("can_jump", false))
    jump_velocity = maxf(0.0, float(setting("jump_velocity")))
    collision_radius = maxf(0.0, float(setting("collision_radius")))

func move_direction(direction: Vector3, delta: float) -> void:
    if not initialized or mode == "static":
        return
    if entity is CharacterBody3D:
        var body := entity as CharacterBody3D
        var desired := direction.normalized() * speed
        body.velocity.x = move_toward(body.velocity.x, desired.x, acceleration * delta)
        body.velocity.z = move_toward(body.velocity.z, desired.z, acceleration * delta)
        body.move_and_slide()
    elif entity is CharacterBody2D:
        var body2d := entity as CharacterBody2D
        var desired2d := Vector2(direction.x, direction.y).normalized() * speed
        body2d.velocity = body2d.velocity.move_toward(desired2d, acceleration * delta)
        body2d.move_and_slide()
    elif entity is Node3D:
        (entity as Node3D).global_position += direction.normalized() * speed * delta
    elif entity is Node2D:
        var node := entity as Node2D
        node.global_position += _clear_motion(node, Vector2(direction.x, direction.y).normalized() * speed * delta)

## The part of a 2D step the world allows: the whole step, or a slide along the wall it meets.
func _clear_motion(node: Node2D, step: Vector2) -> Vector2:
    if collision_radius <= 0.0 or step == Vector2.ZERO or not node.is_inside_tree():
        return step
    var space := node.get_world_2d().direct_space_state
    if _shape == null:
        _shape = CircleShape2D.new()
        _shape.radius = collision_radius
    var query := PhysicsShapeQueryParameters2D.new()
    query.shape = _shape
    query.collision_mask = WORLD_LAYER
    query.transform = Transform2D(0.0, node.global_position)
    var best := Vector2.ZERO
    for motion in [step, Vector2(step.x, 0.0), Vector2(0.0, step.y)]:
        if motion == Vector2.ZERO:
            continue
        query.motion = motion
        var allowed: Vector2 = motion * float(space.cast_motion(query)[0])
        if allowed.length() > best.length():
            best = allowed
        if allowed.is_equal_approx(step):
            break
    return best

func jump() -> bool:
    if not initialized or not can_jump:
        return false
    if entity is CharacterBody3D:
        (entity as CharacterBody3D).velocity.y = jump_velocity
        return true
    if entity is CharacterBody2D:
        (entity as CharacterBody2D).velocity.y = -jump_velocity
        return true
    return false
