extends RefCounted
class_name GMCrafting
## Alchemy and enchanting (docs/CRAFTING.md). A sheet system's `crafting` rules module has two switchable parts.
## - alchemy: ingredients (item bases with an `ingredient` block of effects and potencies) brew into potions and
##   poisons; an effect enters the brew when `shared` ingredients carry it. Characters learn what an ingredient
##   does by eating it, by brewing, and with skill. Poisons coat a weapon for a number of hits.
## - enchanting: bind a known effect to a weapon, armor, or jewelry at an enchanter (station), paying reagents;
##   learn effects by disenchanting magic items. Alchemy's `infuse` binds a potion's effects the same way.
## - stacking: the same crafted effect grows in layers; fusing moves one item's crafted effects onto another.
## brew_result, enchant_result, infuse_result, and fuse_result match mcp_server/crafting.py: tests/fixtures/crafting_vectors.json checks both.

static func _sheet(node: Node) -> GMSheetComponent:
    return GMItemDatabase._comp(node, "sheet") as GMSheetComponent if is_instance_valid(node) else null

static func module_for(node: Node) -> Dictionary:
    var sheet := _sheet(node)
    return GMRules.for_system(sheet.system_id, "crafting") if sheet != null else {}

## The alchemy or enchanting part, or {} when absent or switched off.
static func section(module: Dictionary, part: String) -> Dictionary:
    var s: Variant = module.get(part)
    return s if s is Dictionary and bool((s as Dictionary).get("enabled", true)) else {}

static func effects_of(module: Dictionary) -> Dictionary:
    return GMRules.module("effects", str(module.get("effects", "")))

static func items_module_for(node: Node) -> Dictionary:
    var sheet := _sheet(node)
    return GMRules.for_system(sheet.system_id, "items") if sheet != null else {}

static func _eval(text: Variant, names: Dictionary) -> float:
    return GMAdvancement.evaluate(str(text), names)

static func _names(node: Node) -> Dictionary:
    var names := GMItemDatabase._names(node, {})
    names.erase("item_level")
    return names

static func ingredient_bases(items_module: Dictionary) -> Dictionary:
    var out := {}
    for b in items_module.get("bases", []):
        if b.get("ingredient") is Dictionary:
            out[str(b.id)] = b
    return out

static func _join(names: Array) -> String:
    if names.size() == 1:
        return str(names[0])
    return ", ".join(names.slice(0, names.size() - 1)) + " and " + str(names[-1])

static func effect_name(al: Dictionary, effects: Dictionary, id: String) -> String:
    var named: Dictionary = al.get("effect_names", {}) if al.get("effect_names") is Dictionary else {}
    return str(named.get(id, GMRules.effect(effects, id).get("name", id)))

# ------------------------------------------------------------------ alchemy rules

## What a set of ingredients brews into for a character's names. Same shape as crafting.brew in Python.
static func brew_result(module: Dictionary, effects: Dictionary, items_module: Dictionary, base_ids: Array, names: Dictionary) -> Dictionary:
    var al := section(module, "alchemy")
    if al.is_empty():
        return {"ok": false, "detail": "Alchemy is off."}
    var span: Array = al.get("ingredients", [2, 3])
    var ids: Array = base_ids.map(func(x: Variant) -> String: return str(x))
    var distinct := {}
    for i in ids:
        distinct[i] = true
    if ids.size() < int(span[0]) or ids.size() > int(span[1]) or distinct.size() != ids.size():
        return {"ok": false, "detail": "Use %d to %d different ingredients." % [int(span[0]), int(span[1])]}
    var known := ingredient_bases(items_module)
    for i in ids:
        if not known.has(i):
            return {"ok": false, "detail": "Those are not all ingredients."}
    var chance := clampf(_eval(al.get("chance", "100"), names), 0.0, 100.0)
    var count := maxi(1, int(floor(_eval(al.get("count", "1"), names))))
    var recipe := {}
    var sorted_ids := ids.duplicate()
    sorted_ids.sort()
    for r in al.get("recipes", []):
        var want: Array = (r.get("ingredients", []) as Array).duplicate()
        want.sort()
        if want == sorted_ids:
            recipe = r
            break
    var carriers := {}
    var order: Array = []
    for i in ids:
        for e in known[i].ingredient.get("effects", []):
            if not carriers.has(str(e.effect)):
                carriers[str(e.effect)] = []
                order.append(str(e.effect))
            (carriers[str(e.effect)] as Array).append(float(e.get("potency", 1)))
    var shared: Array = order.filter(func(id: String) -> bool: return (carriers[id] as Array).size() >= int(al.get("shared", 2)))
    var out: Array = []
    if not recipe.is_empty():
        for e in recipe.get("effects", []):
            out.append({"effect": str(e.effect), "magnitude": float(e.get("magnitude", 0)), "duration": float(e.get("duration", 0))})
    else:
        var overrides: Dictionary = al.get("effects", {}) if al.get("effects") is Dictionary else {}
        for id in shared:
            var e := GMRules.effect(effects, id)
            var pots: Array = carriers[id]
            var total := 0.0
            var top := 0.0
            for p in pots:
                total += float(p)
                top = maxf(top, float(p))
            var n := names.duplicate()
            n["potency"] = total / pots.size()
            n["potency_max"] = top
            n["carriers"] = float(pots.size())
            n["base_cost"] = float(e.get("base_cost", 1))
            var over: Dictionary = overrides.get(id, {})
            var mag := maxf(0.0, _eval(over.get("magnitude", al.get("magnitude", "1")), n))
            var dur := maxf(0.0, _eval(over.get("duration", al.get("duration", "0")), n)) if (al.get("lasting", []) as Array).has(str(e.get("apply", ""))) else 0.0
            out.append({"effect": id, "magnitude": mag, "duration": dur})
        out.sort_custom(func(a: Dictionary, b: Dictionary) -> bool:
            var sa := float(a.magnitude) * float(GMRules.effect(effects, str(a.effect)).get("base_cost", 1))
            var sb := float(b.magnitude) * float(GMRules.effect(effects, str(b.effect)).get("base_cost", 1))
            return sa > sb if not is_equal_approx(sa, sb) else str(a.effect) < str(b.effect))
        out = out.slice(0, int(al.get("max_effects", 4)))
    if out.is_empty():
        return {"ok": false, "detail": "Nothing in these ingredients works together.", "shared": [], "chance": chance, "count": count, "recipe": ""}
    var harmful := bool(GMRules.effect(effects, str(out[0].effect)).get("harmful", false))
    var vn := names.duplicate()
    var vn := names.duplicate()
    vn["base_cost_total"] = 0.0
    vn["magnitude_total"] = 0.0
    vn["duration_total"] = 0.0
    for x in out:
        vn["base_cost_total"] += float(GMRules.effect(effects, str(x.effect)).get("base_cost", 1))
        vn["magnitude_total"] += float(x.magnitude)
        vn["duration_total"] += float(x.duration)
    var value := int(recipe.value) if recipe.has("value") else maxi(0, int(floor(_eval(al.get("value", "1"), vn))))
    var name_val: String = ""
    if not str(recipe.get("name", "")).is_empty():
        name_val = str(recipe.name)
    else:
        var formats: Dictionary = al.get("names", {}) if al.get("names") is Dictionary else {}
        name_val = str(formats.get("poison" if harmful else "potion", "{effects}")).replace("{effects}",
            _join(out.map(func(x: Dictionary) -> String: return effect_name(al, effects, str(x.effect)))))
    return {"ok": true, "effects": out, "harmful": harmful, "name": name_val, "value": value, "count": count, "chance": chance,
        "recipe": str(recipe.get("id", "")), "shared": shared, "detail": name_val}

