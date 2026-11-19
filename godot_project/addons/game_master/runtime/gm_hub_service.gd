extends Node
class_name GMHubService

signal service_opened(service_name: String)
signal service_closed()

@export var service_name: String = "Unknown Service"
@export var interaction_range: float = 50.0

func interact(player: Node2D) -> void:
    if player.global_position.distance_to(global_position) <= interaction_range:
        service_opened.emit(service_name)
    else:
        print("Too far from service: %s" % service_name)

func modify_gear(item: GMItem, modification: Dictionary) -> bool:
    return false
