extends GMRuntimeComponent
class_name GMLootDrop

@export var salvage_chance: float = 0.25
@export var salvage_table: Array[GMItem] = []

func on_entity_death() -> void:
    if randf() > salvage_chance or salvage_table.is_empty():
        return
        
    var scrap = salvage_table.pick_random()
    _drop_salvage(scrap)

func _drop_salvage(item: GMItem) -> void:
    var loop = get_node_or_null("/root/GMLoopManager")
    if loop:
        loop.add_to_run_salvage(item)
        print("Recovered salvage: %s (Added to run-stash)" % item.display_name)
    else:
        print("Recovered salvage: %s (No LoopManager found)" % item.display_name)
