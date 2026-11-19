extends SceneTree

## Simple verification test for the Trait Framework.
func _process(_delta):
	print("Testing Trait Framework...")
	
	var entity = GMEntity.new()
	add_child(entity)
	
	# Wait for _ready to initialize trait_registry
	await get_tree().process_frame
	
	if entity.trait_registry == null:
		print("FAIL: Trait Registry not initialized")
		quit(1)
		
	# Define a dummy trait
	class DummyTrait extends GMTrait:
		func get_trait_id() -> String:
			return "dummy_trait"
		func on_added() -> void:
			print("Trait added!")
		func on_removed() -> void:
			print("Trait removed!")
			
	var trait = DummyTrait.new(entity)
	entity.trait_registry.add_trait(trait)
	
	if not entity.trait_registry.has_trait("dummy_trait"):
		print("FAIL: Trait not found in registry")
		quit(1)
		
	entity.trait_registry.remove_trait("dummy_trait")
	
	if entity.trait_registry.has_trait("dummy_trait"):
		print("FAIL: Trait still exists after removal")
		quit(1)
		
	print("PASS: Trait Framework verification successful")
	quit(0)
