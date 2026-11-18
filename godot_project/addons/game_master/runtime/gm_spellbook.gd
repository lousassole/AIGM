extends Node
## The player's magic on screen (docs/MAGIC.md).
## - spellbook (B): known spells with cost and chance, the resource, and Ready (the spell Q casts).
## - spellmaker (interact near a spellmaker): build a spell from effects the player knows, see its cost,
##   chance, and price, name it, and make it.
## The rules live in GMMagic; agents reach them through their own actions (cast, make_spell).

var selected := ""          # spell id selected in the spellbook
var ready_spell := ""       # the spell the cast key casts
var message := ""
var effect_choice := ""     # known effect selected in the spellmaker
var part := -1              # draft effect selected in the spellmaker
var draft := {"name": "", "delivery": "self", "shape": "", "effects": []}

func _ready() -> void:
    var ui := get_node_or_null("/root/GMUI")
    if ui == null:
        return
    ui.register_getter("spells.list", func() -> Variant: return spell_rows())
    ui.register_getter("spells.detail", func() -> Variant: return detail_text())
    ui.register_getter("spells.resource", func() -> Variant: return resource_text())
    ui.register_getter("spells.ready", func() -> Variant: return "Ready: %s (%s casts)" % [str(GMMagic.spell_of(player(), ready_spell).get("name", "nothing")), GMInput.key_text("cast_spell")])
    ui.register_getter("spells.message", func() -> Variant: return message)
    ui.register_getter("maker.known", func() -> Variant: return effect_rows())
    ui.register_getter("maker.parts", func() -> Variant: return part_rows())
    ui.register_getter("maker.summary", func() -> Variant: return summary_text())
    ui.register_action("spells_select", func(_args: Dictionary, sel: String) -> bool:
        selected = sel
        return not GMMagic.spell_of(player(), sel).is_empty())
    ui.register_action("spells_ready", func(_args: Dictionary, _sel: String) -> bool: return _say(ready_selected()))
    ui.register_action("maker_choose", func(_args: Dictionary, sel: String) -> bool:
        effect_choice = sel
        return true)
    ui.register_action("maker_part", func(_args: Dictionary, sel: String) -> bool:
        part = int(sel) if sel.is_valid_int() else -1
        return true)
    ui.register_action("maker_add", func(_args: Dictionary, _sel: String) -> bool: return _say(add_effect(effect_choice)))
    ui.register_action("maker_remove", func(_args: Dictionary, _sel: String) -> bool: return _say(remove_part()))
    ui.register_action("maker_params", func(_args: Dictionary, text: String) -> bool: return _say(set_params(text)))
    ui.register_action("maker_name", func(_args: Dictionary, text: String) -> bool:
        draft["name"] = text.strip_edges()
        return true)
    ui.register_action("maker_delivery", func(_args: Dictionary, _sel: String) -> bool: return _say(cycle("delivery")))
    ui.register_action("maker_shape", func(_args: Dictionary, _sel: String) -> bool: return _say(cycle("shape")))
    ui.register_action("maker_make", func(_args: Dictionary, _sel: String) -> bool: return _say(make()))

func player() -> Node:
    var agents := get_node_or_null("/root/GMAgents")
    var p: Variant = agents.get("player") if agents != null else null
    return p if is_instance_valid(p) else null

func _say(result: Dictionary) -> bool:
    message = str(result.get("detail", ""))
    return bool(result.get("ok", false))

## Cast the ready spell toward a point (the cast key). Picks the first known spell when none is ready.
func cast_ready(at: Vector2) -> Dictionary:
    var who := player()
    if who == null:
        return {"ok": false, "detail": ""}
    var known := GMMagic.known(who)
    if known.is_empty():
        return {"ok": false, "detail": "You know no spells."}
    if GMMagic.spell_of(who, ready_spell).is_empty():
        ready_spell = str(known[0].id)
    var result := GMMagic.cast(who, ready_spell, {"point": at})
    message = str(result.detail)
    return result

# ------------------------------------------------------------------ spellbook

