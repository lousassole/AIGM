extends Node2D

func _ready() -> void:
    add_to_group("actors")

func _draw() -> void:
    if has_meta("gm_avatar_active"):
        return  # an Avatar child draws the character
    draw_circle(Vector2(0, 10), 11.0, Color(0,0,0,0.3))
    draw_colored_polygon(PackedVector2Array([Vector2(-12,-5),Vector2(-10,12),Vector2(0,17),Vector2(10,12),Vector2(12,-5),Vector2(0,-12)]), Color(0.55,0.22,0.16))
    draw_circle(Vector2(0,-12), 8.5, Color(0.72,0.54,0.4))
    draw_arc(Vector2(0,-13), 9.0, PI, TAU, 20, Color(0.22,0.17,0.14), 4.0)
    draw_rect(Rect2(-12,-19,24,5), Color(0.3,0.32,0.34))
    draw_line(Vector2(9,-2), Vector2(21,17), Color(0.62,0.65,0.68), 3.0)
    draw_line(Vector2(7,0), Vector2(12,4), Color(0.35,0.2,0.12), 4.0)
