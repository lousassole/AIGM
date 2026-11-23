extends "gm_runtime_component.gd"
class_name GMSheetComponent
## A character sheet in the game: attributes, skills, trackers, and the system's check rule.
## Effects add temporary modifiers to attributes (set_modifier); checks use the effective values.
## Rolls come from a stream seeded by the entity's save id and a saved counter, so a restore replays them.
##
## Advancement (docs/ADVANCEMENT.md): the sheet keeps its progress {xp, spent, level, points} and follows its
## system's `advancement` rules (GMAdvancement). Experience comes from successful checks, defeated foes
## (the combat component reports them), finished quests, and the GM. A raise spends points or experience.
## Raised levels and ratings change the system's derived component values (health, speed, attack); the
## difference from the sheet at spawn goes to the effects component as the permanent effect "advancement".

signal tracker_changed(tracker: String, value: float)
signal advanced(progress: Dictionary)

const SYSTEM_ROOT := "res://content/characters/systems"
static var _systems := {}

var system_id := ""
var attributes: Dictionary = {}
var skills: Dictionary = {}
var trackers: Dictionary = {}
var rule: Dictionary = {}
var skill_attributes: Dictionary = {}
var _modifiers: Dictionary = {}  # source -> {attribute: add}
var _rolls := 0
var level := 0
var archetype := ""
var numbers: Dictionary = {}
var progress: Dictionary = {}
var pending: Array = []          # raises waiting for the GM (approval "gm"): [{kind, id, by}]
var _baseline: Dictionary = {}   # component values derived from the sheet as it spawned
var known_items: Array = []      # affix and unique ids this character has identified before (docs/ITEMS.md)
var spells: Array = []           # spell ids the character knows (docs/MAGIC.md)
var proficiencies: Dictionary = {}  # {saves, weapons, armor} (docs/COMBAT.md)
var exercise: Dictionary = {}    # skill -> practice toward its next rank (docs/PROGRESSION.md)
var needs: Dictionary = {}       # need id -> value, _at (game minutes), _level_<id> (docs/NEEDS.md)
var crafting: Dictionary = {}    # {ingredients: {base: [effects known]}, enchantments: [effects]} (docs/CRAFTING.md)
var spellbook: Dictionary = {}   # spells the character made: id -> definition
var concentrating := ""          # the concentration spell it holds, or ""
var held_effects: Array = []     # [{target: WeakRef, id}] the concentration spell keeps up (not saved)
var cast_ready_at := 0.0         # engine seconds when it may cast again
var _regen_left := 0.0

func initialize(owner_entity: Node, values: Dictionary) -> void:
    super.initialize(owner_entity, values)
    system_id = str(config.get("system_id", ""))
    attributes = (config.get("attributes", {}) as Dictionary).duplicate(true)
    skills = (config.get("skills", {}) as Dictionary).duplicate(true)
    trackers = (config.get("trackers", {}) as Dictionary).duplicate(true)
    rule = (config.get("checks", {}) as Dictionary).duplicate(true)
    skill_attributes = (config.get("skill_attributes", {}) as Dictionary).duplicate(true)
    rule["_skill_names"] = skill_attributes.keys()
    level = maxi(1, int(setting("level")))
    archetype = str(config.get("archetype", ""))
    numbers = (config.get("numbers", {}) as Dictionary).duplicate(true) if config.get("numbers") is Dictionary else {}
    progress = (config.get("progress", {}) as Dictionary).duplicate(true) if config.get("progress") is Dictionary else GMAdvancement.new_state(level)
    progress["level"] = level
    _baseline = GMAdvancement.derive(system(), attributes, skills, level, numbers, trackers).components
    known_items = (config.get("known_items", []) as Array).duplicate() if config.get("known_items") is Array else []
    spells = (config.get("spells", []) as Array).duplicate() if config.get("spells") is Array else []
    proficiencies = (config.get("proficiencies", {}) as Dictionary).duplicate(true) if config.get("proficiencies") is Dictionary else {}
    exercise = (config.get("exercise", {}) as Dictionary).duplicate() if config.get("exercise") is Dictionary else {}
    crafting = (config.get("crafting", {}) as Dictionary).duplicate(true) if config.get("crafting") is Dictionary else {}
    needs = (config.get("needs", {}) as Dictionary).duplicate(true) if config.get("needs") is Dictionary else {}
    spellbook = (config.get("spellbook", {}) as Dictionary).duplicate(true) if config.get("spellbook") is Dictionary else {}
    var magical := not GMRules.for_system(system_id, "magic").is_empty()
    set_physics_process(magical)
    if magical:
        GMMagic.ensure_resource(self)
        _hook_health.call_deferred()

