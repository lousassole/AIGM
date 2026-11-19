class_name GMComponent extends GMRuntimeComponent
## Base class for all Game Master components.
## Components attach to entities to provide specific behavior and state.

## Reference to the entity this component is attached to.
var entity: Node
## Configuration values for this component.
var config: Dictionary = {}
## Whether the component has been initialized.
var initialized := false

## Initializes the component with an owner entity and configuration.
func initialize(owner_entity: Node, values: Dictionary) -> void:
	entity = owner_entity
	config = values.duplicate(true)
	initialized = true

## Updates configuration values on a live entity while preserving state.
func reconfigure(values: Dictionary) -> void:
	var state := capture_state()
	var merged := config.duplicate(true)
	merged.merge(values, true)
	initialize(entity, merged)
	restore_state(state)
	mark_changed()

## Returns the default value for a field from campaign tuning or schema.
func default_of(field: String) -> Variant:
	return GMTuning.component_default(str(get_meta("component_type", "")), field)

## Returns the configured value for a field, or its default.
func setting(field: String) -> Variant:
	return config[field] if config.has(field) else default_of(field)

## Shuts down the component and clears references.
func shutdown() -> void:
	initialized = false
	entity = null

## Emits an event to the entity and the global event bus.
func emit_event(event_name: StringName, payload: Dictionary = {}) -> void:
	event_emitted.emit(event_name, payload)
	var bus := get_node_or_null("/root/GMEvents") as GMEventBus
	if bus != null:
		var envelope := payload.duplicate(true)
		envelope["entity_path"] = str(entity.get_path()) if is_instance_valid(entity) else ""
		envelope["component"] = str(get_meta("component_type", name))
		bus.publish(event_name, envelope)

## Signals emitted when a component event occurs.
signal event_emitted(event_name: StringName, payload: Dictionary)

## Notifies the entity that the component state has changed for checkpointing.
func mark_changed() -> void:
	if is_instance_valid(entity):
		entity.set_meta("gm_rev", int(entity.get_meta("gm_rev", 0)) + 1)

## Captures the current state of the component for checkpointing.
func capture_state() -> Dictionary:
	return {}

## Restores the component state from a captured dictionary.
func restore_state(_state: Dictionary) -> void:
	pass

class_name GMEntity extends Node
## Base class for all Game Master entities.
## Entities are the primary objects in the game world.

## Common meta keys for GM entities.
const META_GAME_ENTITY_ID = "game_entity_id"
const META_GM_REVISION = "gm_rev"

## Sets a common meta value for the entity.
func set_gm_meta(key: String, value: Variant) -> void:
	set_meta(key, value)

## Gets a common meta value for the entity.
func get_gm_meta(key: String, default: Variant = null) -> Variant:
	return get_meta(key, default)

## Helper to get the unique game entity ID.
func get_entity_id() -> Variant:
	return get_meta(META_GAME_ENTITY_ID)

## Helper to set the unique game entity ID.
func set_entity_id(id: Variant) -> void:
	set_meta(META_GAME_ENTITY_ID, id)
