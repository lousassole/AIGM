extends GMRuntimeComponent
class_name GMInventoryComponent

signal equipment_changed(slot: String, item: GMItem)

const SLOTS = {
    "head": GMItem.Slot.HEAD,
    "chest": GMItem.Slot.CHEST,
    "legs": GMItem.Slot.LEGS,
    "main_hand": GMItem.Slot.MAIN_HAND,
    "off_hand": GMItem.Slot.OFF_HAND,
    "ring_1": GMItem.Slot.RING_1,
    "ring_2": GMItem.Slot.RING_2,
    "amulet": GMItem.Slot.AMULET,
}

var equipped_items: Dictionary = {} 
var stash: Array[GMItem] = []

func equip_item(item: GMItem) -> bool:
    if item.slot == GMItem.Slot.NONE: return false
    var slot_name = ""
    for name in SLOTS:
        if SLOTS[name] == item.slot:
            if equipped_items.has(name):
                stash.append(equipped_items[name])
            slot_name = name
            break
    if slot_name == "": return false
    equipped_items[slot_name] = item
    equipment_changed.emit(slot_name, item)
    return true

func remove_part_from_item(item: GMItem, part_id: String, skill_level: int = 0) -> GMItem:
    if not item or not item.parts.has(part_id): return null
    var rarity_req = int(item.parts[part_id].rarity) * 10
    if skill_level < rarity_req:
        item.parts.erase(part_id)
        return null
    var part = item.parts[part_id]
    item.parts.erase(part_id)
    stash.append(part)
    return part

func remove_upgrade_from_item(item: GMItem, upgrade_index: int, skill_level: int = 0) -> GMItem:
    if not item or upgrade_index < 0 or upgrade_index >= item.upgrade_slots.size(): return null
    var upgrade = item.upgrade_slots[upgrade_index]
    var rarity_req = int(upgrade.rarity) * 10
    if skill_level < rarity_req:
        item.upgrade_slots.remove_at(upgrade_index)
        return null
    item.upgrade_slots.remove_at(upgrade_index)
    stash.append(upgrade)
    return upgrade

func capture_state() -> Dictionary:
    return { "equipped": equipped_items, "stash": stash }

func restore_state(data: Dictionary) -> bool:
    equipped_items = data.get("equipped", {})
    stash = data.get("stash", [])
    return true