# ------------------------------------------------------------------ enchanting rules

## The trigger an effect takes on an item kind ("" when it cannot go there): harmful effects strike on hit,
## helpful ones work while equipped.
static func trigger_for(en: Dictionary, kind: String, e: Dictionary) -> String:
    var trigs: Dictionary = (en.get("kinds", {}) as Dictionary).get(kind, {})
    for trig in trigs:
        if (trigs[trig] as Array).has(str(e.get("apply", ""))) and bool(e.get("harmful", false)) == (str(trig) == "on_hit"):
            return str(trig)
    return ""

const CRAFTED := ["enchantment", "infusion"]

## The rules for each crafted affix type: {enchantment: enchanting, infusion: alchemy.infuse} (switched-on ones).
static func parts_of(module: Dictionary) -> Dictionary:
    var out := {}
    var en := section(module, "enchanting")
    if not en.is_empty():
        out["enchantment"] = en
    var inf: Dictionary = section(module, "alchemy").get("infuse", {})
    if not inf.is_empty() and bool(inf.get("enabled", true)):
        out["infusion"] = inf
    return out

## Put crafted effects on an item; same shape as crafting.bind in Python. adds: [{effect, type, names?}] or
## [{effect, type, value, layers?}]; the same crafted effect stacks in layers (module `stacking`).
static func bind_result(module: Dictionary, effects: Dictionary, item: Dictionary, adds: Array, names: Dictionary, main: Dictionary) -> Dictionary:
    var parts := parts_of(module)
    var st: Dictionary = module.get("stacking", {}) if module.get("stacking") is Dictionary else {}
    var affixes: Array = (item.get("affixes", []) as Array).duplicate(true)
    var loot := affixes.filter(func(a: Dictionary) -> bool: return not CRAFTED.has(str(a.get("type", ""))))
    var changed: Array = []
    var skipped: Array = []
    var labels: Dictionary = main.get("labels", {})
    for add in adds:
        var e := GMRules.effect(effects, str(add.get("effect", "")))
        var typ := str(add.get("type", ""))
        var rules: Dictionary = parts.get(typ, {})
        var label := str(labels.get(str(add.get("effect", "")), e.get("name", add.get("effect", ""))))
        var trig := trigger_for(rules, str(item.get("kind", "")), e) if not e.is_empty() and not rules.is_empty() else ""
        if trig.is_empty():
            skipped.append({"effect": str(add.get("effect", "")), "why": "%s cannot go on that." % label})
            continue
        var n := names.duplicate()
        n["base_cost"] = float(e.get("base_cost", 1))
        n["item_level"] = float(item.get("item_level", 1))
        n["value"] = float(item.get("value", 0))
        n.merge(add.get("names", {}), true)
        var over: Dictionary = (rules.get("effects", {}) as Dictionary).get(str(e.id), {})
        var added := int(add.value) if add.has("value") else maxi(1, int(floor(_eval(over.get("magnitude", rules.get("magnitude", "1")), n))))
        var same := {}
        for a in affixes:
            if str(a.get("effect", "")) == str(e.id):
                same = a
                break
        var top := int(st.get("max_layers", 1))
        if not same.is_empty():
            var layers := int(same.get("layers", 1))
            if not CRAFTED.has(str(same.get("type", ""))) or not bool(st.get("enabled", false)):
                skipped.append({"effect": str(e.id), "why": "It already carries %s." % label})
            elif layers >= top:
                skipped.append({"effect": str(e.id), "why": "%s cannot grow stronger on it." % label})
            else:
                same["value"] = maxi(1, int(floor(_eval(st.get("value", "current"), {"current": float(same.value), "added": float(added), "layers": float(layers)}))))
                same["layers"] = mini(top, layers + int(add.get("layers", 1)))
                changed.append({"effect": str(e.id), "added": added, "value": int(same.value), "layers": int(same.layers), "stacked": true, "base_cost": float(e.get("base_cost", 1))})
            continue
        if not loot.is_empty() and not bool(rules.get("magic_items", false)):
            skipped.append({"effect": str(e.id), "why": "It is already magical."})
            continue
        if affixes.filter(func(a: Dictionary) -> bool: return str(a.get("type", "")) == typ).size() >= int(rules.get("max_per_item", 1)):
            skipped.append({"effect": str(e.id), "why": "It holds no more %ss." % typ})
            continue
        affixes.append({"id": "%s_%s" % [typ, str(e.id)], "type": typ, "name": label, "effect": str(e.id), "trigger": trig, "value": added, "layers": int(add.get("layers", 1))})
        changed.append({"effect": str(e.id), "added": added, "value": added, "layers": int(add.get("layers", 1)), "stacked": false, "base_cost": float(e.get("base_cost", 1))})
    if changed.is_empty():
        return {"ok": false, "detail": str(skipped[0].why) if not skipped.is_empty() else "Nothing to put on it.", "skipped": skipped}
    var mag := 0
    var cost := 0.0
    for c in changed:
        mag += int(c.added)
        cost = maxf(cost, float(c.base_cost))
    var vn := names.duplicate()
    vn["base_cost"] = cost
    vn["item_level"] = float(item.get("item_level", 1))
    vn["value"] = float(item.get("value", 0))
    vn["magnitude"] = float(mag)
    vn.merge(main.get("names", {}), true)
    var first := {}
    for a in affixes:
        if str(a.get("effect", "")) == str(changed[0].effect):
            first = a
    var name := str(item.get("name", ""))
    if (item.get("affixes", []) as Array).is_empty():
        name = str(main.get("name_format", "{item}")).replace("{item}", name).replace("{enchantment}", str(first.get("name", "")))
    return {"ok": true, "affixes": affixes, "changed": changed, "skipped": skipped, "name": name,
        "value": maxi(0, int(floor(_eval(main.get("value", "value"), vn)))), "magnitude": mag, "base_cost": cost, "detail": name}

