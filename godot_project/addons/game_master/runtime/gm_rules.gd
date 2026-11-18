extends RefCounted
class_name GMRules
## Rules modules (docs/RULES_MODULES.md): content/rules/<kind>/<module_id>.json, read once.
## A sheet system names its modules: "modules": {"effects": "...", "items": "..."}.

const ROOT := "res://content/rules"
static var _cache := {}

static func module(kind: String, id: String) -> Dictionary:
    var key := kind + "/" + id
    if not _cache.has(key):
        var path := ROOT.path_join(kind).path_join(id + ".json")
        var data: Variant = GMFileUtil.read_json(path) if not id.is_empty() and not id.contains("/") and not kind.contains("/") and FileAccess.file_exists(path) else null
        _cache[key] = data if data is Dictionary else {}
    return _cache[key]

## The module of this kind that a sheet system uses, or {}.
static func for_system(system_id: String, kind: String) -> Dictionary:
    var system := GMSheetComponent.load_system(system_id)
    var mods: Dictionary = system.get("modules", {}) if system.get("modules") is Dictionary else {}
    return module(kind, str(mods.get(kind, "")))

## The effects library an items module draws on.
static func effects_for(items_module: Dictionary) -> Dictionary:
    return module("effects", str(items_module.get("effects", "")))

static func effect(effects_module: Dictionary, id: String) -> Dictionary:
    for e in effects_module.get("effects", []):
        if e is Dictionary and str(e.get("id", "")) == id:
            return e
    return {}

## Forget cached modules (after the GM saves one).
static func clear_cache() -> void:
    _cache.clear()