func spell_rows() -> Array:
    var who := player()
    var module := GMMagic.module_for(who)
    var res := GMMagic.resource(who)
    var out: Array = []
    for s in GMMagic.known(who):
        var color := str(GMMagic.school(module, str(s.school)).get("color", ""))
        out.append({"id": str(s.id), "text": "%s%s   %s %s   %s%%" % ["> " if str(s.id) == ready_spell else "", str(s.name), GMMagic._num(float(s.cost)),
            str(res.get("name", "")), GMMagic._num(float(s.chance))], "color": color})
    return out

func detail_text() -> String:
    var who := player()
    var spell := GMMagic.spell_of(who, selected)
    if spell.is_empty():
        return "Select a spell."
    return "\n".join(describe(who, spell))

## Lines describing a spell: delivery, shape, each effect with its parameters, and its tags.
static func describe(who: Node, spell: Dictionary) -> Array:
    var module := GMMagic.module_for(who)
    var effects := GMMagic.effects_of(module)
    var lines: Array = [str(spell.get("name", "")), "%s%s, %s" % [str((module.get("deliveries", {}) as Dictionary).get(str(spell.get("delivery", "self")), {}).get("name", spell.get("delivery", "self"))),
        (" (%s)" % str(spell.shape)) if not str(spell.get("shape", "")).is_empty() else "", str(GMMagic.school(module, GMMagic.school_of(module, effects, spell)).get("name", ""))]]
    for x in spell.get("effects", []):
        var e := GMRules.effect(effects, str(x.get("effect", "")))
        var bits: Array = []
        var params: Dictionary = x.get("params", {}) if x.get("params") is Dictionary else {}
        for pid in params:
            var v: Variant = params[pid]
            var spec: Dictionary = (module.get("params", {}) as Dictionary).get(pid, {})
            bits.append("%s %s%s" % [str(spec.get("name", pid)).to_lower(), "%s-%s" % [GMMagic._num(float(v[0])), GMMagic._num(float(v[-1]))] if v is Array else GMMagic._num(float(v)),
                str(spec.get("unit", ""))])
        var save: Dictionary = x.get("save", {}) if x.get("save") is Dictionary else {}
        lines.append("  %s: %s%s" % [str(e.get("name", x.get("effect", ""))), ", ".join(bits), ("  (%s save, %s)" % [str(save.get("attribute", save.get("skill", ""))), str(save.get("on_save", "half"))]) if not save.is_empty() else ""])
    if bool(spell.get("concentration", false)):
        lines.append("Concentration")
    if not (spell.get("tags", []) as Array).is_empty():
        lines.append(", ".join(spell.tags))
    if not str(spell.get("description", "")).is_empty():
        lines.append(str(spell.description))
    return lines

func resource_text() -> String:
    var res := GMMagic.resource(player())
    return "" if res.is_empty() else "%s %s / %s" % [str(res.name), GMMagic._num(float(res.current)), GMMagic._num(float(res.max))]

func ready_selected() -> Dictionary:
    if GMMagic.spell_of(player(), selected).is_empty():
        return {"ok": false, "detail": "Select a spell first."}
    ready_spell = selected
    return {"ok": true, "detail": "%s is ready." % str(GMMagic.spell_of(player(), selected).get("name", selected))}

# ------------------------------------------------------------------ spellmaker

func open_maker() -> void:
    draft = {"name": "", "delivery": "self", "shape": "", "effects": []}
    part = -1
    effect_choice = ""
    message = ""
    var ui := get_node_or_null("/root/GMUI")
    if ui != null:
        ui.open_screen("spellmaker")

func effect_rows() -> Array:
    var who := player()
    var effects := GMMagic.effects_of(GMMagic.module_for(who))
    return GMMagic.known_effects(who).map(func(id: String) -> Dictionary: return {"id": id, "text": str(GMRules.effect(effects, id).get("name", id))})

func part_rows() -> Array:
    var who := player()
    var out: Array = []
    var lines := describe(who, draft.merged({"name": ""}, true)) if not (draft.effects as Array).is_empty() else []
    for i in (draft.effects as Array).size():
        out.append({"id": str(i), "text": str(lines[i + 2]).strip_edges() if lines.size() > i + 2 else str(draft.effects[i].effect)})
    return out

