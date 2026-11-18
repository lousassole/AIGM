extends RefCounted
class_name GMAdvancement
## Character advancement rules in the game (see docs/ADVANCEMENT.md). Pure functions over a system's
## `advancement` block and a progress state {xp, spent, level, points: {attribute, skill}}.
## Keep in step with mcp_server/advancement.py: tests/fixtures/advancement_vectors.json checks both.
## Formulas run through Expression with every value as a float, so (CON-10)/2 matches Python's division.

const FUNCS := ["floor", "ceil", "min", "max", "abs", "clamp"]
static var _regex: RegEx

static func new_state(level := 1) -> Dictionary:
    return {"xp": 0.0, "spent": 0.0, "level": level, "points": {"attribute": 0, "skill": 0}}

## Evaluate a formula. Names it uses but `names` lacks count as 0; a result that is not finite is 0.
static func evaluate(text: String, names: Dictionary) -> float:
    if _regex == null:
        _regex = RegEx.create_from_string("[A-Za-z_][A-Za-z0-9_]*")
    var keys: Array = []
    var values: Array = []
    for k in names:
        keys.append(str(k))
        values.append(float(names[k]))
    for m in _regex.search_all(text):
        var word := m.get_string()
        if not FUNCS.has(word) and not keys.has(word):
            keys.append(word)
            values.append(0.0)
    var expr := Expression.new()
    if expr.parse(text, PackedStringArray(keys)) != OK:
        return 0.0
    var out: Variant = expr.execute(values, null, false)
    if expr.has_execute_failed() or not (out is float or out is int):
        return 0.0
    var f := float(out)
    return f if is_finite(f) else 0.0

static func level_for(rules: Dictionary, xp: float) -> int:
    if str(rules.get("model", "")) != "levels":
        return 1
    var n := 0
    for t in rules.get("xp_per_level", [0]):
        if xp >= float(t):
            n += 1
    return maxi(1, n)

## Experience needed for the next level, or -1 when there is none (top level, or the spend model).
static func next_level_xp(rules: Dictionary, level: int) -> float:
    var table: Array = rules.get("xp_per_level", [])
    return float(table[level]) if str(rules.get("model", "")) == "levels" and level < table.size() else -1.0

## Add experience: {state, gained: {levels, attribute, skill}}.
static func award(rules: Dictionary, state: Dictionary, amount: float) -> Dictionary:
    var points: Dictionary = (state.get("points", {}) as Dictionary).duplicate() if state.get("points") is Dictionary else {"attribute": 0, "skill": 0}
    var out := {"xp": float(state.get("xp", 0.0)) + maxf(0.0, amount), "spent": float(state.get("spent", 0.0)), "level": int(state.get("level", 1)), "points": points}
    var gained := {"levels": 0, "attribute": 0, "skill": 0}
    var target := level_for(rules, float(out.xp))
    var per: Dictionary = rules.get("per_level", {})
    while str(rules.get("model", "")) == "levels" and int(out.level) < target:
        out.level = int(out.level) + 1
        gained.levels += 1
        gained.skill += int(per.get("skill_points", 0))
        gained.attribute += int(per.get("attribute_points", 0)) + int((per.get("attribute_points_at", {}) as Dictionary).get(str(out.level), 0))
    points["attribute"] = int(points.get("attribute", 0)) + int(gained.attribute)
    points["skill"] = int(points.get("skill", 0)) + int(gained.skill)
    return {"state": out, "gained": gained}

## The price of one raise from old to new, or -1 when that kind cannot be raised.
static func cost(rules: Dictionary, kind: String, old: float, new: float) -> float:
    var formula := str((rules.get("costs", {}) as Dictionary).get(kind, ""))
    if formula.is_empty() or formula == "<null>":
        return -1.0
    return evaluate(formula, {"new": new, "old": old})

