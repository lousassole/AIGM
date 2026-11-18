extends RefCounted
class_name GMTuning
## Every gameplay value in one place (docs/TUNING.md). The registry, content/tuning/defaults.json, holds each
## value with its type, limits, unit, and meaning; the GM overrides any of them per campaign in
## content/tuning/campaigns/<campaign>.json (tool tuning_set, or the GM screen, F10). Component defaults come from
## component_schemas/<type>.json and override as "components.<type>.<field>".
## Code reads values when it uses them, so a change applies while the game runs: GMTuning polls the
## campaign file and reloads it when it changes, then sends `changed` with the keys that moved.
## The campaign is the active lore world (content/lore/active.json), else "default".
## Values are static, so any script reads them, even one run with --script where no autoload exists. The
## autoload GMTuningService (gm_tuning_service.gd) polls the file, sends `changed`, and serves the GM screen.
## Listen with GMTuning.connect_changed.

const DEFAULTS := "res://content/tuning/defaults.json"
const CAMPAIGNS := "res://content/tuning/campaigns"
const SCHEMAS := "res://component_schemas"

static var _loaded := false
static var campaign := "default"
static var _defs: Dictionary = {}      # key -> {value, type, min?, max?, unit?, description}
static var _over: Dictionary = {}      # key -> value, from the campaign file
static var _schemas: Dictionary = {}   # component type -> {field: default}
static var stamp := ""   # hash of the campaign file as last read: modification times are only to the second
static var _warned: Dictionary = {}


## Call when values change (with the keys that moved). Needs the GMTuningService autoload.
static func connect_changed(callable: Callable) -> void:
    var svc := _service()
    if svc != null:
        svc.connect("changed", callable)

## GMTuningService, when the game runs (found by name: a static reference to it would outlive it).
static func _service() -> Node:
    var tree := Engine.get_main_loop() as SceneTree
    return tree.root.get_node_or_null("GMTuningService") if tree != null and tree.root != null else null

static func _ensure() -> void:
    if not _loaded:
        reload()

## The campaign file's hash: modification times are only to the second.
static func file_hash() -> String:
    return FileAccess.get_file_as_string(campaign_path()).md5_text() if FileAccess.file_exists(campaign_path()) else ""

static func campaign_path() -> String:
    _ensure()
    return "%s/%s.json" % [CAMPAIGNS, campaign]

## Read the registry and the campaign's overrides again. Sends `changed` for keys whose value moved.
static func reload() -> void:
    _loaded = true
    var before := {}
    for k in _over:
        before[k] = _over[k]
    var data: Variant = GMFileUtil.read_json(DEFAULTS)
    _defs = data.get("values", {}) if data is Dictionary and data.get("values") is Dictionary else {}
    var active: Variant = GMFileUtil.read_json("res://content/lore/active.json") if FileAccess.file_exists("res://content/lore/active.json") else null
    var world := str(active.get("world_id", "")) if active is Dictionary else ""
    campaign = world if not world.is_empty() and world.is_valid_identifier() else "default"
    var over: Variant = GMFileUtil.read_json(campaign_path()) if FileAccess.file_exists(campaign_path()) else null
    _over = {}
    if over is Dictionary and over.get("values") is Dictionary:
        for k in over.values:
            if _accepts(str(k), over.values[k]):
                _over[str(k)] = over.values[k]
    stamp = file_hash()
    var moved: Array = []
    for k in before:
        if not _over.has(k) or str(_over[k]) != str(before[k]):
            moved.append(k)
    for k in _over:
        if not before.has(k):
            moved.append(k)
    var svc := _service() if not moved.is_empty() else null
    if svc != null:
        svc.emit_signal("changed", moved)

## Whether an override is a known key of the right type within its limits; a bad one is ignored with a warning.
static func _accepts(key: String, v: Variant) -> bool:
    var d := definition(key)
    if d.is_empty():
        push_warning("GMTuning: %s overrides unknown key %s" % [campaign_path(), key])
        return false
    var t := str(d.get("type", "float"))
    var ok := false
    match t:
        "int":
            ok = (v is int or v is float) and float(v) == floor(float(v))
        "float":
            ok = v is int or v is float
        "bool":
            ok = v is bool
        "string":
            ok = v is String
        "color":
            ok = v is String and Color.html_is_valid(v)
        "int_pair", "float_pair":
            ok = v is Array and (v as Array).size() == 2 and (v as Array).all(func(x: Variant) -> bool: return x is int or x is float)
        "string_list":
            ok = v is Array and (v as Array).all(func(x: Variant) -> bool: return x is String)
        "int_list":
            ok = v is Array and not (v as Array).is_empty() and (v as Array).all(func(x: Variant) -> bool: return (x is int or x is float) and float(x) == floor(float(x)))
    if ok:
        for x in (v if v is Array else [v] if (v is int or v is float) else []):
            ok = ok and (not d.has("min") or float(x) >= float(d.min)) and (not d.has("max") or float(x) <= float(d.max))
    if not ok:
        push_warning("GMTuning: %s = %s is not a valid %s" % [key, str(v), t])
    return ok