## Damage while concentrating calls a check (GMMagic.on_damaged).
func _hook_health() -> void:
    var health := GMItemDatabase._comp(entity, "health") if is_instance_valid(entity) else null
    if health != null and not health.event_emitted.is_connected(_on_body_event):
        health.event_emitted.connect(_on_body_event)

func _on_body_event(event_name: StringName, payload: Dictionary) -> void:
    if event_name == &"damaged" and not concentrating.is_empty():
        GMMagic.on_damaged(self, float(payload.get("amount", 0.0)))

## The magic resource recovers once a second (resource.regen).
func _physics_process(delta: float) -> void:
    if not initialized:
        return
    _regen_left -= delta
    if _regen_left <= 0.0:
        var step := GMTuning.number("magic.regen_seconds")
        _regen_left += step
        GMMagic.regenerate(self, step)

## The sheet system's definition (content/characters/systems/<id>.json), read once.
func system() -> Dictionary:
    return load_system(system_id)

static func load_system(id: String) -> Dictionary:
    if not _systems.has(id):
        var path := SYSTEM_ROOT.path_join(id + ".json")
        var data: Variant = GMFileUtil.read_json(path) if FileAccess.file_exists(path) and not id.contains("/") else null
        _systems[id] = data if data is Dictionary else {}
    return _systems[id]

## Sheet component values for a character: the system's trackers start, the archetype's numbers, the checks.
static func values_for(system_id_value: String, archetype_id: String, level_value: int, attrs: Dictionary, skill_values: Dictionary) -> Dictionary:
    var sys := load_system(system_id_value)
    var nums := {}
    var known: Array = []
    var profs := {}
    for a in sys.get("archetypes", []):
        if str(a.get("id", "")) == archetype_id and a.get("numbers") is Dictionary:
            nums = (a.numbers as Dictionary).duplicate(true)
        if str(a.get("id", "")) == archetype_id and a.get("spells") is Array:
            known = (a.spells as Array).duplicate()
        if str(a.get("id", "")) == archetype_id and a.get("proficiencies") is Dictionary:
            profs = (a.proficiencies as Dictionary).duplicate(true)
    var tracks := {}
    for t in sys.get("trackers", []):
        tracks[str(t.id)] = float(t.get("start", 0)) if not t.has("start_formula") else GMAdvancement.evaluate(str(t.start_formula), attrs)
    var links := {}
    for sk in sys.get("skills", []):
        links[str(sk.id)] = str(sk.get("attribute", ""))
    return {"system_id": system_id_value, "attributes": attrs.duplicate(true), "skills": skill_values.duplicate(true), "trackers": tracks,
        "checks": (sys.get("checks", {}) as Dictionary).duplicate(true), "skill_attributes": links, "level": level_value,
        "archetype": archetype_id, "numbers": nums, "spells": known, "proficiencies": profs}

## The player's starting sheet (content/characters/player.json) as component values.
static func player_values(path := "res://content/characters/player.json") -> Dictionary:
    var data: Variant = GMFileUtil.read_json(path) if FileAccess.file_exists(path) else null
    if not (data is Dictionary):
        return {}
    var out := values_for(str(data.get("system_id", "")), str(data.get("archetype", "")), int(data.get("level", 1)),
        data.get("attributes", {}) if data.get("attributes") is Dictionary else {}, data.get("skills", {}) if data.get("skills") is Dictionary else {})
    for sp in (data.get("spells", []) if data.get("spells") is Array else []):
        if not (out.spells as Array).has(str(sp)):
            (out.spells as Array).append(str(sp))
    return out

func rules() -> Dictionary:
    return system().get("advancement", {}) if system().get("advancement") is Dictionary else {}

## Experience from a source the system rewards ("quest", "foe", "check"), times scale. Returns the amount.
func award(source: String, scale := 1.0, why := "") -> float:
    var amount := float((rules().get("awards", {}) as Dictionary).get(source, 0.0)) * scale
    if amount > 0.0:
        gain_xp(amount, why if not why.is_empty() else source)
    return amount

## Add experience directly (the GM, or award). Levels rise as thresholds pass and grant points.
func gain_xp(amount: float, why := "") -> Dictionary:
    if amount <= 0.0 or rules().is_empty():
        return {}
    var r := GMAdvancement.award(rules(), progress, amount)
    progress = r.state
    var gained: Dictionary = r.gained
    emit_event(&"experience_gained", {"amount": amount, "why": why.left(GMTuning.integer("sheets.note_max")), "xp": progress.xp, "level": progress.level})
    if int(gained.levels) > 0:
        level = int(progress.level)
        emit_event(&"level_up", {"level": level, "attribute_points": gained.attribute, "skill_points": gained.skill})
        _refresh()
    mark_changed()
    advanced.emit(progress_summary())
    return gained