## Enchanting an item with an effect: bind_result plus reagent {base, count}. Same as crafting.enchant.
static func enchant_result(module: Dictionary, effects: Dictionary, item: Dictionary, effect_id: String, names: Dictionary) -> Dictionary:
    var en := section(module, "enchanting")
    if en.is_empty():
        return {"ok": false, "detail": "Enchanting is off."}
    if GMRules.effect(effects, effect_id).is_empty():
        return {"ok": false, "detail": "No effect %s." % effect_id}
    var r := bind_result(module, effects, item, [{"effect": effect_id, "type": "enchantment"}], names,
        {"value": en.get("value", "value"), "name_format": en.get("name_format", "{item}"), "labels": en.get("names", {})})
    if not bool(r.ok):
        return r
    var reagent: Dictionary = en.get("reagent", {}) if en.get("reagent") is Dictionary else {}
    var n := names.duplicate()
    n["base_cost"] = float(r.base_cost)
    n["item_level"] = float(item.get("item_level", 1))
    n["value"] = float(item.get("value", 0))
    n["magnitude"] = float(r.magnitude)
    r["reagent"] = {"base": str(reagent.get("base", "")), "count": maxi(0, int(floor(_eval(reagent.get("count", "0"), n)))) if not str(reagent.get("base", "")).is_empty() else 0}
    return r

## Infusing an item with a potion's effects. Same as crafting.infuse.
static func infuse_result(module: Dictionary, effects: Dictionary, item: Dictionary, potion: Dictionary, names: Dictionary) -> Dictionary:
    var al := section(module, "alchemy")
    var inf: Dictionary = al.get("infuse", {}) if al.get("infuse") is Dictionary else {}
    if al.is_empty() or inf.is_empty() or not bool(inf.get("enabled", true)):
        return {"ok": false, "detail": "Infusing is off."}
    var adds: Array = (potion.get("effects", []) as Array).map(func(x: Dictionary) -> Dictionary:
        return {"effect": str(x.get("effect", "")), "type": "infusion", "names": {"potion_magnitude": float(x.get("magnitude", 0)), "potion_duration": float(x.get("duration", 0))}})
    return bind_result(module, effects, item, adds, names, {"value": inf.get("value", "value"), "name_format": inf.get("name_format", "{item}"), "labels": al.get("effect_names", {})})

