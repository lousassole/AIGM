extends Resource
class_name GMItem

enum Rarity { COMMON, UNCOMMON, RARE, EPIC, LEGENDARY }
enum ItemType { WEAPON, ARMOR, ACCESSORY, CONSUMABLE }
enum Slot { NONE, MAIN_HAND, OFF_HAND, HEAD, CHEST, LEGS, RING_1, RING_2, AMULET }

@export var item_id: String = ""
@export var base_name: String = ""
@export var rarity: Rarity = Rarity.COMMON
@export var type: ItemType = ItemType.WEAPON
@export var slot: Slot = Slot.NONE

@export var parts: Dictionary = {} 
@export var accessories: Array[GMItem] = []
@export var upgrade_slots: Array[GMItem] = [] 

@export var description: String = ""
@export var stats: Dictionary = {} 
@export var salvage_value: Dictionary = {}

func get_display_name() -> String:
    var name_parts = []
    if rarity != Rarity.COMMON:
        name_parts.append(Rarity.keys()[rarity])
    name_parts.append(base_name)
    if not upgrade_slots.is_empty():
        name_parts.append(" (Augmented)")
    return " ".join(name_parts)

func get_stat(stat_name: String) -> float:
    var total = float(stats.get(stat_name, 0.0))
    for part in parts.values():
        total += float(part.stats.get(stat_name, 0.0)) if part is GMItem else 0.0
    for acc in accessories:
        total += float(acc.stats.get(stat_name, 0.0)) if acc is GMItem else 0.0
    for upg in upgrade_slots:
        total += float(upg.stats.get(stat_name, 0.0)) if upg is GMItem else 0.0
    return total
