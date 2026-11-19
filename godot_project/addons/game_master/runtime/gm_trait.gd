class_name GMTrait extends RefCounted

## Base class for Entity Traits.
## Traits are lightweight, behavioral markers or data sets that can be 
## dynamically added to or removed from a GMEntity.

var entity: GMEntity

func _init(p_entity: GMEntity):
	entity = p_entity

## Called when the trait is added to the entity.
func on_added() -> void:
	pass

## Called when the trait is removed from the entity.
func on_removed() -> void:
	pass

## Returns a unique identifier for the trait.
func get_trait_id() -> String:
	return self.get_class()
