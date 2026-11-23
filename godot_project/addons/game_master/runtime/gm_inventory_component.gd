class_name GMInventoryComponent extends GMRuntimeComponent

## ARPG Inventory and Equipment System
## Manages owned items and current equipment slots.

# The current equipment mapping: { "slot_name": GMItem }
var equipment: Dictionary = {}

# The stash of unequipped items: [ GMItem, ... ]
var stash: Array = []

func _ready() -> void:
	pass

## Equip an item from the stash or a provided resource
func equip_item(item: GMItem) -> bool:
	if not item:
		return false
		
	if item.slot == "general":
		stash.append(item)
		return true
		
	if equipment.has(item.slot):
		unequip_item(item.slot)
		
	equipment[item.slot] = item
	mark_changed()
	_update_entity_stats()
	return true

## Unequip item from a specific slot
func unequip_item(slot: String) -> GMItem:
	if not equipment.has(slot):
		return null
		
	var item = equipment[slot]
	equipment.erase(slot)
	stash.append(item)
	mark_changed()
	_update_entity_stats()
	return item

## Get total modifier for a specific stat from all equipped gear
func get_total_modifier(stat_name: String) -> float:
	var total = 0.0
	for item in equipment.values():
		total += item.get_stat(stat_name)
	return total

func _update_entity_stats() -> void:
	var parent = get_parent()
	if parent:
		parent.emit_signal("gear_changed")
		var runtime = parent.get_node_or_null("RuntimeComponents")
		if runtime:
			var sheet = runtime.get_component_by_type("sheet")
			if sheet:
				sheet._refresh()

func capture_state() -> Dictionary:
	return {
		"equipment": equipment,
		"stash": stash
	}

func restore_state(data: Dictionary) -> void:
	equipment = data.get("equipment", {})
	stash = data.get("stash", [])
	_update_entity_stats()
