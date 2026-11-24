class_name GMDirector extends Node

## The overarching intelligence that manages the game world and agent coordination.
## Hybrid Control Model: Supports both Dedicated (High-Fidelity) and Multiplexed (Swarm) control.

enum PriorityTier { HIGH_FIDELITY, SWARM, AMBIENT }

static var active_agents: Dictionary = {} # agent_id -> {"entity": Node, "tier": PriorityTier}
static var command_queue: Array = []

func _ready():
	pass

## Allows the GM to manually flip an agent's control tier or mode.
static func set_agent_priority(agent_id: String, tier: PriorityTier) -> void:
	if active_agents.has(agent_id):
		active_agents[agent_id].tier = tier
		print("GMDirector: Agent %s priority updated to %s" % [agent_id, PriorityTier.keys()[tier]])

## Processes only the 'Swarm' tier agents in a single batch.
static func process_agent_batch() -> void:
	var batch_state = {}
	
	for id in active_agents:
		var data = active_agents[id]
		if data.tier == PriorityTier.SWARM:
			var entity = data.entity
			if entity and is_instance_valid(entity):
				batch_state[id] = {
					"pos": entity.global_position,
					"health": _get_health(entity),
					"status": "active"
				}
	
	if batch_state.is_empty():
		return
		
	_dispatch_batch_to_director(batch_state)

static func _get_health(entity: Node) -> float:
	var health = _comp(entity, "health")
	return health.current if health else 0.0

static func _dispatch_batch_to_director(state: Dictionary) -> void:
	print("GMDirector: Dispatching batch state for %d swarm agents." % state.size())

# --- Existing Director Logic ---

static func _comp(node: Node, kind: String) -> Variant:
	var runtime = node.get_node_or_null("RuntimeComponents")
	if runtime and runtime.has_method("get_component_by_type"):
		return runtime.get_component_by_type(kind)
	return null

static func register_action_handler(action: String, handler: Callable) -> void:
	pass 
