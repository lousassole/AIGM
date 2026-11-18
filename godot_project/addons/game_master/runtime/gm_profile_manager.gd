extends Node
class_name GMProfileManager
## Character profiles. Every profile owns an isolated directory under user://profiles/<id>/.
## Checkpoints live inside it, and so will agent documents and memory.

signal profile_created(profile_id: String)
signal profile_activated(profile_id: String)
signal profile_deleted(profile_id: String)
signal profile_failed(reason: String)

const ROOT_DIR := "user://profiles"
const INDEX_FORMAT := 1

var _index: Dictionary = {"format": INDEX_FORMAT, "active": "", "profiles": {}}

func _ready() -> void:
    _load()

func create_profile(profile_id: String, display_name: String = "", character: Dictionary = {}) -> bool:
    if not GMFileUtil.valid_id(profile_id):
        profile_failed.emit("Invalid profile ID: %s" % profile_id)
        return false
    if has_profile(profile_id):
        profile_failed.emit("Profile already exists: %s" % profile_id)
        return false
    var now := int(Time.get_unix_time_from_system())
    _index.profiles[profile_id] = {
        "profile_id": profile_id,
        "display_name": display_name if not display_name.is_empty() else profile_id,
        "character": character.duplicate(true),
        "created_unix": now,
        "last_played_unix": now,
    }
    DirAccess.make_dir_recursive_absolute(profile_path(profile_id))
    if not _save():
        _index.profiles.erase(profile_id)
        profile_failed.emit("Could not write the profile index")
        return false
    profile_created.emit(profile_id)
    return true

func has_profile(profile_id: String) -> bool:
    return _index.profiles.has(profile_id)

func get_profile(profile_id: String) -> Dictionary:
    return (_index.profiles[profile_id] as Dictionary).duplicate(true) if has_profile(profile_id) else {}

func list_profiles() -> Array[Dictionary]:
    var out: Array[Dictionary] = []
    for id in _index.profiles:
        out.append((_index.profiles[id] as Dictionary).duplicate(true))
    out.sort_custom(func(a: Dictionary, b: Dictionary) -> bool:
        if int(a.last_played_unix) != int(b.last_played_unix):
            return int(a.last_played_unix) > int(b.last_played_unix)
        return str(a.profile_id) < str(b.profile_id))
    return out

func get_active_id() -> String:
    return str(_index.active)

func set_active(profile_id: String) -> bool:
    if not has_profile(profile_id):
        profile_failed.emit("Unknown profile: %s" % profile_id)
        return false
    _index.active = profile_id
    _index.profiles[profile_id].last_played_unix = int(Time.get_unix_time_from_system())
    if not _save():
        profile_failed.emit("Could not write the profile index")
        return false
    profile_activated.emit(profile_id)
    return true

func delete_profile(profile_id: String, confirm: bool = false) -> bool:
    ## Destroys the profile and every checkpoint inside it. Requires confirm = true.
    if not confirm:
        profile_failed.emit("Deleting a profile requires explicit confirmation")
        return false
    if not has_profile(profile_id):
        profile_failed.emit("Unknown profile: %s" % profile_id)
        return false
    _index.profiles.erase(profile_id)
    if _index.active == profile_id:
        _index.active = ""
    _save()
    GMFileUtil.remove_dir_recursive(profile_path(profile_id))
    profile_deleted.emit(profile_id)
    return true

func profile_path(profile_id: String, sub_path: String = "") -> String:
    ## IDs are validated on creation, so this path cannot escape ROOT_DIR.
    var base := "%s/%s" % [ROOT_DIR, profile_id]
    return base if sub_path.is_empty() else "%s/%s" % [base, sub_path]

func _index_path() -> String:
    return "%s/index.json" % ROOT_DIR

func _load() -> void:
    for path in [_index_path(), _index_path() + ".bak"]:
        var parsed: Variant = GMFileUtil.read_json(path)
        if parsed is Dictionary and parsed.get("profiles") is Dictionary and int(parsed.get("format", -1)) == INDEX_FORMAT:
            _index = parsed
            _index["active"] = str(_index.get("active", ""))
            return

func _save() -> bool:
    if FileAccess.file_exists(_index_path()):
        DirAccess.copy_absolute(_index_path(), _index_path() + ".bak")
    var json := JSON.stringify(_index, "  ", true, true)
    return GMFileUtil.write_atomic(_index_path(), json.to_utf8_buffer()) == OK
