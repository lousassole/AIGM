class_name GMStateMachine extends Node
## Orchestrates state transitions and updates for an entity.

var current_state: GMState
var states: Dictionary = {}

func add_state(state_name: String, state: GMState) -> void:
    states[state_name] = state
    state.machine = self
    # Assume the machine is added as a child of the entity
    state.entity = get_parent()

func transition_to(state_name: String) -> void:
    if not states.has(state_name):
        push_error("FSM: State not found: " + state_name)
        return
        
    if current_state:
        current_state.exit()
        
    current_state = states[state_name]
    current_state.enter()

func _process(delta: float) -> void:
    if current_state:
        current_state.update(delta)

func handle_event(event: String, data: Variant = null) -> void:
    if current_state:
        current_state.handle_event(event, data)
