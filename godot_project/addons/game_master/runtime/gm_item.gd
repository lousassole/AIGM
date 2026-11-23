class_name GMItemInstance extends Resource

## Instance of an item in the world.
@export var base: GMItemDefinition
@export var rarity: String = "common"
@export var affixes: Array[String] = []
@export var item_level: int = 1

func get_stat(stat_id: String) -> float:
	var val := 0.0
	if base:
		val = float(base.base_stats.get(stat_id, 0.0))
	# Affix logic would go here
	return val
