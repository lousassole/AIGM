extends "gm_runtime_component.gd"
class_name GMHurtboxComponent

signal hurt(amount: float, source: Node)
var area: Area2D
var area3d: Area3D
var health: GMHealthComponent
var invulnerable := false

func initialize(owner_entity: Node, values: Dictionary) -> void:
    super.initialize(owner_entity, values)
    invulnerable = bool(config.get("invulnerable", false))
    var runtime := _get_runtime(entity)
    if runtime != null:
        health = runtime.get_component_by_type("health") as GMHealthComponent
    var path := NodePath(str(config.get("area_path", "HurtboxArea")))
    area = entity.get_node_or_null(path) as Area2D
    area3d = entity.get_node_or_null(path) as Area3D
    if area == null and area3d == null:
        push_warning("GMHurtboxComponent: configured Area2D/Area3D not found: %s" % path)

func receive_damage(amount: float, source: Node = null, damage_type: StringName = &"physical") -> float:
    if invulnerable or health == null:
        return 0.0
    var applied := health.apply_damage(amount, damage_type)
    if applied > 0.0:
        hurt.emit(applied, source)
        emit_event(&"hurt", {"amount": applied, "source": str(source.get_path()) if is_instance_valid(source) else ""})
    return applied

func _get_runtime(node: Node) -> GMEntityRuntime:
    for child in node.get_children():
        if child is GMEntityRuntime:
            return child
    return null
