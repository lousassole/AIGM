extends RefCounted
class_name GMDice
## Dice and checks in the game, matching mcp_server/dice.py.
## Expressions: terms joined by + or -; a term is a whole number or NdM with dlK, dhK, klK, khK, and ! (explode).
## Check rules come from the character's sheet system: "total" (dice + attribute_mod + skill_mod vs dc) or
## "pool" (attribute + skill dice; each die >= success_at succeeds, >= double_at counts twice; vs difficulty).
## Formulas in check rules are limited to the variables x (attribute) and s (skill) with + - * / and floor.


static func roll(expr: String, rng: RandomNumberGenerator) -> Dictionary:
    var text := expr.replace(" ", "").to_lower()
    var re := RegEx.create_from_string("([+-]?)([^+-]+)")
    var term_re := RegEx.create_from_string("^(\\d{1,3})d(\\d{1,4})((?:dl|dh|kl|kh)\\d{1,3})?(!)?$")
    var total := 0
    var terms: Array = []
    var rebuilt := ""
    for m in re.search_all(text):
        rebuilt += m.get_string(0)
        var sign := -1 if m.get_string(1) == "-" else 1
        var term := m.get_string(2)
        if term.is_valid_int():
            total += sign * int(term)
            terms.append({"term": term, "value": sign * int(term)})
            continue
        var t := term_re.search(term)
        if t == null:
            return {"error": "cannot read dice term %s" % term}
        var n := int(t.get_string(1))
        var sides := int(t.get_string(2))
        var most := GMTuning.integer("dice.max_dice")
        var sided := GMTuning.integer("dice.max_sides")
        if n < 1 or n > most or sides < 2 or sides > sided:
            return {"error": "%s: 1 to %d dice of 2 to %d sides" % [term, most, sided]}
        var dice: Array = []
        for i in n:
            dice.append(rng.randi_range(1, sides))
        var extra := 0
        while t.get_string(4) == "!" and extra < GMTuning.integer("dice.max_explosions") and dice.count(sides) > extra:
            dice.append(rng.randi_range(1, sides))
            extra += 1
        var kept: Array = dice.duplicate()
        var mod := t.get_string(3)
        if not mod.is_empty():
            var ordered := dice.duplicate()
            ordered.sort()
            var k := int(mod.substr(2))
            match mod.substr(0, 2):
                "dl": kept = ordered.slice(k)
                "dh": kept = ordered.slice(0, ordered.size() - k)
                "kl": kept = ordered.slice(0, k)
                "kh": kept = ordered.slice(ordered.size() - k)
        var value := 0
        for d in kept:
            value += int(d)
        total += sign * value
        terms.append({"term": term, "dice": dice, "kept": kept, "value": sign * value})
    if rebuilt != text or terms.is_empty():
        return {"error": "cannot read dice expression %s" % expr}
    return {"expr": expr, "total": total, "terms": terms}

## Evaluate a check-rule formula over x and s: numbers, x, s, + - * /, parentheses, and floor(...).
static func formula(text: String, x: float, s: float) -> float:
    var expr := Expression.new()
    if expr.parse(text, ["x", "s"]) != OK:
        return 0.0
    var allowed := RegEx.create_from_string("^[0-9xs+\\-*/(). ]*$")
    if allowed.search(text.replace("floor", "")) == null:
        return 0.0
    var value: Variant = expr.execute([x, s], null, false)
    return float(value) if (value is float or value is int) and not expr.has_execute_failed() else 0.0

## Resolve a check. spec: {attribute, skill?, dc | difficulty, bonus?}. attributes/skills hold effective values.
static func check(rule: Dictionary, attributes: Dictionary, skills: Dictionary, spec: Dictionary, rng: RandomNumberGenerator) -> Dictionary:
    var attr := str(spec.get("attribute", ""))
    var skill := str(spec.get("skill", ""))
    if not attributes.has(attr):
        return {"error": "unknown attribute %s" % attr}
    if not skill.is_empty() and not skills.has(skill) and not rule.get("_skill_names", []).has(skill):
        return {"error": "unknown skill %s" % skill}
    var x := float(attributes[attr])
    var s := float(skills.get(skill, 0)) if not skill.is_empty() else 0.0
    var bonus := float(spec.get("bonus", 0))
    var label := attr + ("+" + skill if not skill.is_empty() else "")
    if str(rule.get("style", "total")) == "pool":
        var count := clampi(int(x + s + bonus), 0, GMTuning.integer("dice.max_dice"))
        var sides := int(rule.get("sides", GMTuning.integer("sheets.default_pool_sides")))
        var dice: Array = []
        var successes := 0
        for i in count:
            var d := rng.randi_range(1, sides)
            dice.append(d)
            if d >= int(rule.get("success_at", GMTuning.integer("sheets.default_success_at"))):
                successes += 2 if rule.has("double_at") and d >= int(rule.double_at) else 1
        var need := int(spec.get("difficulty", rule.get("default_difficulty", 1)))
        var ok := successes >= need
        return {"style": "pool", "check": label, "success": ok, "score": successes, "target": need, "margin": successes - need, "rolls": dice,
            "text": "%s: %dd%d %s = %d successes vs %d: %s" % [label, count, sides, str(dice), successes, need, "success" if ok else "failure"]}
    var base := roll(str(rule.get("dice", "1d20")), rng)
    if base.has("error"):
        return base
    var edge := int(spec.get("edge", 0))  # advantage (+1) keeps the better of two rolls, disadvantage (-1) the worse
    if edge != 0:
        var again := roll(str(rule.get("dice", "1d20")), rng)
        if (edge > 0 and float(again.total) > float(base.total)) or (edge < 0 and float(again.total) < float(base.total)):
            base = again
    var mod := formula(str(rule.get("attribute_mod", "0")), x, s)
    var smod := formula(str(rule.get("skill_mod", "s")), x, s) if not skill.is_empty() else 0.0
    var score := float(base.total) + mod + smod + bonus
    var dc := float(spec.get("dc", rule.get("default_dc", GMTuning.number("sheets.default_dc"))))
    var ok := score >= dc
    var first: Array = base.terms[0].get("kept", []) if not (base.terms as Array).is_empty() else []
    var crit: Dictionary = rule.get("critical", {}) if rule.get("critical", {}) is Dictionary else {}
    if not first.is_empty():
        if crit.has("success_at") and int(first[0]) >= int(crit.success_at):
            ok = true
        if crit.has("failure_at") and int(first[0]) <= int(crit.failure_at):
            ok = false
    return {"style": "total", "check": label, "success": ok, "score": score, "target": dc, "margin": score - dc,
        "rolls": base.terms[0].get("dice", []) if not (base.terms as Array).is_empty() else [],
        "text": "%s: %s %s %+d %+d = %s vs %s: %s" % [label, rule.get("dice", "1d20"), str(base.terms[0].get("dice", [])), int(mod), int(smod), str(score), str(dc), "success" if ok else "failure"]}
