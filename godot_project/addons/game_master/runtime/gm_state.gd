class_name GMState extends Node
## Base class for all states in the GMStateMachine.

var machine: GMStateMachine
var entity: Node

func enter() -> void:
    pass

func exit() -> void:
    pass

func update(delta: float) -> void:
    pass

func handle_event(event: String, data: Variant = null) -> void:
    pass
