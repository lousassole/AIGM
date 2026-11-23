extends Node
## GMNeeds: survival needs (docs/NEEDS.md). A sheet system's `needs` rules module lists needs (hunger, thirst,
## fatigue) that rise each game hour by `rate` (names: attributes, skills, level, tool_<function>, working,
## near_fire) and change by `rest_rate` while resting. Each need passes levels; a level may add attribute
## modifiers and a condition (an effect "need:<id>") and hurt by `damage` per game hour. Food items (a `food`
## block) lower needs; raw or spoiled food may sicken. Needs apply to the player, or to everyone with
## applies_to "all". The HUD shows them; agents see them in their state.

var _since := 0.0

func _ready() -> void:
    var ui := get_node_or_null("/root/GMUI")
    if ui != null:
        ui.register_getter("needs.status", func() -> Variant: return status_text())

func player() -> Node:
    var agents := get_node_or_null("/root/GMAgents")
    var p: Variant = agents.get("player") if agents != null else null
    return p if is_instance_valid(p) else null

static func _sheet(node: Node) -> GMSheetComponent:
    return GMItemDatabase._comp(node, "sheet") as GMSheetComponent if is_instance_valid(node) else null

## The needs module of a character's sheet system, or {} (absent or switched off).
static func module_for(node: Node) -> Dictionary:
    var sheet := _sheet(node)
    var m := GMRules.for_system(sheet.system_id, "needs") if sheet != null else {}
    return m if not m.is_empty() and bool(m.get("enabled", true)) else {}

func applies(node: Node) -> bool:
    var m := module_for(node)
    return not m.is_empty() and (str(m.get("applies_to", "player")) == "all" or node == player())

static func now() -> float:
    var clock := (Engine.get_main_loop() as SceneTree).root.get_node_or_null("GMClock")
    return float(clock.get("minutes")) if clock != null else 0.0

static func _ensure(sheet: GMSheetComponent, module: Dictionary) -> void:
    for n in module.get("needs", []):
        if not sheet.needs.has(str(n.id)):
            sheet.needs[str(n.id)] = float(n.get("start", 0))
    if not sheet.needs.has("_at"):
        sheet.needs["_at"] = now()

func _names(node: Node) -> Dictionary:
    var names := GMItemDatabase._names(node, {})
    names.erase("item_level")
    var work := get_node_or_null("/root/GMWork")
    names["working"] = 1.0 if work != null and (work.jobs as Dictionary).has(str(node.get_meta("gm_save_id", node.name))) else 0.0
    names["near_fire"] = 1.0 if work != null and work._near_tag(node, "fire") else 0.0
    names["near_bed"] = 1.0 if work != null and work._near_tag(node, "bed") else 0.0
    return names

func _process(delta: float) -> void:
    _since += delta
    if _since < GMTuning.number("needs.tick_seconds"):
        return
    _since = 0.0
    for node in get_tree().get_nodes_in_group("gm_persistent") + ([player()] if is_instance_valid(player()) else []):
        if is_instance_valid(node) and applies(node):
            update(node)

## Bring a character's needs up to the game clock (awake rates).
func update(node: Node) -> void:
    var sheet := _sheet(node)
    var module := module_for(node)
    if sheet == null or module.is_empty():
        return
    _ensure(sheet, module)
    var hours := (now() - float(sheet.needs._at)) / 60.0
    if hours > 0.0:
        apply_hours(node, hours, "awake")
    else:
        sheet.needs["_at"] = now()

## Pass `hours` of game time in a mode (awake, rest): needs change, and levels that hurt do.
func apply_hours(node: Node, hours: float, mode := "awake") -> void:
    var sheet := _sheet(node)
    var module := module_for(node)
    if sheet == null or module.is_empty():
        return
    _ensure(sheet, module)
    var names := _names(node)
    var hurt := 0.0
    for n in module.get("needs", []):
        var id := str(n.id)
        var rate := GMAdvancement.evaluate(str(n.get("rest_rate" if mode == "rest" else "rate", "0")), names)
        sheet.needs[id] = clampf(float(sheet.needs[id]) + rate * hours, 0.0, float(n.get("max", 100)))
        var lv := level_of(n, float(sheet.needs[id]))
        if lv.has("damage"):
            hurt += maxf(0.0, GMAdvancement.evaluate(str(lv.damage), names)) * hours
    sheet.needs["_at"] = now()
    sheet.mark_changed()
    refresh(node)
    var health := GMItemDatabase._comp(node, "health") as GMHealthComponent
    if hurt > 0.0 and health != null:
        health.apply_damage(hurt, &"need")

## The highest level a need has reached, or {}.
static func level_of(need: Dictionary, value: float) -> Dictionary:
    var out := {}
    for lv in need.get("levels", []):
        if value >= float(lv.at):
            out = lv
    return out

## Put each need's level effect on the character, and report level changes (need_changed).
func refresh(node: Node) -> void:
    var sheet := _sheet(node)
    var fx := GMItemDatabase._comp(node, "effects") as GMEffectsComponent
    var module := module_for(node)
    if sheet == null or module.is_empty():
        return
    for n in module.get("needs", []):
        var id := str(n.id)
        var lv := level_of(n, float(sheet.needs.get(id, 0.0)))
        var name := str(lv.get("name", ""))
        if str(sheet.needs.get("_level_%s" % id, "")) == name:
            continue
        sheet.needs["_level_%s" % id] = name
        if fx != null:
            fx.remove_effect("need:%s" % id, false)
            if not lv.is_empty() and (lv.has("modifiers") or lv.has("condition")):
                var e := {"id": "need:%s" % id, "name": name, "kind": "debuff", "duration": 0.0, "source": "need",
                    "modifiers": (lv.get("modifiers", {}) as Dictionary).duplicate(true)}
                if lv.has("condition"):
                    e["condition"] = str(lv.condition)
                fx.add_effect(e)
        sheet.emit_event(&"need_changed", {"need": id, "level": name, "value": snappedf(float(sheet.needs[id]), 0.1)})