## Fusing: the source's crafted effects move onto the target, stacking. Same as crafting.fuse.
static func fuse_result(module: Dictionary, effects: Dictionary, target: Dictionary, source: Dictionary, names: Dictionary) -> Dictionary:
    var st: Dictionary = module.get("stacking", {}) if module.get("stacking") is Dictionary else {}
    var fu: Dictionary = st.get("fuse", {}) if st.get("fuse") is Dictionary else {}
    if not bool(st.get("enabled", false)) or not bool(fu.get("enabled", false)):
        return {"ok": false, "detail": "Fusing is off."}
    var adds: Array = []
    for a in source.get("affixes", []):
        if CRAFTED.has(str(a.get("type", ""))):
            adds.append({"effect": str(a.get("effect", "")), "type": str(a.type), "value": int(a.get("value", 1)), "layers": int(a.get("layers", 1))})
        elif bool(fu.get("loot", false)):
            adds.append({"effect": str(a.get("effect", "")), "type": "enchantment", "value": int(a.get("value", 1)), "layers": 1})
    if adds.is_empty():
        return {"ok": false, "detail": "It holds nothing to fuse."}
    return bind_result(module, effects, target, adds, names, {"value": fu.get("value", "value"), "name_format": "{item}", "names": {"source_value": float(source.get("value", 0))}})

# ------------------------------------------------------------------ knowledge

static func _book(sheet: GMSheetComponent) -> Dictionary:
    if not sheet.crafting.has("ingredients"):
        sheet.crafting["ingredients"] = {}
    if not sheet.crafting.has("enchantments"):
        sheet.crafting["enchantments"] = []
    return sheet.crafting

## The effects of an ingredient a character knows, in the ingredient's order.
static func known_of(node: Node, base: Dictionary) -> Array:
    var all: Array = (base.get("ingredient", {}) as Dictionary).get("effects", []).map(func(e: Dictionary) -> String: return str(e.effect))
    var al := section(module_for(node), "alchemy")
    var know: Dictionary = al.get("knowledge", {}) if al.get("knowledge") is Dictionary else {}
    if al.is_empty() or not bool(know.get("enabled", true)):
        return all
    var sheet := _sheet(node)
    if sheet == null:
        return []
    var learned: Array = (_book(sheet).ingredients as Dictionary).get(str(base.get("id", "")), [])
    var by_skill := int(floor(_eval(know.get("known", "0"), _names(node))))
    var out: Array = []
    for i in all.size():
        if i < by_skill or learned.has(all[i]):
            out.append(all[i])
    return out

static func _learn(sheet: GMSheetComponent, base_id: String, effect_ids: Array) -> Array:
    var book := _book(sheet)
    var have: Array = (book.ingredients as Dictionary).get(base_id, [])
    var fresh: Array = []
    for id in effect_ids:
        if not have.has(str(id)):
            have.append(str(id))
            fresh.append(str(id))
    book.ingredients[base_id] = have
    if not fresh.is_empty():
        sheet.mark_changed()
    return fresh

## Effects a character can enchant with: learned by disenchanting, plus the effects of its spells when the
## module allows.
static func known_enchantments(node: Node) -> Array:
    var sheet := _sheet(node)
    var en := section(module_for(node), "enchanting")
    if sheet == null or en.is_empty():
        return []
    var out: Array = (_book(sheet).enchantments as Array).duplicate()
    if bool(en.get("known_from_spells", false)):
        for id in GMMagic.known_effects(node):
            if not out.has(id):
                out.append(id)
    return out

## GM: teach effects. ingredients: {base: [effect ids]}; enchantments: [effect ids].
static func teach(node: Node, ingredients: Dictionary, enchantments: Array) -> Dictionary:
    var sheet := _sheet(node)
    if sheet == null:
        return {"ok": false, "detail": "no sheet"}
    for base in ingredients:
        _learn(sheet, str(base), ingredients[base])
    var book := _book(sheet)
    for id in enchantments:
        if not (book.enchantments as Array).has(str(id)):
            (book.enchantments as Array).append(str(id))
    sheet.mark_changed()
    return {"ok": true, "detail": "taught"}

# ------------------------------------------------------------------ stations and stock

## Characters within reach offering a service (alchemy, enchanting, spellmaking...).
static func stations_near(node: Node2D, service: String, reach := -1.0) -> Array:
    if reach < 0.0:
        reach = GMTuning.number("crafting.station_reach")
    var out: Array = []
    for other in node.get_tree().get_nodes_in_group("gm_persistent"):
        if other != node and other is Node2D and (other as Node2D).global_position.distance_to(node.global_position) <= reach:
            var services: Variant = (other.get_meta("gm_blueprint_context", {}) as Dictionary).get("services", [])
            if services is Array and (services as Array).has(service):
                out.append(other)
    var regions := node.get_tree().root.get_node_or_null("GMRegions")
    if regions != null and bool(regions.get("active")):
        for o in regions.objects_near(node.global_position, reach * GMTuning.number("build.piece_reach_scale")):
            if (o.def.get("services", []) as Array).has(service) and o.has("rect"):  # a built enchanting table (docs/BUILDING.md)
                if GMRegionManager._distance_to_rect(node.global_position, Rect2(float(o.rect[0]), float(o.rect[1]), float(o.rect[2]), float(o.rect[3]))) <= reach:
                    out.append(o)
    return out

