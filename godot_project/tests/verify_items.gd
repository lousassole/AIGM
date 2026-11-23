extends SceneTree

func _init():
	print("Testing Item Data Layer...")
	
	var def = GMItemDefinition.new()
	def.id = "test_item"
	def.name = "Test Item"
	def.base_stats = {"atk": 10}
	def.rarity = "rare"
	def.base_item = "some_base"
	
	var inst = GMItemInstance.new()
	inst.base = def
	inst.item_level = 5
	inst.rarity = "rare"
	
	print("Def ID: ", def.id)
	print("Def Rarity: ", def.rarity)
	print("Def Base Item: ", def.base_item)
	print("Inst Level: ", inst.item_level)
	print("Inst Rarity: ", inst.rarity)
	print("Stat Atk: ", inst.get_stat("atk"))
	
	if def is GMItemDefinition and inst is GMItemInstance:
		print("Types verified!")
	else:
		print("Type mismatch!")
	
	quit()
