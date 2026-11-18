extends Node
## Canon and the player's journal (see docs/RETCONS.md).
## Canon: overrides in <canon_root>/state.json, written by mcp_server/retcon.py when the GM approves a
## retcon. Canon sits outside checkpoints, so restoring a checkpoint never undoes a retcon.
## Canon is read at startup and on every save and load (save slots and checkpoints), never by polling,
## so the world only shifts across a save or load boundary.
## Journal: the player's notes, captured by the "journal" checkpoint provider. Notes written before a
## retcon come back on reload and disagree with the world. That disagreement is the point.

signal canon_changed(key: String, old_value: Variant, new_value: Variant, retcon_id: String)
signal journal_changed

var canon_root: String = default_root(OS.has_feature("editor"))
## Accessibility: when true, every retcon is announced openly instead of passing silently.
var reality_anchor := false
var journal_limit := 0  # canon.journal_limit, set at start

var _values: Dictionary = {}
var _defaults: Dictionary = {}
var _version := -1
var _journal: Array = []
var _fallback_old: Dictionary = {}  # original values of overrides that later left canon

static func default_root(editor: bool) -> String:
    return "res://content/canon" if editor else "user://content/canon"

func _ready() -> void:
    journal_limit = GMTuning.integer("canon.journal_limit")
    reload(false)
    var checkpoints := get_node_or_null("/root/GMCheckpoints")
    if checkpoints != null:
        checkpoints.register_provider("journal", _capture_journal, _restore_journal, _validate_journal)
    var saves := get_node_or_null("/root/GMSaves")
    if saves != null:
        saves.save_completed.connect(func(_path: String) -> void: reload(true))
        saves.load_completed.connect(func(_path: String) -> void: reload(true))
    if checkpoints != null:
        checkpoints.checkpoint_completed.connect(func(_info: Dictionary) -> void: reload(true))
        checkpoints.checkpoint_restored.connect(func(_info: Dictionary) -> void: reload(true))
    var ui := get_node_or_null("/root/GMUI")
    if ui != null:
        ui.register_getter("canon.journal.list", func() -> Variant:
            var items: Array = []
            for i in range(_journal.size() - 1, -1, -1):
                items.append({"id": str(i), "text": str(_journal[i].text)})
            return items)

func _read(path: String) -> Variant:
    if not FileAccess.file_exists(path):
        return null
    var parser := JSON.new()
    return parser.data if parser.parse(FileAccess.get_file_as_string(path)) == OK else null

## Re-read canon. Returns true when the canon version changed. Emits canon_changed per changed key.
func reload(emit_changes := true) -> bool:
    var texts: Variant = _read(canon_root.path_join("texts.json"))
    _defaults = (texts as Dictionary).get("texts", {}) if texts is Dictionary else {}
    var data: Variant = _read(canon_root.path_join("state.json"))
    var version := int((data as Dictionary).get("version", 0)) if data is Dictionary else 0
    if version == _version:
        return false
    var incoming: Dictionary = (data as Dictionary).get("values", {}) if data is Dictionary else {}
    var pending: Array = []
    if emit_changes:
        var keys := _values.keys()
        for key in incoming:
            if not keys.has(key):
                keys.append(key)
        for key in keys:
            var before: Variant = _current(key, _values)
            var after: Variant = _current(key, incoming)
            if str(before) != str(after):
                pending.append([str(key), before, after, str((incoming.get(key, {}) as Dictionary).get("retcon", ""))])
    for key in _values:
        if not incoming.has(key) and _values[key] is Dictionary:
            _fallback_old[key] = _values[key].get("old")
    # Store first, then emit, so listeners that call text() already see the new canon.
    _values = incoming
    _version = version
    for change in pending:
        canon_changed.emit(change[0], change[1], change[2], change[3])
        if reality_anchor:
            _announce(change[1], change[2], change[3])
    return true

func _current(key: String, values: Dictionary) -> Variant:
    if values.has(key) and values[key] is Dictionary:
        return values[key].get("value")
    if key.begins_with("text.") and _defaults.has(key.substr(5)):
        return _defaults[key.substr(5)]
    if _values.has(key) and _values[key] is Dictionary:
        return _values[key].get("old")  # a key that leaves canon falls back to its original value
    if _fallback_old.has(key):
        return _fallback_old[key]
    return null

func _announce(before: Variant, after: Variant, rid: String) -> void:
    var director := get_node_or_null("/root/GMDirector")
    if director != null:
        director.create_announcement("The record has changed: \"%s\" is now \"%s\"." % [str(before), str(after)], "canon", {"retcon": rid})

## Canonical game text for a key in content/canon/texts.json.
func text(key: String, fallback := "") -> String:
    var full := key if key.begins_with("text.") else "text." + key
    var value: Variant = _current(full, _values)
    return str(value) if value != null else fallback

## Canonical name of a lore entity, or the fallback when no retcon touched it.
func lore_name(entity_id: String, fallback := "") -> String:
    var value: Variant = _current("lore.%s.name" % entity_id, _values)
    return str(value) if value != null else fallback

func canon_version() -> int:
    return _version

# ------------------------------------------------------------------------ journal

func note(entry_text: String) -> void:
    var clean := entry_text.strip_edges().left(GMTuning.integer("canon.entry_max"))
    if clean.is_empty():
        return
    _journal.append({"text": clean, "tick": int(Time.get_ticks_msec() / 1000)})
    while _journal.size() > journal_limit:
        _journal.pop_front()
    journal_changed.emit()

func journal() -> Array:
    return _journal.duplicate(true)

func clear_journal() -> void:
    _journal.clear()
    journal_changed.emit()

func _capture_journal() -> Dictionary:
    return {"entries": _journal.duplicate(true)}

func _validate_journal(data: Dictionary) -> bool:
    if not (data.get("entries") is Array):
        return false
    for entry in data.entries:
        if not (entry is Dictionary) or not ((entry as Dictionary).get("text") is String):
            return false
    return true

func _restore_journal(data: Dictionary) -> bool:
    _journal = (data.entries as Array).duplicate(true)
    journal_changed.emit()
    return true