static func _station_ok(node: Node, part: Dictionary, at_station: bool) -> bool:
    var service := str(part.get("station", ""))
    return service.is_empty() or not at_station or (node is Node2D and not stations_near(node as Node2D, service).is_empty())

static func count_of(inv: GMInventoryComponent, base: String) -> int:
    var n := 0
    for it in inv.items:
        if it is Dictionary and str(it.get("base", it.get("id", ""))) == base:
            n += maxi(1, int(it.get("count", 1)))
    return n

static func _take(inv: GMInventoryComponent, base: String, n: int) -> void:
    for i in n:
        for it in inv.items:
            if it is Dictionary and str(it.get("base", it.get("id", ""))) == base:
                inv.consume(str(it.get("uid", it.get("id", ""))))
                break

static func _give(node: Node, items_module: Dictionary, base: String, n: int) -> void:
    if n <= 0:
        return
    var item := GMItemDatabase.generate(items_module, GMTuning.integer("items.max_level"), "%s:%d" % [base, Time.get_ticks_usec()], base)
    if item.is_empty():
        return
    item["count"] = n
    GMItemDatabase.receive(node, item)

# ------------------------------------------------------------------ alchemy in play

## Brew from carried ingredients (base ids). Returns {ok, detail, item?, learned}.
static func brew(node: Node, base_ids: Array, at_station := true) -> Dictionary:
    var module := module_for(node)
    var al := section(module, "alchemy")
    var inv := GMItemDatabase._comp(node, "inventory") as GMInventoryComponent
    var sheet := _sheet(node)
    if al.is_empty() or inv == null or sheet == null:
        return {"ok": false, "detail": "You cannot brew."}
    if not _station_ok(node, al, at_station):
        return {"ok": false, "detail": "You need to be at an alchemy station."}
    for b in base_ids:
        if count_of(inv, str(b)) < 1:
            return {"ok": false, "detail": "You carry no %s." % str(b)}
    var items_module := items_module_for(node)
    var effects := effects_of(module)
    var result := brew_result(module, effects, items_module, base_ids, _names(node))
    if not bool(result.ok) and not result.has("shared"):
        return result
    var spent := bool(result.ok) or bool(al.get("fail_consumes", true))
    if spent:
        for b in base_ids:
            _take(inv, str(b), 1)
    var learned: Array = []
    var know: Dictionary = al.get("knowledge", {}) if al.get("knowledge") is Dictionary else {}
    if bool(know.get("brew_reveals", true)):
        var bases := ingredient_bases(items_module)
        var made: Array = (result.get("effects", []) as Array).map(func(x: Dictionary) -> String: return str(x.effect))
        for b in base_ids:
            var mine: Array = (bases[str(b)].ingredient.get("effects", []) as Array).map(func(e: Dictionary) -> String: return str(e.effect))
            learned += _learn(sheet, str(b), mine.filter(func(id: String) -> bool: return made.has(id)))
    if not bool(result.ok):
        sheet.emit_event(&"potion_failed", {"ingredients": base_ids})
        return {"ok": false, "detail": str(result.detail), "learned": learned}
    if sheet._rng().randf() * 100.0 >= float(result.chance):
        sheet.emit_event(&"potion_failed", {"ingredients": base_ids})
        return {"ok": false, "detail": "The mixture spoils.", "learned": learned}
    var item := potion_item(module, items_module, result)
    item["count"] = int(result.count)
    GMItemDatabase.receive(node, item)
    GMProgression.used(sheet, "craft", str(al.get("skill", "")), {"value": float(result.value)})
    sheet.emit_event(&"potion_brewed", {"name": str(result.name), "count": int(result.count), "effects": result.effects, "ingredients": base_ids})
    return {"ok": true, "detail": "You brew %s%s." % [str(result.name), " x%d" % int(result.count) if int(result.count) > 1 else ""], "item": item, "learned": learned}

## A potion item from a brew result (or a GM's {name, effects, value}).
static func potion_item(module: Dictionary, items_module: Dictionary, result: Dictionary) -> Dictionary:
    var al := section(module, "alchemy")
    var base := GMItemDatabase._base(items_module, str(al.get("potion_base", "")))
    var effects: Array = (result.get("effects", []) as Array).map(func(x: Dictionary) -> Dictionary:
        return {"effect": str(x.effect), "magnitude": snappedf(float(x.get("magnitude", 0)), 0.01), "duration": snappedf(float(x.get("duration", 0)), 0.01)})
    var key := "potion:" + JSON.stringify(effects) + str(result.get("name", ""))
    var item := {"uid": "itm_%08x" % GMItemDatabase.fnv(key), "id": str(base.get("id", "potion")), "module": str(items_module.get("module_id", "")),
        "base": str(base.get("id", "potion")), "name": str(result.get("name", "Potion")), "kind": str(base.get("kind", "consumable")), "slot": "",
        "tier": str(((items_module.get("tiers", [{}]) as Array)[0] as Dictionary).get("id", "")), "item_level": 1,
        "weight": float(base.get("weight", 0)), "value": int(result.get("value", 0)), "count": 1, "modifiers": {}, "affixes": [], "identified": true,
        "stack": true, "stack_key": "%08x" % GMItemDatabase.fnv(key), "potion": {"effects": effects, "harmful": bool(result.get("harmful", false))}}
    if not str(base.get("art", "")).is_empty():
        item["art"] = str(base.art)
    return item

