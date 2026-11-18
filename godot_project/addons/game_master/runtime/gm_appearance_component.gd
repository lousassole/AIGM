extends "gm_runtime_component.gd"
class_name GMAppearanceComponent
## How an entity looks: a look from the appearance pool, drawn by a GMAvatar child named "Avatar".
## Scenes that draw their own body check the entity's `gm_avatar_active` meta and leave the body to
## the avatar. A look that no longer validates (a part lost its approval) falls back to the default look.

signal appearance_changed(spec: Dictionary)

var spec: Dictionary = {}
var avatar: GMAvatar

func initialize(owner_entity: Node, values: Dictionary) -> void:
    super.initialize(owner_entity, values)
    _show(config.get("spec", {}) if config.get("spec", {}) is Dictionary else {})

func _show(wanted: Dictionary) -> void:
    var pool := get_node_or_null("/root/GMAppearance")
    if pool == null or pool.catalog.is_empty():
        return
    spec = pool.normalize(wanted) if pool.validate(wanted).is_empty() else pool.default_spec()
    if not is_instance_valid(avatar) and is_instance_valid(entity):
        avatar = entity.get_node_or_null("Avatar") as GMAvatar
        if avatar == null:
            avatar = GMAvatar.new()
            avatar.name = "Avatar"
            entity.add_child(avatar)
            entity.move_child(avatar, 0)
        entity.set_meta("gm_avatar_active", true)
        if entity is CanvasItem:
            (entity as CanvasItem).queue_redraw()
    if is_instance_valid(avatar):
        avatar.set_spec(spec)

## Change the look (new clothes, a haircut, a scar). Returns false and keeps the old look when it is not valid.
func set_spec(new_spec: Dictionary) -> bool:
    var pool := get_node_or_null("/root/GMAppearance")
    if pool == null or not pool.validate(new_spec).is_empty():
        return false
    _show(new_spec)
    mark_changed()
    appearance_changed.emit(spec)
    emit_event(&"appearance_changed", {})
    return true

func capture_state() -> Dictionary:
    return {"spec": spec.duplicate(true)}

func restore_state(state: Dictionary) -> void:
    if state.get("spec") is Dictionary:
        _show(state.spec)
    mark_changed()
