extends RefCounted
class_name GMCombatRules
## d20-style combat (docs/COMBAT.md). A sheet system's `combat` rules module decides how blows land: an attack
## roll (roll.dice, advantage keeps the better of two) plus the attack formula of the weapon's style, against the
## target's armor class. A natural crit_at always hits and is critical; a natural fumble_at always misses. A hit
## rolls the weapon's damage dice (doubled on a critical) plus the damage formula; the blow then strikes a body
## region, where worn armor reduces it (GMItemDatabase.absorb). Conditions are effects naming a condition of the module:
## they grant advantage or disadvantage, stop actions, and change saves.
## Bonuses match mcp_server/combat.py: tests/fixtures/combat_vectors.json checks both.

static func _comp(node: Node, kind: String) -> GMRuntimeComponent:
    return GMItemDatabase._comp(node, kind) if is_instance_valid(node) else null

static func module_for(node: Node) -> Dictionary:
    var sheet := _comp(node, "sheet") as GMSheetComponent
    return GMRules.for_system(sheet.system_id, "combat") if sheet != null else {}

## The rules for a blow: the attacker's module, else the target's (a beast attacking a hero still rolls).
static func rules_between(attacker: Node, target: Node) -> Dictionary:
    var m := module_for(attacker)
    return m if not m.is_empty() else module_for(target)

static func _eval(text: Variant, names: Dictionary) -> float:
    return GMAdvancement.evaluate(str(text), names)

# ------------------------------------------------------------------ numbers (parity with combat.py)

static func names_of(module: Dictionary, attributes: Dictionary, level: float, worn: Array, weapon: Dictionary, proficient: bool, power_bonus := 0.0) -> Dictionary:
    var out := {}
    for k: Variant in attributes:
        var key_str := str(k)
        out[key_str] = float(attributes[k])
        out["mod_%s" % key_str] = _eval(module.get("modifier", "x"), {"x": float(attributes[k])})
    out["level"] = level
    out["prof"] = _eval(module.get("proficiency", "0"), {"level": level})
    out["proficient"] = 1.0 if proficient else 0.0
    out["attack_bonus"] = float(weapon.get("attack_bonus", 0))
    out["power_bonus"] = power_bonus
    var ac := 0.0
    var cap := INF
    for w: Variant in worn:
        ac += float(w.get("ac", 0))
        if w.has("dex_cap"):
            cap = minf(cap, float(w.dex_cap))
    out["armor_ac"] = ac
    out["dex_cap"] = cap if cap != INF else GMTuning.number("combat.no_dex_cap")
    return out

static func style_of(module: Dictionary, weapon: Dictionary) -> String:
    return str(weapon.get("style", "")) if not str(weapon.get("style", "")).is_empty() else str((module.get("unarmed", {}) as Dictionary).get("style", "melee"))

static func summary(module: Dictionary, attributes: Dictionary, level: float, worn: Array, weapon: Dictionary, profs: Dictionary, power := 0.0) -> Dictionary:
    var style := style_of(module, weapon)
    var proficient := weapon.is_empty() or str(weapon.get("proficiency", "")).is_empty() or (profs.get("weapons", []) as Array).has(str(weapon.get("proficiency", "")))
    var n := names_of(module, attributes, level, worn, weapon, proficient, power)
    var saves := {}
    for a: Variant in attributes:
        var attr_str := str(a)
        saves[attr_str] = float(n.get("mod_%s" % attr_str, 0.0)) + (_eval((module.get("saves", {}) as Dictionary).get("proficient", "0"), n) if (profs.get("saves", []) as Array).has(attr_str) else 0.0)
    var untrained: Array = []
    for w: Variant in worn:
        if (w.has("ac") or w.has("layer")) and not str(w.get("proficiency", "")).is_empty() and not (profs.get("armor", []) as Array).has(str(w.proficiency)):
            untrained.append(str(w.get("base", w.get("id", ""))))
    return {"armor_class": _eval(module.get("armor_class", "10"), n), "attack_bonus": _eval((module.get("attack", {}) as Dictionary).get(style, "0"), n),
        "damage_bonus": _eval((module.get("damage", {}) as Dictionary).get(style, "0"), n),
        "damage_dice": str(weapon.get("damage_dice", (module.get("unarmed", {}) as Dictionary).get("dice", "1"))), "style": style,
        "proficiency": float(n.prof), "weapon_proficient": proficient, "untrained_armor": untrained, "saves": saves}