## The registry entry for a key: {value, type, min?, max?, unit?, description}. Component fields come from schemas.
static func definition(key: String) -> Dictionary:
    _ensure()
    if _defs.has(key):
        return _defs[key]
    if key.begins_with("components."):
        var parts := key.split(".")
        if parts.size() == 3:
            var fields := _schema(parts[1])
            if fields.has(parts[2]):
                return fields[parts[2]]
    return {}

static func _schema(kind: String) -> Dictionary:
    if not _schemas.has(kind):
        var data: Variant = GMFileUtil.read_json("%s/%s.json" % [SCHEMAS, kind]) if kind.is_valid_identifier() else null
        var out := {}
        var fields: Variant = data.get("fields", data.get("properties")) if data is Dictionary else null  # two schema styles
        if fields is Dictionary:
            for f in fields:
                var spec: Dictionary = fields[f]
                var t: String = {"integer": "int", "number": "float", "boolean": "bool", "string": "string"}.get(str(spec.get("type", "")), "")
                if not t.is_empty() and spec.has("default"):
                    out[str(f)] = {"value": spec.default, "type": t, "description": str(spec.get("description", ""))}
                    for lim in [["min", "minimum"], ["max", "maximum"]]:
                        if spec.has(lim[0]) or spec.has(lim[1]):
                            out[str(f)][lim[0]] = spec.get(lim[0], spec.get(lim[1]))
        _schemas[kind] = out
    return _schemas[kind]

## The value of a key: the campaign's override, else the registry's. null (with one warning) for unknown keys.
static func value(key: String) -> Variant:
    _ensure()
    if _over.has(key):
        return _over[key]
    var d := definition(key)
    if not d.is_empty():
        return d.get("value")
    if not _warned.has(key):
        _warned[key] = true
        push_error("GMTuning: unknown key %s (add it to %s)" % [key, DEFAULTS])
    return null

static func number(key: String) -> float:
    var v: Variant = value(key)
    return float(v) if v is float or v is int else 0.0

static func integer(key: String) -> int:
    return int(number(key))

static func flag(key: String) -> bool:
    return bool(value(key)) if value(key) is bool else false

static func text(key: String) -> String:
    var v: Variant = value(key)
    return str(v) if v != null else ""

static func color(key: String) -> Color:
    var v := text(key)
    return Color.html(v) if Color.html_is_valid(v) else Color.MAGENTA

static func pair(key: String) -> Vector2:
    var v: Variant = value(key)
    return Vector2(float(v[0]), float(v[1])) if v is Array and (v as Array).size() == 2 else Vector2.ZERO

static func strings(key: String) -> Array:
    var v: Variant = value(key)
    return (v as Array).map(func(x: Variant) -> String: return str(x)) if v is Array else []

static func ints(key: String) -> Array:
    var v: Variant = value(key)
    return (v as Array).map(func(x: Variant) -> int: return int(x)) if v is Array else []

## A component field's default: the campaign's "components.<type>.<field>", else the schema's default.
static func component_default(kind: String, field: String, fallback: Variant = null) -> Variant:
    _ensure()
    var key := "components.%s.%s" % [kind, field]
    if _over.has(key):
        return _over[key]
    var fields := _schema(kind)
    return fields[field].value if fields.has(field) else fallback

## The GM sets a value for this campaign: checked, written to the campaign file, applied now. {ok, detail}
static func set_override(key: String, v: Variant) -> Dictionary:
    if not _accepts(key, v):
        var d := definition(key)
        return {"ok": false, "detail": "%s takes a %s%s" % [key, str(d.get("type", "known key")), limits_text(d)] if not d.is_empty() else "no such key: %s" % key}
    return _write(key, v, false)

## Back to the registry's value for this campaign.
static func reset_override(key: String) -> Dictionary:
    return _write(key, null, true)

static func _write(key: String, v: Variant, remove: bool) -> Dictionary:
    var data: Variant = GMFileUtil.read_json(campaign_path()) if FileAccess.file_exists(campaign_path()) else null
    var doc: Dictionary = data if data is Dictionary else {"format": 1, "campaign": campaign, "values": {}}
    if not (doc.get("values") is Dictionary):
        doc["values"] = {}
    if remove:
        doc.values.erase(key)
    else:
        doc.values[key] = v
    DirAccess.make_dir_recursive_absolute(CAMPAIGNS)
    var f := FileAccess.open(campaign_path(), FileAccess.WRITE)
    if f == null:
        return {"ok": false, "detail": "cannot write %s (exported games keep tuning read-only)" % campaign_path()}
    f.store_string(JSON.stringify(doc, " ", true))
    f.close()
    reload()
    return {"ok": true, "detail": "%s = %s for %s" % [key, str(value(key)), campaign]}

static func limits_text(d: Dictionary) -> String:
    if d.has("min") and d.has("max"):
        return " from %s to %s" % [str(d.min), str(d.max)]
    return ""

## Every key with its value and whether the campaign overrides it (for the GM screen).
static func entries(prefix := "") -> Array:
    _ensure()
    var keys: Array = _defs.keys()
    keys.sort()
    var out: Array = []
    for k in keys:
        if str(k).begins_with(prefix):
            out.append({"key": k, "value": value(k), "default": _defs[k].get("value"), "overridden": _over.has(k)})
    return out
