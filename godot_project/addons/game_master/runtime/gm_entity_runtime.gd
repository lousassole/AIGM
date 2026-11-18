extends Node
class_name GMEntityRuntime

signal component_event(component_id: String, event_name: StringName, payload: Dictionary)
signal runtime_ready

const ADAPTERS := {
    "health": preload("gm_health_component.gd"),
    "movement": preload("gm_movement_component.gd"),
    "inventory": preload("gm_inventory_component.gd"),
    "combat": preload("gm_combat_component.gd"),
    "interaction": preload("gm_interaction_component.gd"),
    "ai_behavior": preload("gm_ai_behavior_component.gd"),
    "dialogue": preload("gm_dialogue_component.gd"),
    "trigger": preload("gm_trigger_component.gd"),
    "navigation": preload("gm_navigation_component.gd"),
    "perception": preload("gm_perception_component.gd"),
    "player_controller": preload("gm_player_controller_component.gd"),
    "faction": preload("gm_faction_component.gd"),
    "hitbox": preload("gm_hitbox_component.gd"),
    "hurtbox": preload("gm_hurtbox_component.gd"),
    "quest": preload("gm_quest_component.gd"),
    "state_machine": preload("gm_state_machine_component.gd"),
    "sheet": preload("gm_sheet_component.gd"),
    "effects": preload("gm_effects_component.gd"),
    "appearance": preload("gm_appearance_component.gd")
}

var components: Dictionary = {}

func configure_from_entity(entity_definition: Dictionary) -> Array[String]:
    var errors: Array[String] = []
    clear_components()
    var definitions: Array = entity_definition.get("components", [])
    for definition in definitions:
        if not definition is Dictionary:
            errors.append("Component definition must be an object")
            continue
        var component_type := str(definition.get("type", ""))
        var component_id := str(definition.get("component_id", component_type))
        if not ADAPTERS.has(component_type):
            errors.append("No runtime adapter registered for component type: %s" % component_type)
            continue
        if components.has(component_id):
            errors.append("Duplicate runtime component ID: %s" % component_id)
            continue
        var adapter_script: Script = ADAPTERS[component_type]
        var adapter: GMRuntimeComponent = adapter_script.new()
        adapter.name = component_id
        adapter.set_meta("component_type", component_type)
        add_child(adapter)
        adapter.event_emitted.connect(_on_component_event.bind(component_id))
        adapter.initialize(get_parent() if get_parent() != null else self, definition.get("values", {}))
        components[component_id] = adapter
    if errors.is_empty():
        runtime_ready.emit()
    return errors

## Add components to a configured entity, replacing any with the same component_id (casting a character
## onto an existing avatar). The entity's stored definition is replaced, not mutated, so saves and
## respawns carry the new components. Returns errors.
func add_components(definitions: Array) -> Array[String]:
    var errors: Array[String] = []
    var entity := get_parent()
    var definition: Dictionary = (entity.get_meta("gm_entity_definition", {}) as Dictionary).duplicate(true) if entity != null and entity.has_meta("gm_entity_definition") else {"components": []}
    var kept: Array = (definition.get("components", []) as Array).duplicate(true)
    for d in definitions:
        if not (d is Dictionary) or not ADAPTERS.has(str(d.get("type", ""))):
            errors.append("No runtime adapter for %s" % str(d.get("type", "")) if d is Dictionary else "Component definition must be an object")
            continue
        var component_id := str(d.get("component_id", d.type))
        if components.has(component_id):
            var old: Node = components[component_id]
            components.erase(component_id)
            if is_instance_valid(old):
                if old.has_method("shutdown"):
                    old.shutdown()
                remove_child(old)
                old.queue_free()
        kept = kept.filter(func(k: Variant) -> bool: return not (k is Dictionary and str(k.get("component_id", k.get("type", ""))) == component_id))
        kept.append((d as Dictionary).duplicate(true))
        var adapter: GMRuntimeComponent = (ADAPTERS[str(d.type)] as Script).new()
        adapter.name = component_id
        adapter.set_meta("component_type", str(d.type))
        add_child(adapter)
        adapter.event_emitted.connect(_on_component_event.bind(component_id))
        adapter.initialize(entity if entity != null else self, d.get("values", {}))
        components[component_id] = adapter
    definition["components"] = kept
    if entity != null:
        entity.set_meta("gm_entity_definition", definition)
    return errors

func get_component(component_id: String) -> GMRuntimeComponent:
    return components.get(component_id) as GMRuntimeComponent

func get_component_by_type(component_type: String) -> GMRuntimeComponent:
    for component in components.values():
        if str(component.get_meta("component_type", "")) == component_type:
            return component
    return null

func clear_components() -> void:
    for component in components.values():
        if is_instance_valid(component):
            component.shutdown()
            component.queue_free()
    components.clear()

func _on_component_event(event_name: StringName, payload: Dictionary, component_id: String) -> void:
    component_event.emit(component_id, event_name, payload)

func _exit_tree() -> void:
    clear_components()
