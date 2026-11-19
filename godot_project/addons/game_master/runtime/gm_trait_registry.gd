extends GMRuntimeComponent
class_name GMTraitRegistry

## Component that manages a collection of traits for a GMEntity.
## Traits are lightweight, behavioral markers or data sets.

var _traits: Dictionary = {}

## Adds a trait to the entity. If the trait already exists (by ID), it is replaced.
func add_trait(trait: GMTrait) -> void:
	var tid = trait.get_trait_id()
	if _traits.has(tid):
		_traits[tid].on_removed()
	
	_traits[tid] = trait
	trait.on_added()
	mark_changed()

## Removes a trait from the entity by its ID.
func remove_trait(trait_id: String) -> void:
	if _traits.has(trait_id):
		var trait = _traits[trait_id]
		trait.on_removed()
		_traits.erase(trait_id)
		mark_changed()

## Returns the trait associated with the given ID, or null if not found.
func get_trait(trait_id: String) -> GMTrait:
	return _traits.get(trait_id)

## Returns true if the entity has the trait with the given ID.
func has_trait(trait_id: String) -> bool:
	return _traits.has(trait_id)

## Returns all currently active traits.
func get_all_traits() -> Array:
	return _traits.values()

func capture_state() -> Dictionary:
	var trait_ids = []
	for tid in _traits.keys():
		trait_ids.append(tid)
	return {"traits": trait_ids}

func restore_state(state: Dictionary) -> void:
	## Restoration of traits usually requires the traits to be defined in 
	## the entity's configuration. This is a simplified implementation.
	# var ids = state.get("traits", [])
	# ... implementation depends on how traits are instantiated from config ...
	pass
