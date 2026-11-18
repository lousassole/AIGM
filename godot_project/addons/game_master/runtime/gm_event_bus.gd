extends Node
class_name GMEventBus

signal event_published(event_name: StringName, payload: Dictionary)

var history_limit := 128
var history: Array[Dictionary] = []

func publish(event_name: StringName, payload: Dictionary = {}) -> void:
    var event := {"name": String(event_name), "payload": payload.duplicate(true), "timestamp_msec": Time.get_ticks_msec()}
    history.append(event)
    while history.size() > history_limit:
        history.pop_front()
    event_published.emit(event_name, payload.duplicate(true))

func clear_history() -> void:
    history.clear()