## The parameters GMMagic.apply_effect reads, for potion effects.
static func _apply_module(module: Dictionary) -> Dictionary:
    return {"effects": str(module.get("effects", "")), "params": {"magnitude": {"role": "value"}, "duration": {"role": "duration"}}, "casting": {}}

static func _apply(source: Node, target: Node, label: Dictionary, list: Array, module: Dictionary) -> void:
    var fake := _apply_module(module)
    var effects := effects_of(module)
    for x in list:
        var e := GMRules.effect(effects, str(x.get("effect", "")))
        if not e.is_empty():
            GMMagic.apply_effect(source, target, label, {}, e, {"magnitude": float(x.get("magnitude", 0)), "duration": float(x.get("duration", 0))}, fake)

## Drink a potion (GMItemDatabase.use calls this). Poisons hurt the drinker too.
static func drink(node: Node, item: Dictionary) -> Dictionary:
    var module := module_for(node)
    var inv := GMItemDatabase._comp(node, "inventory") as GMInventoryComponent
    if module.is_empty() or inv == null:
        return {"ok": false, "detail": "You cannot drink that."}
    _apply(node, node, {"id": "potion:%s" % str(item.get("base", "")), "name": str(item.get("name", ""))}, item.potion.get("effects", []), module)
    inv.emit_event(&"item_used", {"uid": str(item.get("uid", "")), "name": str(item.get("name", "")), "effect": "potion"})
    inv.consume(str(item.get("uid", item.get("id", ""))))
    return {"ok": true, "detail": "You drink %s." % str(item.get("name", ""))}

## Eat an ingredient: a weak dose of its first effect, and its first unknown effects become known.
static func eat(node: Node, item: Dictionary) -> Dictionary:
    var module := module_for(node)
    var al := section(module, "alchemy")
    var inv := GMItemDatabase._comp(node, "inventory") as GMInventoryComponent
    var sheet := _sheet(node)
    var eat_rule: Dictionary = al.get("eat", {}) if al.get("eat") is Dictionary else {}
    if al.is_empty() or inv == null or sheet == null or not bool(eat_rule.get("enabled", true)):
        return {"ok": false, "detail": "You cannot eat that."}
    var list: Array = item.ingredient.get("effects", [])
    if list.is_empty():
        return {"ok": false, "detail": "Nothing happens."}
    var first: Dictionary = list[0]
    var e := GMRules.effect(effects_of(module), str(first.effect))
    var n := _names(node)
    n["potency"] = float(first.get("potency", 1))
    n["base_cost"] = float(e.get("base_cost", 1))
    _apply(node, node, {"id": "eat:%s" % str(item.get("base", "")), "name": str(item.get("name", ""))},
        [{"effect": str(first.effect), "magnitude": maxf(0.0, _eval(eat_rule.get("magnitude", "1"), n)), "duration": maxf(0.0, _eval(eat_rule.get("duration", "0"), n))}], module)
    var know: Dictionary = al.get("knowledge", {}) if al.get("knowledge") is Dictionary else {}
    var have := known_of(node, item)
    var reveal: Array = []
    for x in list:
        if reveal.size() >= int(know.get("eat_reveals", 1)):
            break
        if not have.has(str(x.effect)):
            reveal.append(str(x.effect))
    var learned := _learn(sheet, str(item.get("base", "")), reveal)
    inv.emit_event(&"item_used", {"uid": str(item.get("uid", "")), "name": str(item.get("name", "")), "effect": str(first.effect)})
    inv.consume(str(item.get("uid", item.get("id", ""))))
    var words: Array = learned.map(func(id: String) -> String: return effect_name(al, effects_of(module), id))
    return {"ok": true, "detail": "You eat %s.%s" % [str(item.get("name", "")), " You learn: %s." % ", ".join(words) if not words.is_empty() else ""], "learned": learned}

## Coat the main-hand weapon with a poison: its harmful effects strike the next hits.
static func coat(node: Node, uid: String) -> Dictionary:
    var module := module_for(node)
    var al := section(module, "alchemy")
    var rule: Dictionary = al.get("poison", {}) if al.get("poison") is Dictionary else {}
    var inv := GMItemDatabase._comp(node, "inventory") as GMInventoryComponent
    if al.is_empty() or inv == null or not bool(rule.get("enabled", false)):
        return {"ok": false, "detail": "You cannot coat a weapon."}
    var item := inv.find_item(uid)
    if item.is_empty() or not (item.get("potion") is Dictionary) or not bool(item.potion.get("harmful", false)):
        return {"ok": false, "detail": "That is not a poison."}
    var weapon := inv.equipped_item("main_hand")
    if weapon.is_empty() or str(weapon.get("kind", "")) != "weapon":
        return {"ok": false, "detail": "You hold no weapon."}
    var effects := effects_of(module)
    var harmful: Array = (item.potion.get("effects", []) as Array).filter(func(x: Dictionary) -> bool: return bool(GMRules.effect(effects, str(x.effect)).get("harmful", false)))
    weapon["coating"] = {"name": str(item.get("name", "")), "effects": harmful, "hits": maxi(1, int(floor(_eval(rule.get("hits", "1"), _names(node)))))}
    inv.consume(str(item.get("uid", uid)))
    inv.touch()
    (GMItemDatabase._comp(node, "sheet") as GMSheetComponent).emit_event(&"weapon_coated", {"weapon": str(weapon.get("uid", "")), "poison": str(item.get("name", ""))})
    return {"ok": true, "detail": "You coat %s with %s." % [str(weapon.get("name", "")), str(item.get("name", ""))]}

