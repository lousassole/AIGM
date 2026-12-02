class_name GMEntityRuntime extends Node

## Base runtime component for all entities.
## Implements Phased Tick Staggering to optimize CPU load by spreading updates across frames.

var _adapters = {
	"health": preload("gm_health_component.gd"),
	"movement": preload("gm_movement_component.gd"),
	"inventory": preload("gm_inventory_component.gd"),
	"combat": preload("gm_combat_component.gd"),
	"interaction": preload("gm_interaction_component.gd"),
	"ai_behavior": preload("gm_ai_behavior_component.gd"),
	"dialogue": preload("gm_dialogue_component.gd"),
	"trigger": preload("gm_trigger_component.gd"),
	"navigation": preload("gm_navigation_component.gd"),
	"perception": preload("gm_perception_component.gd"),
	"player_controller": preload("gm_player_controller_component.gd"),
	"faction": preload("gm_faction_component.gd"),
	"hitbox": preload("gm_hitbox_component.gd"),
	"hurtbox": preload("gm_hurtbox_component.gd"),
	"quest": preload("gm_quest_component.gd"),
	"state_machine": preload("gm_state_machine_component.gd"),
	"sheet": preload("gm_sheet_component.gd"),
	"effects": preload("gm_effects_component.gd"),
	"appearance": preload("gm_appearance_component.gd"),
}

enum ControlMode { FREE, CONTROLLED }

@export var current_mode: ControlMode = ControlMode.FREE

# Tick Staggering and Phasing
var tick_offset: int = 0
const PHASE_HIGH = 3    # Every 3 frames
const PHASE_MED = 15     # Every 15 frames
const PHASE_LOW = 60     # Every 60 frames (approx 1s at 60fps)

func _ready():
	tick_offset = randi() % 60

func _process(_delta: float) -> void:
	if current_mode != ControlMode.FREE:
		return
	
	var frame = Engine.get_frames_drawn()
	var shifted_frame = frame + tick_offset
	
	# Phase 1: High Priority (e.g., Target verification, basic reactive AI)
	if shifted_frame % PHASE_HIGH == 0:
		_update_high_priority()
		
	# Phase 2: Medium Priority (e.g., Ambient desire changes, stat regen)
	if shifted_frame % PHASE_MED == 0:
		_update_medium_priority()
		
	# Phase 3: Low Priority (e.g., Long-term goal evaluation, environment scanning)
	if shifted_frame % PHASE_LOW == 0:
		_update_low_priority()

func _update_high_priority() -> void:
	# Handle fast-response ambient logic here
	pass

func _update_medium_priority() -> void:
	# Handle 'Living World' desire updates here
	_update_ambient_behavior()

func _update_low_priority() -> void:
	# Handle expensive world-state checks here
	pass

func _update_ambient_behavior() -> void:
	# Hook for the Ambient AI logic (Desire-based movement)
	pass

func get_component_by_type(type_name: String) -> Node:
	var adapter = GMTuning.get_adapter(type_name)
	if adapter:
		var component = get_node_or_null(adapter.script)
		if component:
			return component
	return null
