extends Resource
class_name GMLootTable

## Deterministic weighted loot selection. Entries use {id, weight, min_count, max_count, item}, or
## {id, weight, min_count?, max_count?, generate: {module?, base?, kinds?, tier?, item_level?}} to make an
## item from an items rules module (docs/ITEMS.md). context: {module (an items module), item_level,
## seed_text}; without a module the player's system's items module is used.
static func roll(entries: Array, seed_value: int = 0, rolls: int = 1, context: Dictionary = {}) -> Array[Dictionary]:
    var rng := RandomNumberGenerator.new()
    rng.seed = seed_value if seed_value != 0 else randi()
    var results: Array[Dictionary] = []
    for roll_index in range(maxi(0, rolls)):
        var total := 0.0
        for entry in entries:
            if entry is Dictionary:
                total += maxf(0.0, float(entry.get("weight", 0.0)))
        if total <= 0.0:
            continue
        var choice := rng.randf() * total
        var selected: Dictionary = {}
        for entry in entries:
            if not entry is Dictionary:
                continue
            choice -= maxf(0.0, float(entry.get("weight", 0.0)))
            if choice <= 0.0:
                selected = entry
                break
        if selected.is_empty():
            continue
        var item: Dictionary = selected.get("item", {}).duplicate(true)
        if selected.get("generate") is Dictionary:
            item = _generated(selected.generate, context, "%s:%d" % [str(context.get("seed_text", seed_value)), roll_index])
            if item.is_empty():
                continue
        if item.is_empty():
            item = {"id": str(selected.get("id", "unknown"))}
        var low := maxi(1, int(selected.get("min_count", 1)))
        var high := maxi(low, int(selected.get("max_count", low)))
        var count := rng.randi_range(low, high)
        if not item.has("uid") or bool(item.get("stack", false)):
            item["count"] = count
        results.append(item)
    return results

static func _generated(spec: Dictionary, context: Dictionary, seed_text: String) -> Dictionary:
    var module: Dictionary = GMRules.module("items", str(spec.module)) if spec.has("module") else context.get("module", {})
    if module.is_empty():
        module = GMRules.for_system(str(GMSheetComponent.player_values().get("system_id", "")), "items")
    var level := int(context.get("item_level", spec.get("item_level", 1)))
    return GMItems.generate(module, level, seed_text, str(spec.get("base", "")), spec.get("kinds", []) if spec.get("kinds") is Array else [], str(spec.get("tier", "")))