## A coated weapon struck: the coating's effects land, and one hit is used.
static func on_hit(attacker: Node, target: Node, weapon: Dictionary) -> void:
    var coating: Dictionary = weapon.coating
    var module := module_for(attacker)
    if not module.is_empty() and is_instance_valid(target):
        _apply(attacker, target, {"id": "coating", "name": str(coating.get("name", ""))}, coating.get("effects", []), module)
    coating["hits"] = int(coating.get("hits", 1)) - 1
    if int(coating.hits) <= 0:
        weapon.erase("coating")
    var inv := GMItemDatabase._comp(attacker, "inventory") as GMInventoryComponent
    if inv != null:
        inv.touch()

# ------------------------------------------------------------------ enchanting in play

static func _needs_station(node: Node, en: Dictionary, at_station: bool) -> Dictionary:
    if not _station_ok(node, en, at_station):
        return {"ok": false, "detail": "You need to be at an enchanter."}
    return {}

## Bind a known effect to a carried item. Returns {ok, detail}.
static func enchant(node: Node, uid: String, effect_id: String, at_station := true) -> Dictionary:
    var module := module_for(node)
    var en := section(module, "enchanting")
    var inv := GMItemDatabase._comp(node, "inventory") as GMInventoryComponent
    var sheet := _sheet(node)
    if en.is_empty() or inv == null or sheet == null:
        return {"ok": false, "detail": "You cannot enchant."}
    var stop := _needs_station(node, en, at_station)
    if not stop.is_empty():
        return stop
    var item := inv.find_item(uid)
    if item.is_empty():
        return {"ok": false, "detail": "You carry no such item."}
    if not known_enchantments(node).has(effect_id):
        return {"ok": false, "detail": "You do not know that enchantment."}
    var result := enchant_result(module, effects_of(module), item, effect_id, _names(node))
    if not bool(result.ok):
        return result
    var reagent: Dictionary = result.reagent
    if int(reagent.count) > 0 and count_of(inv, str(reagent.base)) < int(reagent.count):
        var rb := GMItemDatabase._base(items_module_for(node), str(reagent.base))
        return {"ok": false, "detail": "You need %d %s." % [int(reagent.count), str(rb.get("name", reagent.base))]}
    _take(inv, str(reagent.base), int(reagent.count))
    _apply_bind(node, inv.find_item(uid), result)
    GMProgression.used(sheet, "craft", str(en.get("skill", "")), {"value": float(result.value)})
    sheet.emit_event(&"item_enchanted", {"uid": uid, "effect": effect_id, "magnitude": int(result.magnitude), "name": str(result.name), "changed": result.changed})
    return {"ok": true, "detail": _bound_text(result)}

static func _apply_bind(node: Node, item: Dictionary, result: Dictionary) -> void:
    item["affixes"] = result.affixes
    item["name"] = str(result.name)
    item["value"] = int(result.value)
    item["identified"] = true
    (GMItemDatabase._comp(node, "inventory") as GMInventoryComponent).touch()
    GMItemDatabase.sync(node)

static func _bound_text(result: Dictionary) -> String:
    var bits: Array = []
    for c in result.changed:
        var label := str(c.effect)
        for a in result.affixes:
            if str(a.get("effect", "")) == str(c.effect):
                label = str(a.get("name", c.effect))
        bits.append("%s %d%s" % [label, int(c.value), " (layer %d)" % int(c.layers) if bool(c.stacked) else ""])
    return "%s now carries %s." % [str(result.name), ", ".join(bits)]

## Infuse a carried item with a carried potion (or poison); the potion is used up. Returns {ok, detail}.
static func infuse(node: Node, uid: String, potion_uid: String, at_station := true) -> Dictionary:
    var module := module_for(node)
    var al := section(module, "alchemy")
    var inf: Dictionary = al.get("infuse", {}) if al.get("infuse") is Dictionary else {}
    var inv := GMItemDatabase._comp(node, "inventory") as GMInventoryComponent
    var sheet := _sheet(node)
    if al.is_empty() or inf.is_empty() or not bool(inf.get("enabled", true)) or inv == null or sheet == null:
        return {"ok": false, "detail": "You cannot infuse."}
    if not _station_ok(node, inf, at_station):
        return {"ok": false, "detail": "You need to be at an alchemy station."}
    var item := inv.find_item(uid)
    var potion := inv.find_item(potion_uid)
    if item.is_empty() or potion.is_empty() or not (potion.get("potion") is Dictionary) or item == potion:
        return {"ok": false, "detail": "Choose an item and a potion you carry."}
    var result := infuse_result(module, effects_of(module), item, potion.potion, _names(node))
    if not bool(result.ok):
        return result
    inv.consume(str(potion.get("uid", potion_uid)))
    _apply_bind(node, inv.find_item(uid), result)
    GMProgression.used(sheet, "craft", str(al.get("skill", "")), {"value": float(result.value)})
    sheet.emit_event(&"item_infused", {"uid": uid, "potion": str(potion.get("name", "")), "name": str(result.name), "changed": result.changed})
    return {"ok": true, "detail": _bound_text(result)}

