extends "gm_runtime_component.gd"
class_name GMHitboxComponent

signal hit(target: Node, damage: float)
var area: Area2D
var area3d: Area3D
var damage := 0.0
var damage_type := "physical"
var faction_filter := true
var _hit_targets: Array[Node] = []

func initialize(owner_entity: Node, values: Dictionary) -> void:
    super.initialize(owner_entity, values)
    damage = maxf(0.0, float(setting("damage")))
    damage_type = str(config.get("damage_type", "physical"))
    faction_filter = bool(config.get("faction_filter", true))
    var path := NodePath(str(config.get("area_path", "HitboxArea")))
    area = entity.get_node_or_null(path) as Area2D
    area3d = entity.get_node_or_null(path) as Area3D
    if area != null:
        area.area_entered.connect(_on_area_entered)
        area.body_entered.connect(_on_body_entered)
    elif area3d != null:
        area3d.area_entered.connect(_on_area_entered)
        area3d.body_entered.connect(_on_body_entered)
    else:
        push_warning("GMHitboxComponent: configured Area2D/Area3D not found: %s" % path)

func _on_area_entered(other: Node) -> void:
    _try_hit(_find_entity(other))

func _on_body_entered(other: Node) -> void:
    _try_hit(_find_entity(other))

func _find_entity(node: Node) -> Node:
    var current := node
    while current != null:
        for child in current.get_children():
            if child is GMEntityRuntime:
                return current
        current = current.get_parent()
    return node

func _try_hit(target: Node) -> void:
    if not is_instance_valid(target) or target == entity or _hit_targets.has(target):
        return
    if faction_filter:
        var faction := _get_faction()
        if faction != null and faction.relation_to(target) != "hostile":
            return
    var runtime := _get_runtime(target)
    if runtime == null:
        return
    var hurtbox := runtime.get_component_by_type("hurtbox") as GMHurtboxComponent
    if hurtbox != null:
        if hurtbox.receive_damage(damage, entity, StringName(damage_type)) <= 0.0:
            return
    else:
        var health := runtime.get_component_by_type("health") as GMHealthComponent
        if health == null or health.apply_damage(damage, StringName(damage_type)) <= 0.0:
            return
    _hit_targets.append(target)
    hit.emit(target, damage)
    emit_event(&"hit_confirmed", {"target": str(target.get_path()), "damage": damage, "damage_type": damage_type})

func reset_hits() -> void:
    _hit_targets.clear()

func _get_faction() -> GMFactionComponent:
    var runtime := _get_runtime(entity)
    return runtime.get_component_by_type("faction") as GMFactionComponent if runtime != null else null

func _get_runtime(node: Node) -> GMEntityRuntime:
    if not is_instance_valid(node):
        return null
    for child in node.get_children():
        if child is GMEntityRuntime:
            return child
    return null
