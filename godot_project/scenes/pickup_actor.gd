extends Node2D

var bob := 0.0
func _process(delta: float) -> void:
    bob += delta * 3.0
    queue_redraw()

func _draw() -> void:
    var lift := sin(bob) * 3.0
    draw_circle(Vector2(0, 2), 19.0, Color(0.3,1.0,0.55,0.12))
    draw_arc(Vector2.ZERO, 21.0, 0.0, TAU, 32, Color(0.55,1.0,0.68,0.8), 2.0)
    draw_rect(Rect2(-8,-10+lift,16,20), Color(0.18,0.75,0.38))
    draw_rect(Rect2(-4,-15+lift,8,5), Color(0.8,0.86,0.9))
    draw_line(Vector2(0,-6+lift), Vector2(0,6+lift), Color(0.72,1.0,0.78), 2.0)