## Fuse two carried items: the source's crafted effects move onto the target, stacking; the source is destroyed.
static func fuse(node: Node, uid: String, source_uid: String, at_station := true) -> Dictionary:
    var module := module_for(node)
    var st: Dictionary = module.get("stacking", {}) if module.get("stacking") is Dictionary else {}
    var fu: Dictionary = st.get("fuse", {}) if st.get("fuse") is Dictionary else {}
    var inv := GMItemDatabase._comp(node, "inventory") as GMInventoryComponent
    var sheet := _sheet(node)
    if fu.is_empty() or inv == null or sheet == null:
        return {"ok": false, "detail": "You cannot fuse."}
    if not _station_ok(node, fu, at_station):
        return {"ok": false, "detail": "You need to be at an enchanter."}
    var item := inv.find_item(uid)
    var source := inv.find_item(source_uid)
    if item.is_empty() or source.is_empty() or uid == source_uid:
        return {"ok": false, "detail": "Choose two different items you carry."}
    var result := fuse_result(module, effects_of(module), item, source, _names(node))
    if not bool(result.ok):
        return result
    inv.remove_item(str(source.get("uid", source_uid)))
    _apply_bind(node, inv.find_item(uid), result)
    sheet.emit_event(&"item_fused", {"uid": uid, "source": str(source.get("name", "")), "name": str(result.name), "changed": result.changed})
    return {"ok": true, "detail": _bound_text(result)}

## Take a magic item apart: it is destroyed, its effects become known, and reagents remain.
static func disenchant(node: Node, uid: String, at_station := true) -> Dictionary:
    var module := module_for(node)
    var en := section(module, "enchanting")
    var dis: Dictionary = en.get("disenchant", {}) if en.get("disenchant") is Dictionary else {}
    var inv := GMItemDatabase._comp(node, "inventory") as GMInventoryComponent
    var sheet := _sheet(node)
    if en.is_empty() or inv == null or sheet == null or not bool(dis.get("enabled", true)):
        return {"ok": false, "detail": "You cannot disenchant."}
    var stop := _needs_station(node, en, at_station)
    if not stop.is_empty():
        return stop
    var item := inv.find_item(uid)
    if item.is_empty():
        return {"ok": false, "detail": "You carry no such item."}
    var affixes: Array = item.get("affixes", [])
    if affixes.is_empty() or not bool(item.get("identified", true)):
        return {"ok": false, "detail": "It holds no magic you can read."}
    var effects := effects_of(module)
    var learns: Array = []
    if bool(dis.get("learns", true)):
        for a in affixes:
            var e := GMRules.effect(effects, str(a.get("effect", "")))
            var fits := false
            for kind in en.get("kinds", {}):
                if not trigger_for(en, str(kind), e).is_empty():
                    fits = true
            if fits and not learns.has(str(a.effect)):
                learns.append(str(a.effect))
    var n := {"affixes": float(affixes.size()), "item_level": float(item.get("item_level", 1)), "value": float(item.get("value", 0))}
    var base := str((en.get("reagent", {}) as Dictionary).get("base", ""))
    var yield_count := maxi(0, int(floor(_eval(dis.get("yield", "1"), n)))) if not base.is_empty() else 0
    inv.remove_item(str(item.get("uid", uid)))
    var book := _book(sheet)
    var fresh: Array = learns.filter(func(id: String) -> bool: return not (book.enchantments as Array).has(id))
    (book.enchantments as Array).append_array(fresh)
    sheet.mark_changed()
    _give(node, items_module_for(node), base, yield_count)
    sheet.emit_event(&"item_disenchanted", {"uid": uid, "learned": fresh, "reagents": yield_count})
    var words: Array = fresh.map(func(id: String) -> String: return str(GMRules.effect(effects, id).get("name", id)))
    return {"ok": true, "detail": "You take %s apart%s." % [str(item.get("name", "")), ". You learn: %s" % ", ".join(words) if not words.is_empty() else ""],
        "learned": fresh, "reagents": yield_count}

## What an agent or the GM sees: carried ingredients with known effects, known enchantments, stations near.
static func summary(node: Node) -> Dictionary:
    var module := module_for(node)
    var inv := GMItemDatabase._comp(node, "inventory") as GMInventoryComponent
    if module.is_empty() or inv == null:
        return {}
    var bases := ingredient_bases(items_module_for(node))
    var stock := {}
    for it in inv.items:
        if it is Dictionary and bases.has(str(it.get("base", ""))):
            stock[str(it.base)] = {"name": str(it.get("name", "")), "count": count_of(inv, str(it.base)), "known": known_of(node, bases[str(it.base)])}
    var near := {}
    for part in ["alchemy", "enchanting"]:
        var s := section(module, part)
        if not s.is_empty():
            near[part] = str(s.get("station", "")).is_empty() or (node is Node2D and not stations_near(node as Node2D, str(s.station)).is_empty())
    return {"ingredients": stock, "enchantments": known_enchantments(node), "can_work": near}
