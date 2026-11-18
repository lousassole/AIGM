extends RefCounted
## Minimal snake_case-only Steam stand-in.
var calls: Array = []
func input_init() -> bool: return true
func run_frame() -> void: calls.append("run_frame")
func get_connected_controllers() -> Array: return [5]
func get_input_type_for_handle(_h: int) -> int: return 3
func get_action_set_handle(_n: String) -> int: return 1
func get_digital_action_handle(_n: String) -> int: return 2
func get_analog_action_handle(_n: String) -> int: return 3
func activate_action_set(_h: int, _s: int) -> void: calls.append("activate")
func get_digital_action_data(_h: int, _a: int) -> Dictionary: return {"state": true}
func get_analog_action_data(_h: int, _a: int) -> Dictionary: return {"x": 0.0, "y": 0.0}
