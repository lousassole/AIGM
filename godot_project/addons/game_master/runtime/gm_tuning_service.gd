extends Node
## GMTuningService: the autoload side of GMTuning (docs/TUNING.md). It polls the campaign's tuning file and
## reloads it when its contents change, sends `changed` with the keys that moved, and serves the GM tuning
## screen (F10, debug builds). The values themselves are static in GMTuning, loaded on first use, so any
## autoload reads them before this one starts. It is the last autoload: as the first, its reference to
## GMTuning leaked the class's script at exit (Godot 4.5).

signal changed(keys: Array)

var filter := ""     # the GM screen's key prefix
var selected := ""   # the GM screen's selected key
var message := ""
var _since := 0.0

func _ready() -> void:
    _register_screen()

## The GM tuning screen (F10, debug builds): find a key, read what it means, type a value and press Enter.
func _register_screen() -> void:
    var ui := get_node_or_null("/root/GMUI")
    if ui == null:
        return
    ui.register_getter("tuning.list", func() -> Variant:
        return GMTuning.entries(filter).slice(0, GMTuning.integer("ui.tuning_rows")).map(func(e: Dictionary) -> Dictionary:
            return {"id": e.key, "text": "%s%s = %s" % ["* " if e.overridden else "", e.key, str(e.value)]}))
    ui.register_getter("tuning.detail", func() -> Variant: return detail_text())
    ui.register_getter("tuning.message", func() -> Variant: return message)
    ui.register_getter("tuning.campaign", func() -> Variant: return "Campaign: %s (* overridden)" % GMTuning.campaign)
    ui.register_action("tuning_filter", func(_args: Dictionary, text: String) -> bool:
        filter = text.strip_edges()
        return true)
    ui.register_action("tuning_select", func(_args: Dictionary, key: String) -> bool:
        selected = key
        return not GMTuning.definition(key).is_empty())
    ui.register_action("tuning_value", func(_args: Dictionary, text: String) -> bool:
        var parsed: Variant = JSON.parse_string(text) if not text.strip_edges().is_empty() else null
        var done := GMTuning.set_override(selected, parsed if parsed != null else text.strip_edges())
        message = str(done.detail)
        return bool(done.ok))
    ui.register_action("tuning_reset", func(_args: Dictionary, _sel: String) -> bool:
        var done := GMTuning.reset_override(selected)
        message = str(done.detail)
        return bool(done.ok))

func detail_text() -> String:
    var d := GMTuning.definition(selected)
    if d.is_empty():
        return "Select a value."
    var unit := (" " + str(d.unit)) if d.has("unit") else ""
    var lines := [selected, str(d.get("description", "")), "Now: %s%s" % [str(GMTuning.value(selected)), unit],
        "Default: %s" % str(d.get("value")), "Type: %s%s" % [str(d.get("type", "")), GMTuning.limits_text(d)]]
    return "\n".join(lines)

func _process(delta: float) -> void:
    if OS.is_debug_build() and InputMap.has_action("open_tuning") and Input.is_action_just_pressed("open_tuning"):
        var ui := get_node_or_null("/root/GMUI")
        if ui != null and not ui.is_open("tuning"):
            ui.open_screen("tuning")
    _since += delta
    if _since < GMTuning.number("tuning.poll_seconds"):  # the registry keeps it at 0.1 s or more
        return
    _since = 0.0
    if GMTuning.file_hash() != GMTuning.stamp:
        GMTuning.reload()

