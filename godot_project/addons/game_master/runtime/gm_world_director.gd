extends Node
class_name GMWorldDirector

signal announcement_created(announcement: Dictionary)
signal director_action_requested(action: Dictionary)
signal director_action_rejected(action: Dictionary, reason: String)
signal director_state_changed(state: Dictionary)
signal director_action_result(action: Dictionary, result: Dictionary)

## The Director orchestrates; it does not own the world or bypass runtime rules.
var profile: Dictionary = {}
var enabled := true
var gm_override := false
var permissions: Dictionary = {
    "broadcast": true,
    "propose_quest": true,
    "request_encounter": false,
    "modify_world": false,
    "issue_agent_instruction": true
}
var observations: Array[Dictionary] = []
var announcements: Array[Dictionary] = []
var observation_limit := 0  # director.observation_limit, set at start
var _handlers: Dictionary = {}  # action type -> Callable(payload) -> {ok: bool, detail: String}

func _ready() -> void:
    observation_limit = GMTuning.integer("director.observation_limit")
    if Engine.has_singleton("GMEvents") or get_node_or_null("/root/GMEvents") != null:
        var bus := get_node_or_null("/root/GMEvents")
        if bus != null and bus.has_signal("event_published"):
            bus.event_published.connect(_on_world_event)
    load_profile({
        "profile_id": "default_director",
        "name": "The World Director",
        "personality": {"tone": "wry", "humor": "dry", "demeanor": "theatrical"},
        "broadcast_prefix": "WORLD DIRECTOR",
        "announcement_templates": {
            "quest.completed": "A noteworthy objective has been completed: {objective}.",
            "entity.died": "An entity has fallen: {entity_id}.",
            "world.event": "A new development has occurred: {description}."
        }
    })

func load_profile(data: Dictionary) -> void:
    profile = data.duplicate(true)
    var configured: Dictionary = profile.get("permissions", {})
    for key in configured:
        if permissions.has(key):
            permissions[key] = bool(configured[key])
    director_state_changed.emit(get_director_state())

func set_enabled(value: bool) -> void:
    enabled = value
    director_state_changed.emit(get_director_state())

func set_gm_override(value: bool) -> void:
    gm_override = value
    director_state_changed.emit(get_director_state())

## Observations are saved in checkpoints, which store plain data only. Node paths, objects, and other
## engine types that a game puts in an event payload become strings here.
static func _plain(value: Variant) -> Variant:
    match typeof(value):
        TYPE_NIL, TYPE_BOOL, TYPE_INT, TYPE_FLOAT, TYPE_STRING:
            return value
        TYPE_STRING_NAME, TYPE_NODE_PATH:
            return str(value)
        TYPE_ARRAY:
            return (value as Array).map(func(v: Variant) -> Variant: return _plain(v))
        TYPE_DICTIONARY:
            var out := {}
            for key in value:
                out[str(key)] = _plain(value[key])
            return out
        TYPE_VECTOR2, TYPE_VECTOR2I:
            return [value.x, value.y]
        TYPE_VECTOR3, TYPE_VECTOR3I:
            return [value.x, value.y, value.z]
    return str(value)

func _on_world_event(event_name: StringName, payload: Dictionary) -> void:
    if not enabled:
        return
    var observation := {
        "event": String(event_name),
        "payload": _plain(payload),
        "observed_at_msec": Time.get_ticks_msec()
    }
    observations.append(observation)
    while observations.size() > observation_limit:
        observations.pop_front()
    var templates: Dictionary = profile.get("announcement_templates", {})
    var template := str(templates.get(String(event_name), ""))
    if not template.is_empty() and bool(permissions.get("broadcast", false)):
        var variables: Dictionary = payload.duplicate(true)
        var message := template
        for key in variables:
            message = message.replace("{" + str(key) + "}", str(variables[key]))
        create_announcement(message, "event", {"source_event": String(event_name)})

func create_announcement(message: String, category := "general", metadata: Dictionary = {}) -> Dictionary:
    if not enabled or not bool(permissions.get("broadcast", false)):
        return {}
    var item := {
        "id": "announcement_%s" % str(Time.get_ticks_usec()),
        "director": str(profile.get("name", "World Director")),
        "prefix": str(profile.get("broadcast_prefix", "WORLD DIRECTOR")),
        "message": message,
        "category": category,
        "metadata": metadata.duplicate(true),
        "created_at_msec": Time.get_ticks_msec()
    }
    announcements.append(item)
    announcement_created.emit(item)
    if get_node_or_null("/root/GMEvents") != null:
        get_node("/root/GMEvents").publish(&"director.announcement", item)
    return item

## Requests are proposals. Only explicitly permitted actions are emitted for runtime validation.
func request_action(action_type: String, payload: Dictionary = {}, gm_authorized := false) -> bool:
    var action := {"type": action_type, "payload": payload.duplicate(true), "requested_at_msec": Time.get_ticks_msec()}
    if not enabled:
        director_action_rejected.emit(action, "Director is disabled")
        return false
    if gm_override and not gm_authorized:
        director_action_rejected.emit(action, "GM override is active")
        return false
    if not bool(permissions.get(action_type, false)):
        director_action_rejected.emit(action, "Action is not permitted: %s" % action_type)
        return false
    director_action_requested.emit(action)
    if get_node_or_null("/root/GMEvents") != null:
        get_node("/root/GMEvents").publish(&"director.action_requested", action)
    _run_handler(action)
    return true

## A game registers one handler per action type. The handler receives a copy of the payload and
## returns {"ok": bool, "detail": String}. Permission and GM override are checked before it runs.
func register_action_handler(action_type: String, handler: Callable) -> void:
    _handlers[action_type] = handler

func unregister_action_handler(action_type: String, handler: Callable = Callable()) -> void:
    if _handlers.has(action_type) and (handler.is_null() or _handlers[action_type] == handler):
        _handlers.erase(action_type)

func has_action_handler(action_type: String) -> bool:
    return _handlers.has(action_type) and (_handlers[action_type] as Callable).is_valid()

## Every accepted action ends in one result event: director_result.applied, .failed, or .unhandled.
## The reasoning bridge forwards these, so the Director learns what its proposals did.
func _run_handler(action: Dictionary) -> void:
    var result := {"status": "unhandled", "detail": "No handler for %s" % action.type}
    if has_action_handler(action.type):
        var out: Variant = (_handlers[action.type] as Callable).call((action.payload as Dictionary).duplicate(true))
        if out is Dictionary and (out as Dictionary).has("ok"):
            result = {"status": "applied" if bool(out.ok) else "failed", "detail": str(out.get("detail", "")).left(GMTuning.integer("director.detail_max"))}
        else:
            result = {"status": "failed", "detail": "Handler returned no result"}
    director_action_result.emit(action, result)
    if get_node_or_null("/root/GMEvents") != null:
        get_node("/root/GMEvents").publish(StringName("director_result." + str(result.status)), {
            "type": action.type, "decision": str((action.payload as Dictionary).get("decision", "")), "detail": result.detail})

func get_director_state() -> Dictionary:
    return {
        "enabled": enabled,
        "gm_override": gm_override,
        "profile_id": str(profile.get("profile_id", "")),
        "name": str(profile.get("name", "World Director")),
        "permissions": permissions.duplicate(true),
        "observation_count": observations.size(),
        "announcement_count": announcements.size()
    }

func get_recent_observations(limit := -1) -> Array[Dictionary]:
    if limit < 0:
        limit = GMTuning.integer("director.recent_observations")
    var start := maxi(0, observations.size() - maxi(0, limit))
    return observations.slice(start)
