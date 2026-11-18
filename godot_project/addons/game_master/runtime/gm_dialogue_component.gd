class_name GMDialogueComponent
extends "gm_runtime_component.gd"

signal dialogue_requested(actor: Node, resource_id: String, start_node: String)

var dialogue_resource_id := ""
var start_node := "start"
var repeatable := true
var _has_played := false

func initialize(owner_entity: Node, values: Dictionary) -> void:
    super.initialize(owner_entity, values)
    dialogue_resource_id = str(config.get("dialogue_resource_id", ""))
    start_node = str(config.get("start_node", "start"))
    repeatable = bool(config.get("repeatable", true))

func begin_dialogue(actor: Node) -> bool:
    if not initialized or dialogue_resource_id.is_empty() or (_has_played and not repeatable):
        return false
    _has_played = true
    dialogue_requested.emit(actor, dialogue_resource_id, start_node)
    emit_event(&"dialogue_started", {"resource_id": dialogue_resource_id, "start_node": start_node})
    return true