func add_effect(id: String) -> Dictionary:
    var module := GMMagic.module_for(player())
    if id.is_empty():
        return {"ok": false, "detail": "Choose an effect first."}
    if (draft.effects as Array).size() >= int((module.get("spellmaking", {}) as Dictionary).get("max_effects", 1)):
        return {"ok": false, "detail": "The spell holds no more effects."}
    var params := {}
    var given: Dictionary = module.get("params", {}) if module.get("params") is Dictionary else {}
    for pid in given:
        if str((given[pid] as Dictionary).get("role", "")) == "value":
            params[pid] = maxf(1.0, float((given[pid] as Dictionary).get("min", 0)))
    (draft.effects as Array).append({"effect": id, "params": params})
    part = (draft.effects as Array).size() - 1
    return {"ok": true, "detail": "Added. Type parameters such as: magnitude 5-10 duration 20 area 0"}

func remove_part() -> Dictionary:
    if part < 0 or part >= (draft.effects as Array).size():
        return {"ok": false, "detail": "Select an effect of the spell."}
    (draft.effects as Array).remove_at(part)
    part = -1
    return {"ok": true, "detail": "Removed."}

## Parameters for the selected draft effect from text: "magnitude 5-10 duration 20". Any parameter the module names.
func set_params(text: String) -> Dictionary:
    if part < 0 or part >= (draft.effects as Array).size():
        return {"ok": false, "detail": "Select an effect of the spell."}
    var words := text.strip_edges().split(" ", false)
    var params: Dictionary = (draft.effects[part] as Dictionary).get("params", {})
    var known: Dictionary = GMMagic.module_for(player()).get("params", {})
    var i := 0
    while i + 1 < words.size():
        var pid := words[i].to_lower()
        var v := words[i + 1]
        if not known.has(pid):
            return {"ok": false, "detail": "No parameter %s. These are: %s" % [pid, ", ".join(known.keys())]}
        if v.contains("-") and not v.begins_with("-"):
            params[pid] = [float(v.get_slice("-", 0)), float(v.get_slice("-", 1))]
        else:
            params[pid] = float(v)
        i += 2
    (draft.effects[part] as Dictionary)["params"] = params
    return {"ok": true, "detail": "Set."}

func cycle(field: String) -> Dictionary:
    var module := GMMagic.module_for(player())
    var options: Array = (module.get("deliveries" if field == "delivery" else "shapes", {}) as Dictionary).keys()
    if field == "shape":
        options.push_front("")
    if options.is_empty():
        return {"ok": false, "detail": "No choices."}
    draft[field] = options[(options.find(str(draft.get(field, ""))) + 1) % options.size()]
    return {"ok": true, "detail": "%s: %s" % [field.capitalize(), str(draft[field]) if not str(draft[field]).is_empty() else "none"]}

func summary_text() -> String:
    var who := player()
    var module := GMMagic.module_for(who)
    if module.is_empty():
        return "No magic here."
    var lines: Array = ["Name: %s" % (str(draft.name) if not str(draft.name).is_empty() else "(type a name)"),
        "Delivery: %s   Shape: %s" % [str(draft.delivery), str(draft.shape) if not str(draft.shape).is_empty() else "none"]]
    if not (draft.effects as Array).is_empty():
        var effects := GMMagic.effects_of(module)
        var caster := GMMagic.caster_names(who, module)
        var res := GMMagic.resource(who)
        lines.append("Cost %s %s   Chance %s%%   Price %s" % [GMMagic._num(GMMagic.spell_cost(module, effects, draft)), str(res.get("name", "")),
            GMMagic._num(GMMagic.chance(module, effects, draft, caster)), GMMagic._num(GMMagic.price(module, effects, draft, caster))])
        var problems := GMMagic.check_made(who, draft)
        if not problems.is_empty():
            lines.append("Problems: " + "; ".join(problems))
    return "\n".join(lines)

func make() -> Dictionary:
    var result := GMMagic.make_spell(player(), draft.duplicate(true))
    if result.ok:
        draft = {"name": "", "delivery": "self", "shape": "", "effects": []}
        part = -1
    return result
