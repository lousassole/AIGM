extends Node
class_name GMLoopManager

signal transition_started(destination: String)
signal transition_finished(destination: String)

enum State { HUB, SECTOR, TRANSITIONING }
var current_state: State = State.HUB

var run_salvage: Array[GMItem] = []

func start_sector_run(sector_id: String) -> void:
    current_state = State.TRANSITIONING
    transition_started.emit("sector")
    print("Entering Sector: %s" % sector_id)
    current_state = State.SECTOR
    transition_finished.emit("sector")

func return_to_hub(extraction_success: bool) -> void:
    current_state = State.TRANSITIONING
    transition_started.emit("hub")
    
    var inv = get_node_or_null("/root/GMInventory") 
    if inv and extraction_success:
        for item in run_salvage:
            inv.stash.append(item)
        print("Extracted %d items to stash." % run_salvage.size())
    
    run_salvage.clear()
    current_state = State.HUB
    transition_finished.emit("hub")

func add_to_run_salvage(item: GMItem) -> void:
    run_salvage.append(item)