# ------------------------------------------------------------------ a character

static func worn_of(node: Node) -> Array:
    var inv := _comp(node, "inventory")
    var out: Array = []
    if inv != null:
        for key: Variant in inv.equipped:
            var it := inv.find_item(str(inv.equipped[key]))
            if not it.is_empty() and not GMItemDatabase.is_broken(it):
                out.append(it)
    return out

static func weapon_of(node: Node) -> Dictionary:
    var inv := _comp(node, "inventory")
    var w := inv.equipped_item("main_hand") if inv != null else {}
    return w if not w.is_empty() and not GMItemDatabase.is_broken(w) and w.has("damage_dice") else {}

## Combat numbers of a living character: armor class, attack and damage bonus, damage dice, saves, conditions.
static func summary_of(node: Node) -> Dictionary:
    var module := module_for(node)
    var sheet := _comp(node, "sheet") as GMSheetComponent
    if module.is_empty() or sheet == null:
        return {}
    var combat := _comp(node, "combat") as GMCombatComponent
    var out := summary(module, sheet.effective_attributes(), float(sheet.level), worn_of(node), weapon_of(node), sheet.proficiencies,
        power_bonus(combat) if combat != null else 0.0)
    out["conditions"] = conditions_of(node).map(func(c: Dictionary) -> String: return str(c.get("id", "")))
    return out

## Bonus damage from items and effects: the combat component's attack power above its own setting.
static func power_bonus(combat: GMCombatComponent) -> float:
    return combat.attack_power - maxf(0.0, float(combat.setting("attack_power")))

static func condition_def(module: Dictionary, id: String) -> Dictionary:
    for c: Variant in module.get("conditions", []):
        if c is Dictionary and str(c.get("id", "")) == id:
            return c
    return {}

## Conditions on a character: definitions from the rules, for each effect that names one.
static func conditions_of(node: Node, module: Dictionary = {}) -> Array:
    var fx := _comp(node, "effects") as GMEffectsComponent
    if fx == null:
        return []
    if module.is_empty():
        module = module_for(node)
    var out: Array = []
    for e: Variant in fx.effects:
        if e is Dictionary and not str(e.get("condition", "")).is_empty():
            var c := condition_def(module, str(e.condition))
            if not c.is_empty() and not out.has(c):
                out.append(c)
    return out

## Whether conditions let a character act (stunned and paralyzed do not).
static func can_act(node: Node) -> bool:
    for c: Variant in conditions_of(node):
        if not bool(c.get("act", true)):
            return false
    return true

## +1 advantage, -1 disadvantage, 0 neither: any of each cancels out.
static func edge(sources: Array) -> int:
    var adv := sources.has("advantage")
    var dis := sources.has("disadvantage")
    return 0 if adv == dis else (1 if adv else -1)

## The d20 (roll.dice); with an edge, two rolls and the better or worse.
static func roll_die(module: Dictionary, rng: RandomNumberGenerator, e: int) -> Dictionary:
    var text := str((module.get("roll", {}) as Dictionary).get("dice", "1d20"))
    var a := GMDice.roll(text, rng)
    var first := int(a.get("total", 0))
    if e == 0:
        return {"natural": first, "rolls": [first]}
    var second := int(GMDice.roll(text, rng).get("total", 0))
    return {"natural": maxi(first, second) if e > 0 else mini(first, second), "rolls": [first, second]}

# ------------------------------------------------------------------ a blow

