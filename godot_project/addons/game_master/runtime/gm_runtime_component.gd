extends Node
class_name GMRuntimeComponent

signal event_emitted(event_name: StringName, payload: Dictionary)

var entity: Node
var config: Dictionary = {}
var initialized := false

func initialize(owner_entity: Node, values: Dictionary) -> void:
    entity = owner_entity
    config = values.duplicate(true)
    initialized = true

## Change config values on a live entity, keeping its state: the GM's per-entity override
## (entity_configure). The entity's saved definition is updated by the caller.
func reconfigure(values: Dictionary) -> void:
    var state := capture_state()
    var merged := config.duplicate(true)
    merged.merge(values, true)
    initialize(entity, merged)
    restore_state(state)
    mark_changed()

## A config field's default: the campaign's "components.<type>.<field>" tuning, else the schema's default.
func default_of(field: String) -> Variant:
    return GMTuning.component_default(str(get_meta("component_type", "")), field)

## A config value, or its default when the entity's definition leaves it out.
func setting(field: String) -> Variant:
    return config[field] if config.has(field) else default_of(field)

func shutdown() -> void:
    initialized = false
    entity = null

func emit_event(event_name: StringName, payload: Dictionary = {}) -> void:
    event_emitted.emit(event_name, payload)
    var bus := get_node_or_null("/root/GMEvents") as GMEventBus
    if bus != null:
        var envelope := payload.duplicate(true)
        envelope["entity_path"] = str(entity.get_path()) if is_instance_valid(entity) else ""
        envelope["component"] = str(get_meta("component_type", name))
        bus.publish(event_name, envelope)

func mark_changed() -> void:
    ## Call after any change to state that capture_state() returns. Checkpoints use it to find
    ## entities that changed since the last capture. A missed call makes a delta checkpoint
    ## miss that change, so every mutator of captured state must call it.
    if is_instance_valid(entity):
        entity.set_meta("gm_rev", int(entity.get_meta("gm_rev", 0)) + 1)

func capture_state() -> Dictionary:
    return {}

func restore_state(_state: Dictionary) -> void:
    pass
