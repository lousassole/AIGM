class_name GMEntity extends Node

## The registry for traits attached to this entity.
var trait_registry: GMTraitRegistry

func _ready() -> void:
	## Ensure the entity has a trait registry. 
	## In a full implementation, this would likely be added via the entity configuration.
	if not trait_registry:
		trait_registry = GMTraitRegistry.new()
		add_child(trait_registry)

func get_entity_id() -> String:
	return get_meta(\"game_entity_id\", \"\")

func set_entity_id(id: String) -> void:
	set_meta(\"game_entity_id\", id)
