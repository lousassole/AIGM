extends Node2D

var facing := Vector2.RIGHT
var swing_time := 0.0
var hurt_time := 0.0

func _process(delta: float) -> void:
    swing_time = maxf(0.0, swing_time - delta)
    hurt_time = maxf(0.0, hurt_time - delta)
    var body := get_parent()
    if body is Node2D and body is CharacterBody2D:
        var velocity := (body as CharacterBody2D).velocity
        if velocity.length() > 8.0:
            facing = velocity.normalized()
    queue_redraw()

func play_swing() -> void:
    swing_time = 0.24

func play_hurt() -> void:
    hurt_time = 0.22
    var avatar := get_parent().get_node_or_null("Avatar") if get_parent() != null else null
    if avatar != null:
        avatar.play_hurt()

func _draw() -> void:
    # With an Avatar on the player (a character from the creator), only the weapon is drawn here.
    if not (get_parent() != null and get_parent().has_meta("gm_avatar_active")):
        var tint := Color(0.95, 0.35, 0.28) if hurt_time > 0.0 else Color(0.22, 0.55, 0.78)
        draw_circle(Vector2(0, 10), 10.0, Color(0, 0, 0, 0.28))
        draw_colored_polygon(PackedVector2Array([Vector2(-11,-4), Vector2(-8,12), Vector2(0,17), Vector2(9,10), Vector2(11,-5), Vector2(0,-12)]), tint)
        draw_circle(Vector2(0,-12), 8.5, Color(0.88,0.69,0.52))
        draw_arc(Vector2(0,-14), 8.5, PI, TAU, 20, Color(0.18,0.14,0.12), 4.0)
        draw_line(Vector2(-5,1), Vector2(-9,12), Color(0.13,0.16,0.2), 4.0)
        draw_line(Vector2(5,1), Vector2(9,12), Color(0.13,0.16,0.2), 4.0)
    var hand := facing * 8.0 + Vector2(0,-1)
    var tip := hand + facing.rotated(-0.35) * 26.0
    draw_line(hand, tip, Color(0.78,0.82,0.86), 3.0)
    draw_line(hand + Vector2(-2, -2), hand + Vector2(2, 2), Color(0.5,0.31,0.17), 3.0)
    if swing_time > 0.0:
        var angle := facing.angle()
        draw_arc(facing * 8.0, 33.0, angle - 0.95, angle + 0.95, 24, Color(0.85,0.93,1.0,0.9), 4.0)