## Raise (positive) or lower (negative) a need now.
func change(node: Node, id: String, amount: float) -> void:
    var sheet := _sheet(node)
    var module := module_for(node)
    if sheet == null or module.is_empty():
        return
    _ensure(sheet, module)
    for n in module.get("needs", []):
        if str(n.id) == id:
            sheet.needs[id] = clampf(float(sheet.needs[id]) + amount, 0.0, float(n.get("max", 100)))
    sheet.mark_changed()
    refresh(node)

# ------------------------------------------------------------------ food

## Whether a food item has spoiled.
static func spoiled(item: Dictionary) -> bool:
    return item.has("fresh_until") and now() > float(item.fresh_until)

## Stamp food with when it spoils, and keep fresh and older food in separate stacks (GMItemDatabase.receive calls this).
static func stamp(item: Dictionary) -> void:
    var hours := float((item.get("food", {}) as Dictionary).get("spoils_hours", 0))
    if hours > 0.0 and not item.has("fresh_until"):
        item["fresh_until"] = now() + hours * 60.0
        item["stack_key"] = "fresh:%d" % int(float(item.fresh_until) / 60.0)

## Eat or drink a food item (GMItemDatabase.use calls this): needs fall, and raw or spoiled food may sicken.
func eat(node: Node, item: Dictionary, consume := true) -> Dictionary:
    var inv := GMItemDatabase._comp(node, "inventory")
    var sheet := _sheet(node)
    if inv == null:
        return {"ok": false, "detail": "You cannot eat that."}
    var food: Dictionary = item.food
    update(node)
    var eased: Array = []
    for k in food:
        if not ["spoils_hours", "sick", "rotten"].has(str(k)):
            change(node, str(k), -float(food[k]))
            eased.append(str(k))
    var rot := spoiled(item)
    var risk: Dictionary = food.get("rotten", {}) if rot and food.get("rotten") is Dictionary else (food.get("sick", {}) if food.get("sick") is Dictionary else {})
    var sick := false
    var rng := sheet._rng() if sheet != null else RandomNumberGenerator.new()
    var fx := GMItemDatabase._comp(node, "effects") as GMEffectsComponent
    if not risk.is_empty() and fx != null and rng.randf() * 100.0 < float(risk.get("chance", 0)):
        var clock := get_node_or_null("/root/GMClock")
        var rate := maxf(0.01, float(clock.get("minutes_per_second")) if clock != null else 1.0)
        fx.add_effect({"id": "food:%s" % str(risk.condition), "name": "Sick", "kind": "debuff", "duration": float(risk.get("hours", 1)) * 60.0 / rate,
            "source": "food", "condition": str(risk.condition)})
        sick = true
    if consume:
        inv.emit_event(&"item_used", {"uid": str(item.get("uid", "")), "name": str(item.get("name", "")), "effect": "food"})
        inv.consume(str(item.get("uid", item.get("id", ""))))
    return {"ok": true, "detail": "You eat %s%s%s." % [str(item.get("name", "")), " (spoiled)" if rot else "", "; it makes you sick" if sick else ""], "sick": sick}

# ------------------------------------------------------------------ views

## {need: {value, max, level}} for agents and screens.
func summary(node: Node) -> Dictionary:
    var sheet := _sheet(node)
    var module := module_for(node)
    if sheet == null or module.is_empty():
        return {}
    _ensure(sheet, module)
    var out := {}
    for n in module.get("needs", []):
        var v := float(sheet.needs.get(str(n.id), 0.0))
        out[str(n.id)] = {"value": snappedf(v, 0.1), "max": float(n.get("max", 100)), "level": str(level_of(n, v).get("name", ""))}
    return out

func status_text() -> String:
    var who := player()
    var menu := get_node_or_null("/root/GMMenu")
    if not is_instance_valid(who) or not applies(who) or (menu != null and not bool(menu.value("show_needs"))):
        return ""
    var module := module_for(who)
    var parts: Array = []
    var s := summary(who)
    for n in module.get("needs", []):
        var row: Dictionary = s.get(str(n.id), {})
        parts.append("%s %d%s" % [str(n.get("name", n.id)), int(row.get("value", 0)), " (%s)" % row.level if not str(row.get("level", "")).is_empty() else ""])
    return "   ".join(parts)

## The player's starting kit from content/characters/player.json `kit`: [{base, count}].
static func give_kit(node: Node) -> void:
    var data: Variant = GMFileUtil.read_json("res://content/characters/player.json")
    var items_module := GMCrafting.items_module_for(node)
    if not (data is Dictionary) or items_module.is_empty():
        return
    for k in (data as Dictionary).get("kit", []):
        var item := GMItemDatabase.generate(items_module, GMTuning.integer("items.max_level"), "kit:%s" % str(k.get("base", "")), str(k.get("base", "")), [], "common")
        if not item.is_empty():
            item["count"] = int(k.get("count", 1))
            GMItemDatabase.receive(node, item)