## One attack. Returns {hit, crit, natural, total, armor_class, edge, damage, text}.
static func attack(attacker: Node, target: Node, module: Dictionary, rng: RandomNumberGenerator) -> Dictionary:
    var asheet := _comp(attacker, "sheet") as GMSheetComponent
    var tsheet := _comp(target, "sheet") as GMSheetComponent
    var weapon := weapon_of(attacker) if asheet != null else {}
    var style := style_of(module, weapon)
    var unsheeted: Dictionary = module.get("unsheeted", {}) if module.get("unsheeted") is Dictionary else {}
    var acombat := _comp(attacker, "combat") as GMCombatComponent
    var mine := summary(module, asheet.effective_attributes(), float(asheet.level), worn_of(attacker), weapon, asheet.proficiencies,
        power_bonus(acombat) if acombat != null else 0.0) if asheet != null else {}
    var bonus := float(mine.get("attack_bonus", unsheeted.get("attack_bonus", 0)))
    var ac := float(summary(module, tsheet.effective_attributes(), float(tsheet.level), worn_of(target), {}, tsheet.proficiencies).armor_class) if tsheet != null \
        else float(unsheeted.get("armor_class", 10))
    var sources: Array = []
    var melee := style != "ranged"
    var auto_crit := false
    for c: Variant in conditions_of(attacker, module):
        if c is Dictionary and c.has("attack"):
            sources.append(str(c.attack))
    for c: Variant in conditions_of(target, module):
        for key: String in ["attacked", "attacked_melee" if melee else "attacked_ranged"]:
            if c is Dictionary and c.has(key):
                sources.append(str(c[key]))
        if melee and c is Dictionary and bool(c.get("crit_melee", false)):
            auto_crit = true
    if not (mine.get("untrained_armor", []) as Array).is_empty() and str(module.get("untrained_armor", "disadvantage")) != "none":
        sources.append(str(module.get("untrained_armor", "disadvantage")))
    var e := edge(sources)
    var die := roll_die(module, rng, e)
    var roll_rule: Dictionary = module.get("roll", {}) if module.get("roll") is Dictionary else {}
    var natural := int(die.natural)
    var total := float(natural) + bonus
    var crit := natural >= int(roll_rule.get("crit_at", 9999))
    var hit := crit or (natural > int(roll_rule.get("fumble_at", -9999)) and total >= ac)
    if hit and auto_crit:
        crit = true
    var damage := 0.0
    if hit:
        if asheet != null:
            var dice_text := str(mine.damage_dice)
            var rolled := float(GMDice.roll(dice_text, rng).get("total", 0))
            if crit and str((module.get("critical", {}) as Dictionary).get("dice", "double")) == "double":
                rolled += float(GMDice.roll(dice_text, rng).get("total", 0))
            damage = maxf(0.0, rolled + float(mine.damage_bonus))
        else:
            damage = acombat.attack_power * (2.0 if crit else 1.0) if acombat != null else 0.0
    var text := "%s %s%s +%s = %s vs AC %s: %s" % ["d20", str(die.rolls), " (adv)" if e > 0 else (" (dis)" if e < 0 else ""), str(bonus), str(total), str(ac),
        "critical hit" if crit and hit else ("hit" if hit else "miss")]
    return {"hit": hit, "crit": crit and hit, "natural": natural, "total": total, "armor_class": ac, "edge": e, "damage": damage, "text": text}

## Adjustments to a check from the rules: proficient saves, condition edges, and saves conditions fail outright.
## Returns {bonus, edge, fail}.
static func check_adjust(sheet: GMSheetComponent, spec: Dictionary) -> Dictionary:
    var module := GMRules.for_system(sheet.system_id, "combat")
    if module.is_empty():
        return {"bonus": 0.0, "edge": 0, "fail": false}
    var attr := str(spec.get("attribute", ""))
    var save := bool(spec.get("save", false))
    var sources: Array = []
    var fail := false
    var bonus := 0.0
    if save and (sheet.proficiencies.get("saves", []) as Array).has(attr):
        var n := names_of(module, sheet.effective_attributes(), float(sheet.level), [], {}, true)
        bonus = _eval((module.get("saves", {}) as Dictionary).get("proficient", "0"), n)
    for c: Variant in conditions_of(sheet.entity, module):
        if save:
            var rule := str((c.get("saves", {}) as Dictionary).get(attr, ""))
            if rule == "fail":
                fail = true
            elif not rule.is_empty():
                sources.append(rule)
        elif c is Dictionary and c.has("checks"):
            sources.append(str(c.checks))
    if spec.has("edge"):
        sources.append("advantage" if int(spec.edge) > 0 else ("disadvantage" if int(spec.edge) < 0 else ""))
    return {"bonus": bonus, "edge": edge(sources), "fail": fail}
