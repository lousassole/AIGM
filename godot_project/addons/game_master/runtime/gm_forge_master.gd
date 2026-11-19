extends GMHubService
class_name GMForgeMaster

func _init() -> void:
    service_name = "Forge Master"

func replace_part(item: GMItem, part_id: String, new_part: GMItem) -> bool:
    if not item or not new_part: return false
    item.parts[part_id] = new_part
    return true

func add_upgrade(item: GMItem, upgrade: GMItem) -> bool:
    if not item or not upgrade or item.upgrade_slots.size() >= 5:
        return false
    item.upgrade_slots.append(upgrade)
    return true

func salvage_item(item: GMItem) -> Dictionary:
    if not item: return {}
    var results = item.salvage_value.duplicate()
    var scrap_amount = int(item.rarity) * 2
    results["generic_scrap"] = results.get("generic_scrap", 0) + scrap_amount
    return results