## Whether one raise is allowed: {ok, detail, cost, currency, old, new}. system: the system's JSON;
## sheet: {attributes, skills, archetype}.
static func raise_check(system: Dictionary, sheet: Dictionary, state: Dictionary, kind: String, id: String) -> Dictionary:
    var rules: Dictionary = system.get("advancement", {}) if system.get("advancement") is Dictionary else {}
    if rules.is_empty():
        return {"ok": false, "detail": "this system has no advancement"}
    var old := 0.0
    var cap := 0.0
    if kind == "attribute":
        var found := {}
        for a in system.get("attributes", []):
            if str(a.id) == id:
                found = a
        if found.is_empty():
            return {"ok": false, "detail": "unknown attribute %s" % id}
        old = float((sheet.get("attributes", {}) as Dictionary).get(id, 0))
        cap = float(found.get("max", 0))
    elif kind == "skill":
        var known: Array = (system.get("skills", []) as Array).map(func(s: Dictionary) -> String: return str(s.id))
        if not known.has(id):
            return {"ok": false, "detail": "unknown skill %s" % id}
        old = float((sheet.get("skills", {}) as Dictionary).get(id, 0))
        cap = float(system.get("max_skill_rank", GMTuning.integer("sheets.default_max_skill_rank")))
        if str(rules.get("skill_choice", "any")) == "archetype" and old <= 0.0:
            var arch_skills: Array = []
            for a in system.get("archetypes", []):
                if str(a.get("id", "")) == str(sheet.get("archetype", "")):
                    arch_skills = a.get("skills", [])
            if not arch_skills.has(id):
                return {"ok": false, "detail": "%s is not one of the archetype's skills" % id}
    else:
        return {"ok": false, "detail": "kind must be attribute or skill"}
    var new := old + 1.0
    if new > cap:
        return {"ok": false, "detail": "%s is at its cap (%d)" % [id, int(cap)]}
    var price := cost(rules, kind, old, new)
    if price < 0.0:
        return {"ok": false, "detail": "%ss cannot be raised in this system" % kind}
    var have := 0.0
    var currency := "experience"
    if str(rules.get("model", "")) == "levels":
        have = float((state.get("points", {}) as Dictionary).get(kind, 0))
        currency = "%s points" % kind
    else:
        have = float(state.get("xp", 0.0)) - float(state.get("spent", 0.0))
    if have < price:
        return {"ok": false, "detail": "raising %s to %d costs %s %s; you have %s" % [id, int(new), _num(price), currency, _num(have)]}
    var unit := currency.trim_suffix("s") if price == 1.0 and currency.ends_with("points") else currency
    return {"ok": true, "detail": "%s %d -> %d for %s %s" % [id, int(old), int(new), _num(price), unit], "cost": price, "currency": currency, "old": old, "new": new}

## Spend for a raise that raise_check allowed. Returns the new state.
static func pay(rules: Dictionary, state: Dictionary, kind: String, price: float) -> Dictionary:
    var out := state.duplicate(true)
    if str(rules.get("model", "")) == "levels":
        out.points[kind] = int(out.points.get(kind, 0)) - int(price)
    else:
        out.spent = float(out.get("spent", 0.0)) + price
    return out

## Derived values and component values: {derived, components}.
static func derive(system: Dictionary, attributes: Dictionary, skills: Dictionary, level: int, numbers: Dictionary, trackers: Dictionary = {}) -> Dictionary:
    var names := {}
    for s in system.get("skills", []):
        names[str(s.id)] = 0.0
    for d in [trackers, numbers, skills, attributes]:
        for k in d:
            names[str(k)] = float(d[k]) if (d[k] is float or d[k] is int) else 0.0
    names["level"] = float(level)
    var derived := {}
    var formulas: Dictionary = system.get("derived", {})
    for key in formulas:
        derived[key] = evaluate(str(formulas[key]), names)
        names[key] = derived[key]
    var components := {}
    var targets: Dictionary = system.get("components", {})
    for target in targets:
        components[target] = evaluate(str(targets[target]), names)
    return {"derived": derived, "components": components}

static func _num(v: float) -> String:
    return str(int(v)) if v == floorf(v) else "%.1f" % v