## Raise an attribute or skill by one. `by` is player, agent, or gm. With approval "gm", an agent's raise
## waits for the GM (decide). Returns {ok, detail, pending?}.
func raise_rating(kind: String, id: String, by := "player") -> Dictionary:
    var check_result := GMAdvancement.raise_check(system(), {"attributes": attributes, "skills": skills, "archetype": archetype}, progress, kind, id)
    if not check_result.ok:
        return check_result
    if by == "agent" and str(rules().get("approval", "auto")) == "gm":
        if pending.size() >= GMTuning.integer("sheets.max_pending"):
            return {"ok": false, "detail": "eight raises already wait for the GM"}
        pending.append({"kind": kind, "id": id, "by": by})
        mark_changed()
        emit_event(&"advance_requested", {"kind": kind, "id": id})
        return {"ok": true, "detail": "asked the GM: %s" % check_result.detail, "pending": true}
    progress = GMAdvancement.pay(rules(), progress, kind, float(check_result.cost))
    if kind == "attribute":
        attributes[id] = int(check_result.new)
    else:
        skills[id] = int(check_result.new)
    _refresh()
    mark_changed()
    emit_event(&"advanced", {"kind": kind, "id": id, "value": int(check_result.new), "by": by})
    advanced.emit(progress_summary())
    return {"ok": true, "detail": check_result.detail}

## The GM approves or rejects a waiting raise. Approval re-checks the cost: the points may be gone.
func decide(index: int, approve: bool) -> Dictionary:
    if index < 0 or index >= pending.size():
        return {"ok": false, "detail": "no such waiting raise"}
    var item: Dictionary = pending.pop_at(index)
    mark_changed()
    if not approve:
        emit_event(&"advance_rejected", {"kind": item.kind, "id": item.id})
        return {"ok": true, "detail": "rejected %s %s" % [item.kind, item.id]}
    return raise_rating(str(item.kind), str(item.id), "gm")

## What the agent and the character screen show.
func progress_summary() -> Dictionary:
    var next := GMAdvancement.next_level_xp(rules(), level)
    return {"model": str(rules().get("model", "")), "level": level, "xp": progress.get("xp", 0.0), "spent": progress.get("spent", 0.0),
        "next_level_xp": next if next >= 0.0 else null, "points": (progress.get("points", {}) as Dictionary).duplicate(),
        "pending": pending.duplicate(true)}

## Put the difference between derived component values now and at spawn into the "advancement" effect.
func _refresh() -> void:
    var runtime: Node = entity.get_node_or_null("RuntimeComponents") if is_instance_valid(entity) else null
    var effects: Node = runtime.get_component_by_type("effects") if runtime != null else null
    if effects == null:
        return
    var now: Dictionary = GMAdvancement.derive(system(), attributes, skills, level, numbers, trackers).components
    var mods := {}
    for target in now:
        var delta := float(now[target]) - float(_baseline.get(target, now[target]))
        if absf(delta) > 0.0001:
            mods[target] = {"add": delta}
    if mods.is_empty():
        effects.remove_effect("advancement", false)
    else:
        effects.add_effect({"id": "advancement", "name": "Experience", "kind": "status", "source": "advancement", "modifiers": mods})

func attribute(id: String) -> float:
    var value := float(attributes.get(id, 0))
    for source in _modifiers:
        value += float(_modifiers[source].get(id, 0))
    
    # Add additive gear bonuses from GMInventoryComponent
    var inv: GMInventoryComponent = entity.get_node_or_null("RuntimeComponents").get_component_by_type("inventory") as GMInventoryComponent if is_instance_valid(entity) else null
    if inv != null:
        value += inv.get_total_modifier(id)
        
    return value

func effective_attributes() -> Dictionary:
    var out := {}
    for id in attributes:
        out[id] = attribute(id)
    return out

## Effects call this; an empty dictionary removes the source's modifiers.
func set_modifier(source: String, adds: Dictionary) -> void:
    if adds.is_empty():
        _modifiers.erase(source)
    else:
        _modifiers[source] = adds.duplicate()

func adjust_tracker(id: String, delta: float) -> float:
    if not trackers.has(id):
        return 0.0
    trackers[id] = float(trackers[id]) + delta
    mark_changed()
    tracker_changed.emit(id, trackers[id])
    emit_event(&"tracker_changed", {"tracker": id, "value": trackers[id]})
    return trackers[id]

func _rng() -> RandomNumberGenerator:
    var rng := RandomNumberGenerator.new()
    rng.seed = ("%s|%s|%d" % [system_id, str(entity.get_meta("gm_save_id", entity.name)) if is_instance_valid(entity) else "", _rolls]).hash()
    _rolls += 1
    mark_changed()
    return rng

