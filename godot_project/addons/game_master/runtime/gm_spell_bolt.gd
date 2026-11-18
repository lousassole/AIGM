extends Node2D
## A spell on its way (delivery "target", docs/MAGIC.md): flies straight until it strikes something with health
## (not its caster) or reaches its range, then lands through GMMagic.impact.

var caster_ref: WeakRef
var spell: Dictionary = {}
var direction := Vector2.RIGHT
var speed := 0.0
var travel_left := 0.0
var color := Color.WHITE

func launch(from_caster: Node, the_spell: Dictionary, dir: Vector2, bolt_speed: float, bolt_range: float, tint: Color) -> void:
    caster_ref = weakref(from_caster)
    spell = the_spell
    direction = dir
    speed = bolt_speed
    travel_left = bolt_range
    color = tint
    rotation = dir.angle()

func _physics_process(delta: float) -> void:
    var caster: Node = caster_ref.get_ref() if caster_ref != null else null
    if caster == null:
        queue_free()
        return
    var step := minf(speed * delta, travel_left)
    global_position += direction * step
    travel_left -= step
    var radius := GMTuning.number("magic.bolt_radius")
    for n in GMMagic._bodies(caster):
        if n != caster and (n as Node2D).global_position.distance_to(global_position) <= radius:
            GMMagic.impact(caster, spell, global_position, n)
            queue_free()
            return
    if travel_left <= 0.0:
        GMMagic.impact(caster, spell, global_position, null)
        queue_free()
    queue_redraw()

func _draw() -> void:
    var r := GMTuning.number("magic.bolt_radius")
    draw_circle(Vector2.ZERO, r, Color(color, 0.35))
    draw_circle(Vector2.ZERO, r * 0.5, color)
