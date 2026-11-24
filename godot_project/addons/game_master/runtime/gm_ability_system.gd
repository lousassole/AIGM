class_name GMAbilitySystem extends Node

## Bridges GMAbilityDefinition resources to GMSheetComponent state.
## Strictly typed to avoid parser inference errors.

static func apply_ability(sheet: GMSheetComponent, ability: GMAbilityDefinition) -> bool:
	if not sheet or not ability:
		return false
	
	# 1. Cost Validation
	var cost = ability.cost
	if not _has_sufficient_resources(sheet, cost):
		return false
	
	# 2. Resource Consumption
	_consume_resources(sheet, cost)
	
	# 3. Effect Application
	# We assume ability.effect_data is a Dictionary of {stat_name: value}
	for stat_name in cost.keys():
		var val = cost[stat_name]
		sheet.raise_rating(stat_name, val)
		
	return true

static func _has_sufficient_resources(sheet: GMSheetComponent, cost: Dictionary) -> bool:
	for stat in cost:
		if sheet.get_rating(stat) < cost[stat]:
			return false
	return true

static func _consume_resources(sheet: GMSheetComponent, cost: Dictionary) -> void:
	for stat in cost:
		sheet.raise_rating(stat, -cost[stat])