## Resolve a check for this character and publish check.made. Without a skill, the attribute alone.
func check(spec: Dictionary) -> Dictionary:
    var adjust := GMCombatRules.check_adjust(self, spec)  # proficient saves and conditions (docs/COMBAT.md)
    var by_tool := GMItemDatabase.tool_bonus(entity, str(spec.get("skill", ""))) if not str(spec.get("skill", "")).is_empty() and not bool(spec.get("save", false)) else 0.0
    spec = spec.merged({"bonus": float(spec.get("bonus", 0)) + float(adjust.bonus) + by_tool, "edge": int(adjust.edge)}, true)
    var result := GMDice.check(rule, effective_attributes(), skills, spec, _rng())
    if bool(adjust.fail) and not result.has("error"):
        result["success"] = false
        result["text"] = "%s (fails outright: condition)" % str(result.get("text", ""))
    if not result.has("error") and not str(spec.get("skill", "")).is_empty():
        GMProgression.used(self, "check", str(spec.skill), {"success": 1.0 if bool(result.get("success", false)) else 0.0,
            "dc": float(result.get("target", 0.0)), "margin": float(result.get("margin", 0.0))})
    if not result.has("error"):
        emit_event(&"check_made", {"check": result.check, "success": result.success, "margin": result.margin, "text": result.text})
        if bool(result.success):
            award("check", 1.0, "succeeded at %s" % result.check)
    return result

## Opposed check against another sheet: higher score wins, ties go to the defender (other).
func opposed(spec: Dictionary, other: GMSheetComponent, other_spec: Dictionary) -> Dictionary:
    var mine := GMDice.check(rule, effective_attributes(), skills, spec.merged({"dc": -1e9, "difficulty": 0}, true), _rng())
    var theirs := GMDice.check(other.rule, other.effective_attributes(), other.skills, other_spec.merged({"dc": -1e9, "difficulty": 0}, true), other._rng())
    if mine.has("error") or theirs.has("error"):
        return {"error": str(mine.get("error", theirs.get("error", "")))}
    var won: bool = float(mine.score) > float(theirs.score)
    var out := {"won": won, "mine": mine, "theirs": theirs, "text": "%s %s vs %s %s: %s" % [mine.check, str(mine.score), theirs.check, str(theirs.score), "win" if won else "loss"]}
    emit_event(&"check_made", {"check": mine.check, "success": won, "opposed": true, "text": out.text})
    return out

## Remember item properties once identified, so the same properties are recognized on sight later.
func learn_items(ids: Array) -> void:
    var added := false
    for id in ids:
        if not known_items.has(str(id)):
            known_items.append(str(id))
            added = true
    if added:
        mark_changed()

func capture_state() -> Dictionary:
    return {"attributes": attributes.duplicate(true), "skills": skills.duplicate(true), "trackers": trackers.duplicate(true), "rolls": _rolls,
        "level": level, "progress": progress.duplicate(true), "pending": pending.duplicate(true), "known_items": known_items.duplicate(),
        "spells": spells.duplicate(), "spellbook": spellbook.duplicate(true), "concentrating": concentrating, "exercise": exercise.duplicate(), "crafting": crafting.duplicate(true), "needs": needs.duplicate(true)}

func restore_state(state: Dictionary) -> void:
    attributes = (state.get("attributes", attributes) as Dictionary).duplicate(true)
    skills = (state.get("skills", skills) as Dictionary).duplicate(true)
    trackers = (state.get("trackers", trackers) as Dictionary).duplicate(true)
    _rolls = int(state.get("rolls", _rolls))
    level = int(state.get("level", level))
    progress = (state.get("progress", progress) as Dictionary).duplicate(true) if state.get("progress") is Dictionary else progress
    pending = (state.get("pending", []) as Array).duplicate(true) if state.get("pending") is Array else []
    known_items = (state.get("known_items", []) as Array).duplicate() if state.get("known_items") is Array else []
    spells = (state.get("spells", spells) as Array).duplicate() if state.get("spells") is Array else spells
    spellbook = (state.get("spellbook", spellbook) as Dictionary).duplicate(true) if state.get("spellbook") is Dictionary else spellbook
    concentrating = ""  # held effects do not survive a reload; the spell ends
    exercise = (state.get("exercise", exercise) as Dictionary).duplicate() if state.get("exercise") is Dictionary else exercise
    crafting = (state.get("crafting", crafting) as Dictionary).duplicate(true) if state.get("crafting") is Dictionary else crafting
    needs = (state.get("needs", needs) as Dictionary).duplicate(true) if state.get("needs") is Dictionary else needs
    mark_changed()
