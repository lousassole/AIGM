extends RefCounted
class_name GMItems
## Items (docs/ITEMS.md): generation from an items rules module, descriptions, and the rules that act on
## items a character carries: equipment effects, on-hit affixes, identification, durability, and use.
##
## generate() and describe() match mcp_server/items.py: both use the xorshift32 stream below, seeded by the
## FNV-1a hash of a seed string; tests/fixtures/item_vectors.json keeps the two in step.
## An item is a plain dictionary (see items.py). Items without a `module` (older loot, keys) still work as
## plain inventory entries; the rules here leave them alone.

const M := 0xFFFFFFFF
const CORPSE_SCENE := "res://scenes/corpse.tscn"
const LOOSE_KINDS := ["consumable", "ingredient", "material", "food"]  # no slot; left out of random gear
static var rng := RandomNumberGenerator.new()  # wear rolls; tests may seed it

class Rng:
    var x := 0
    func _init(seed_text: String) -> void:
        x = GMItems.fnv(seed_text)
        if x == 0:
            x = 0x9E3779B9
    func next() -> int:
        var v := x
        v ^= (v << 13) & GMItems.M
        v ^= v >> 17
        v ^= (v << 5) & GMItems.M
        x = v & GMItems.M
        return x
    func range(lo: int, hi: int) -> int:
        return lo if hi <= lo else lo + next() % (hi - lo + 1)
    ## A weighted choice by integer weights (default 100); null when nothing has weight.
    func pick(entries: Array, key := "rarity") -> Variant:
        var total := 0
        for e in entries:
            total += maxi(0, int(e.get(key, GMTuning.integer("items.default_rarity")))) if e is Dictionary else 1
        if total <= 0:
            return null
        var roll := next() % total
        for e in entries:
            roll -= maxi(0, int(e.get(key, GMTuning.integer("items.default_rarity")))) if e is Dictionary else 1
            if roll < 0:
                return e
        return null

static func fnv(text: String) -> int:
    var h := 2166136261
    for b in text.to_utf8_buffer():
        h ^= b
        h = (h * 16777619) & M
    return h

# ------------------------------------------------------------------ generation

## Round a scaled stat to items.stat_decimals places.
static func _round_stat(v: float) -> float:
    var m := pow(10.0, GMTuning.integer("items.stat_decimals"))
    return floor(v * m + 0.5) / m

static func item_level(module: Dictionary, distance: float, depth: float) -> int:
    var v := GMAdvancement.evaluate(str(module.get("item_level", "1")), {"distance": distance, "depth": depth})
    return clampi(int(floor(v)), 1, GMTuning.integer("items.max_level"))

## Item level for a region key ("r_<x>_<y>" or "r_<x>_<y>_d<depth>"): distance is the larger of |x| and |y|.
static func level_for_key(module: Dictionary, key: String) -> int:
    var parts := key.split("_")
    if parts.size() < 3:
        return 1
    var depth := int(parts[3].substr(1)) if parts.size() > 3 and parts[3].begins_with("d") else 0
    return item_level(module, maxf(absf(float(parts[1])), absf(float(parts[2]))), depth)

static func _tier(module: Dictionary, id: String) -> Dictionary:
    for t in module.get("tiers", []):
        if str(t.get("id", "")) == id:
            return t
    return {}

static func _base(module: Dictionary, id: String) -> Dictionary:
    for b in module.get("bases", []):
        if str(b.get("id", "")) == id:
            return b
    return {}

static func _fmt(text: String, parts: Dictionary) -> String:
    for k in parts:
        text = text.replace("{" + str(k) + "}", str(parts[k]))
    return " ".join(text.split(" ", false))

## One item from an items module. base: one base id; kinds: allowed base kinds (default: all but
## consumables); tier: force a tier. Returns {} when nothing fits.
static func generate(module: Dictionary, item_level_value: int, seed_text: String, base := "", kinds: Array = [], tier := "") -> Dictionary:
    var r := Rng.new(seed_text)
    var ilvl := clampi(item_level_value, 1, GMTuning.integer("items.max_level"))
    var bases: Array = (module.get("bases", []) as Array).filter(func(b: Dictionary) -> bool:
        return int(b.get("level", 1)) <= ilvl and (str(b.id) == base if not base.is_empty() else (kinds.has(str(b.get("kind", ""))) if not kinds.is_empty() else not LOOSE_KINDS.has(str(b.get("kind", ""))))))
    var chosen: Variant = r.pick(bases)
    if chosen == null:
        return {}
    var allowed: Array = (module.get("tiers", []) as Array).filter(func(t: Dictionary) -> bool:
        return int(t.get("min_level", 1)) <= ilvl and ((chosen.get("tiers", []) as Array).is_empty() or (chosen.tiers as Array).has(str(t.id))))
    if not tier.is_empty():
        allowed = allowed.filter(func(t: Dictionary) -> bool: return str(t.id) == tier)
    var t: Variant = r.pick(allowed)
    if t == null:
        return {}
    var unique: Variant = null
    if bool(t.get("unique", false)):
        var pool: Array = (module.get("uniques", []) as Array).filter(func(u: Dictionary) -> bool:
            return str(u.get("base", "")) == str(chosen.id) and int(u.get("level", 1)) <= ilvl)
        unique = r.pick(pool)
        if unique == null:
            t = _tier(module, str(t.get("fallback", "")))
            if (t as Dictionary).is_empty():
                return {}
    var quality := float(t.get("quality", 1.0))
    var mods := {}
    var base_mods: Dictionary = chosen.get("modifiers", {}) if chosen.get("modifiers") is Dictionary else {}
    for target in base_mods:
        var m: Dictionary = {}
        for k in base_mods[target]:
            m[k] = _round_stat(float(base_mods[target][k]) * quality) if k == "add" else float(base_mods[target][k])
        mods[target] = m
    var affixes: Array = []
    if unique != null:
        var i := 0
        for a in unique.get("affixes", []):
            var v: Array = a.get("value", [1, 1])
            affixes.append({"id": "%s_%d" % [unique.id, i], "type": "unique", "effect": str(a.effect), "trigger": str(a.get("trigger", "equipped")),
                "value": r.range(int(v[0]), int(v[1]))})
            i += 1
    else:
        var span: Array = t.get("affixes", [0, 0])
        var want := r.range(int(span[0]), int(span[1]))
        var used := {}
        var count := {"prefix": 0, "suffix": 0}
        var cap := {"prefix": int(t.get("prefixes", 0)), "suffix": int(t.get("suffixes", 0))}
        for _n in want:
            var pool: Array = (module.get("affixes", []) as Array).filter(func(a: Dictionary) -> bool:
                var kind := str(a.get("type", "prefix"))
                return int(count[kind]) < int(cap[kind]) and (a.get("kinds", []) as Array).has(str(chosen.get("kind", ""))) \
                    and ((a.get("slots", []) as Array).is_empty() or (a.slots as Array).has(str(chosen.get("slot", ""))) \
                        or (chosen.get("covers", []) as Array).any(func(c: Variant) -> bool: return (a.slots as Array).has(str(c)))) \
                    and int(a.get("level", 1)) <= ilvl and not used.has(str(a.get("group", a.id))))
            var a: Variant = r.pick(pool)
            if a == null:
                break
            used[str(a.get("group", a.id))] = true
            count[str(a.type)] = int(count[str(a.type)]) + 1
            var v: Array = a.get("value", [1, 1])
            affixes.append({"id": str(a.id), "type": str(a.type), "effect": str(a.effect), "trigger": str(a.get("trigger", "equipped")),
                "value": r.range(int(v[0]), int(v[1]))})
    var parts := {"base": str(chosen.get("name", chosen.id)), "tier": str(t.get("name", t.id)), "prefix": "", "suffix": "", "rare": "",
        "unique": str(unique.get("name", "")) if unique != null else ""}
    for a in affixes:
        for x in module.get("affixes", []):
            if str(x.get("id", "")) == str(a.id):
                parts[str(a.type)] = str(x.get("name", ""))
    if str(t.get("name_format", "")).contains("{rare}"):
        var names: Dictionary = module.get("rare_names", {})
        var first: Array = names.get("first", [])
        if first.is_empty():
            first = ["Nameless"]
        var seconds: Array = (names.get("second", {}) as Dictionary).get(str(chosen.get("kind", "")), [])
        if seconds.is_empty():
            seconds = ["Thing"]
        var a_name := str(first[r.next() % first.size()])
        parts["rare"] = "%s %s" % [a_name, str(seconds[r.next() % seconds.size()])]
    var name := _fmt(str(t.get("name_format", "{base}")), parts)
    if name.is_empty():
        name = str(parts.base)
    var ident: Dictionary = module.get("identification", {}) if module.get("identification") is Dictionary else {}
    var item := {"uid": "itm_%08x" % r.next(), "id": str(chosen.id), "module": str(module.get("module_id", "")), "base": str(chosen.id), "name": name,
        "kind": str(chosen.get("kind", "")), "slot": str(chosen.get("slot", "")), "tier": str(t.id), "item_level": ilvl,
        "weight": float(chosen.get("weight", 0.0)), "count": 1,
        "value": int(floor(float(chosen.get("value", 0)) * float(t.get("value", 1.0)) * (1.0 + GMTuning.number("items.value_per_affix") * affixes.size()))),
        "modifiers": mods, "affixes": affixes,
        "identified": not (bool(ident.get("enabled", false)) and (ident.get("tiers", []) as Array).has(str(t.id)))}
    if unique != null:
        item["unique"] = str(unique.id)
    var dur: Dictionary = module.get("durability", {}) if module.get("durability") is Dictionary else {}
    if bool(dur.get("enabled", false)) and (dur.get("kinds", []) as Array).has(str(chosen.get("kind", ""))) and int(chosen.get("durability", 0)) > 0:
        var top := int(floor(float(chosen.durability) * quality))
        item["durability"] = {"current": top, "max": top}
    if not str(chosen.get("art", "")).is_empty():
        item["art"] = str(chosen.art)
    if chosen.get("bag") is Array:
        item["bag"] = [int(chosen.bag[0]), int(chosen.bag[1])]
    if bool(chosen.get("stack", false)):
        item["stack"] = true
    if chosen.get("use") is Dictionary:
        item["use"] = (chosen.use as Dictionary).duplicate(true)
    for key in ["ingredient", "potion", "tool", "food"]:  # alchemy (docs/CRAFTING.md), tools (docs/TOOLS.md), food (docs/NEEDS.md)
        if chosen.get(key) is Dictionary:
            item[key] = (chosen[key] as Dictionary).duplicate(true)
    for key in ["damage_dice", "style", "proficiency", "ac", "dex_cap", "attack_bonus"]:  # d20 combat (docs/COMBAT.md)
        if chosen.has(key):
            item[key] = chosen[key]
    if not str(chosen.get("layer", "")).is_empty():
        item["layer"] = str(chosen.layer)
        item["covers"] = (chosen.get("covers", []) as Array).map(func(c: Variant) -> String: return str(c))
        item["armor"] = _round_stat(float(chosen.get("armor", 0)) * quality)
        if bool(chosen.get("sided", false)):
            set_side(item, "l" if r.next() % 2 == 0 else "r", chosen)
    return item

## Make a sided piece the left (l) or right (r) one: it covers that side's regions.
static func set_side(item: Dictionary, side: String, base: Dictionary = {}) -> void:
    if base.is_empty():
        base = _base(_module_of(item), str(item.get("base", "")))
    item["side"] = side
    item["covers"] = (base.get("covers", []) as Array).map(func(c: Variant) -> String: return "%s_%s" % [str(c), side])

## Body regions of a module: id -> {name, hit}; sided regions become <id>_l and <id>_r (docs/ITEMS.md).
static func regions(module: Dictionary) -> Dictionary:
    var body: Dictionary = module.get("body", {}) if module.get("body") is Dictionary else {}
    var sides: Dictionary = body.get("sides", {"l": "left", "r": "right"})
    var out := {}
    for reg in body.get("regions", []):
        if bool(reg.get("sided", false)):
            for s in sides:
                out["%s_%s" % [str(reg.id), s]] = {"name": "%s %s" % [str(sides[s]).capitalize(), str(reg.get("name", reg.id)).to_lower()], "hit": float(reg.get("hit", 0))}
        else:
            out[str(reg.id)] = {"name": str(reg.get("name", reg.id)), "hit": float(reg.get("hit", 0))}
    return out

## The layers of a module from the skin out: [id, ...].
static func layers(module: Dictionary) -> Array:
    var body: Dictionary = module.get("body", {}) if module.get("body") is Dictionary else {}
    return (body.get("layers", []) as Array).map(func(x: Variant) -> String: return str(x.get("id", "")) if x is Dictionary else str(x))

## What a drop yields: one item, or for a paired base (boots, gauntlets) usually a matched pair, each side its own
## piece. body.pairs.single_percent is the chance only one side drops. Matches items.drop in Python.
static func drop(module: Dictionary, item_level_value: int, seed_text: String, base := "", kinds: Array = [], tier := "") -> Array:
    var item := generate(module, item_level_value, seed_text, base, kinds, tier)
    return pair_up(module, item, seed_text) if not item.is_empty() else []

static func pair_up(module: Dictionary, item: Dictionary, seed_text: String) -> Array:
    var chosen := _base(module, str(item.get("base", "")))
    if not bool(chosen.get("pair", false)) or not item.has("side"):
        return [item]
    var r := Rng.new(seed_text + ":pair")
    var body: Dictionary = module.get("body", {}) if module.get("body") is Dictionary else {}
    if r.next() % 100 < int((body.get("pairs", {}) as Dictionary).get("single_percent", 0)):
        return [item]
    var other := item.duplicate(true)
    other["uid"] = "itm_%08x" % r.next()
    set_side(other, "r" if str(item.side) == "l" else "l", chosen)
    return [item, other] if str(item.side) == "l" else [other, item]

static func _num(v: float) -> String:
    return str(int(v)) if v == floor(v) else "%.1f" % v

## Lines a player or agent reads about an item.
static func describe(item: Dictionary, module: Dictionary = {}, effects: Dictionary = {}) -> Array:
    if module.is_empty():
        module = GMRules.module("items", str(item.get("module", "")))
    if module.is_empty():
        return [str(item.get("name", item.get("id", "item"))) + (" x%d" % int(item.count) if int(item.get("count", 1)) > 1 else "")]
    if effects.is_empty():
        effects = GMRules.effects_for(module)
    var t := _tier(module, str(item.get("tier", "")))
    var base := _base(module, str(item.get("base", "")))
    var known := bool(item.get("identified", true))
    var ident: Dictionary = module.get("identification", {}) if module.get("identification") is Dictionary else {}
    var title := str(item.get("name", "")) if known else _fmt(str(ident.get("name_format", "Unidentified {base}")), {"base": str(base.get("name", item.get("base", "")))})
    var body: Dictionary = module.get("body", {}) if module.get("body") is Dictionary else {}
    if not str(item.get("side", "")).is_empty():
        title = "%s (%s)" % [title, str((body.get("sides", {}) as Dictionary).get(str(item.side), item.side))]
    var lines: Array = [title, "%s %s, item level %d" % [str(t.get("name", item.get("tier", ""))), str(base.get("name", item.get("base", ""))), int(item.get("item_level", 1))]]
    if not str(item.get("layer", "")).is_empty():
        var reg := regions(module)
        var layer_name := str(item.layer)
        for x in body.get("layers", []):
            if str(x.get("id", "")) == str(item.layer):
                layer_name = str(x.get("name", item.layer))
        lines.append("%s layer: %s" % [layer_name, ", ".join((item.get("covers", []) as Array).map(func(c: Variant) -> String: return str((reg.get(str(c), {}) as Dictionary).get("name", c)).to_lower()))])
        if float(item.get("armor", 0)) > 0.0:
            lines.append("Armor %s" % _num(float(item.armor)))
    var mods: Dictionary = item.get("modifiers", {}) if item.get("modifiers") is Dictionary else {}
    for target in mods:
        if not (mods[target] as Dictionary).has("add"):
            continue
        var label := {}
        for e in effects.get("effects", []):
            if str(e.get("target", "")) == str(target) and str(e.get("op", "add")) == "add":
                label = e
                break
        var v := float(mods[target].add)
        lines.append(str(label.describe).replace("{v}", _num(v)) if not label.is_empty() else "%s +%s" % [target, _num(v)])
    if known:
        for a in item.get("affixes", []):
            var e := GMRules.effect(effects, str(a.get("effect", "")))
            var text := str(e.get("describe", a.get("effect", ""))).replace("{v}", _num(float(a.get("value", 0))))
            lines.append(text + (" on hit" if str(a.get("trigger", "")) == "on_hit" else ""))
    elif not (item.get("affixes", []) as Array).is_empty():
        lines.append("Its properties are hidden until it is identified.")
    if item.get("durability") is Dictionary:
        var d: Dictionary = item.durability
        lines.append("Broken" if int(d.get("current", 0)) <= 0 else "Durability %d/%d" % [int(d.get("current", 0)), int(d.get("max", 0))])
    if item.get("potion") is Dictionary:
        for x in item.potion.get("effects", []):
            var pe := GMRules.effect(effects, str(x.get("effect", "")))
            lines.append(str(pe.get("describe", pe.get("name", x.get("effect", "")))).replace("{v}", _num(float(x.get("magnitude", 0))))
                + (" for %ss" % _num(float(x.duration)) if float(x.get("duration", 0)) > 0.0 else ""))
    if item.get("food") is Dictionary:
        var bits: Array = []
        for k in item.food:
            if not ["spoils_hours", "sick", "rotten"].has(str(k)):
                bits.append("%s -%s" % [str(k).capitalize(), _num(float(item.food[k]))])
        lines.append("Food: %s" % ", ".join(bits))
        if item.has("fresh_until"):
            lines.append("Spoiled" if GMNeeds.spoiled(item) else "Fresh for %dh" % int(ceil((float(item.fresh_until) - GMNeeds.now()) / 60.0)))
    if item.get("coating") is Dictionary:
        lines.append("Coated: %s (%d hits)" % [str(item.coating.get("name", "")), int(item.coating.get("hits", 0))])
    if item.get("use") is Dictionary:
        var e := GMRules.effect(effects, str(item.use.get("effect", "")))
        lines.append("Use: " + str(e.get("describe", item.use.get("effect", ""))).replace("{v}", _num(float(item.use.get("value", 0)))))
    if int(item.get("count", 1)) > 1:
        lines.append("Count %d" % int(item.count))
    return lines

## Where a worn item sits, for people: "left foot, clothing" for a layered piece, else its slot.
static func worn_place(item: Dictionary, key := "") -> String:
    if str(item.get("layer", "")).is_empty():
        return (key if not key.is_empty() else str(item.get("slot", ""))).replace("_", " ")
    var module := _module_of(item)
    var reg := regions(module)
    var where: Array = (item.get("covers", []) as Array).map(func(c: Variant) -> String: return str((reg.get(str(c), {}) as Dictionary).get("name", c)).to_lower())
    return "%s, %s" % [", ".join(where.slice(0, 2)) + (" ..." if where.size() > 2 else ""), str(item.layer)]

static func title_of(item: Dictionary) -> String:
    return str(describe(item)[0])

# ------------------------------------------------------------------ characters and their gear

static func _runtime(node: Node) -> GMEntityRuntime:
    if not is_instance_valid(node):
        return null
    var runtime := node.get_node_or_null("RuntimeComponents") as GMEntityRuntime
    if runtime == null:
        for child in node.get_children():
            if child is GMEntityRuntime:
                return child
    return runtime

static func _comp(node: Node, kind: String) -> GMRuntimeComponent:
    var runtime := _runtime(node)
    return runtime.get_component_by_type(kind) if runtime != null else null

static func _module_of(item: Dictionary) -> Dictionary:
    return GMRules.module("items", str(item.get("module", "")))

static func is_broken(item: Dictionary) -> bool:
    return item.get("durability") is Dictionary and int(item.durability.get("current", 1)) <= 0

static func _known_ids(item: Dictionary) -> Array:
    if not str(item.get("unique", "")).is_empty():
        return [str(item.unique)]
    return (item.get("affixes", []) as Array).map(func(a: Dictionary) -> String: return str(a.get("id", "")))

# ------------------------------------------------------------------ tools (docs/TOOLS.md)

## Sound tools a character can use: carried ones (items module tools.carried), else only the main-hand one.
static func tools_of(node: Node) -> Array:
    var inv := _comp(node, "inventory") as GMInventoryComponent if is_instance_valid(node) else null
    if inv == null:
        return []
    var out: Array = []
    for it in inv.items:
        if not (it is Dictionary) or not (it.get("tool") is Dictionary) or is_broken(it):
            continue
        var rules: Dictionary = _module_of(it).get("tools", {}) if _module_of(it).get("tools") is Dictionary else {}
        if not bool(rules.get("enabled", true)):
            continue
        if not bool(rules.get("carried", true)) and str(inv.equipped.get("main_hand", "")) != str(it.get("uid", "")):
            continue
        out.append(it)
    return out

## The sound tool offering a function that has the most wear left, or {}.
static func tool_for(node: Node, function: String) -> Dictionary:
    var best := {}
    for it in tools_of(node):
        if (it.tool.get("functions", []) as Array).has(function):
            var left := int(it.durability.get("current", 0)) if it.get("durability") is Dictionary else 1 << 30
            var have := int(best.durability.get("current", 0)) if best.get("durability") is Dictionary else (1 << 30 if not best.is_empty() else -1)
            if left > have:
                best = it
    return best

## The best tool bonus to a skill among usable tools.
static func tool_bonus(node: Node, skill: String) -> float:
    var top := 0.0
    for it in tools_of(node):
        top = maxf(top, float((it.tool.get("bonus", {}) as Dictionary).get(skill, 0)))
    return top

## tool_<function> = 1 for each function a usable tool offers.
static func tool_names(node: Node) -> Dictionary:
    var out := {}
    for it in tools_of(node):
        for f in it.tool.get("functions", []):
            out["tool_%s" % str(f)] = 1.0
    return out

## Formula names about a character: effective attributes, skills, level, tool_<function>, and the item's level.
static func _names(node: Node, item: Dictionary) -> Dictionary:
    var names := {"item_level": float(item.get("item_level", 1))}
    names.merge(tool_names(node), true)
    var sheet := _comp(node, "sheet") as GMSheetComponent
    if sheet != null:
        for s in sheet.skill_attributes:
            names[str(s)] = 0.0
        for d in [sheet.skills, sheet.effective_attributes()]:
            for k in d:
                names[str(k)] = float(d[k])
        names["level"] = float(sheet.level)
    return names

## Give an item to a character. Stacks merge; a character who knows every property identifies it on sight.
## Returns {ok, detail, uid}: uid is the item's id in the pack, which differs from the item's own when it was taken.
static func receive(node: Node, item: Dictionary) -> Dictionary:
    var inv := _comp(node, "inventory") as GMInventoryComponent
    if inv == null:
        return {"ok": false, "detail": "this character carries nothing"}
    var it := item.duplicate(true)
    if it.get("food") is Dictionary:
        GMNeeds.stamp(it)  # when it spoils (docs/NEEDS.md)
    if it.has("uid") and not bool(it.get("stack", false)):  # the same seed makes the same uid: keep uids unique per pack
        var n := 2
        var uid := str(it.uid)
        while not inv.find_item(str(it.uid)).is_empty():
            it["uid"] = "%s_%d" % [uid, n]
            n += 1
    var by_knowledge := not bool(it.get("identified", true)) and _recognizes(node, it)
    if by_knowledge:
        it["identified"] = true
    if not inv.add_item(it):
        return {"ok": false, "detail": "no room for %s" % title_of(it)}
    return {"ok": true, "detail": "took %s%s" % [title_of(it), " (recognized)" if by_knowledge else ""], "uid": str(it.get("uid", it.get("id", "")))}

static func _recognizes(node: Node, item: Dictionary) -> bool:
    var ident: Dictionary = _module_of(item).get("identification", {})
    var sheet := _comp(node, "sheet") as GMSheetComponent
    var ids := _known_ids(item)
    return bool(ident.get("knowledge", false)) and sheet != null and not ids.is_empty() and ids.all(func(i: String) -> bool: return sheet.known_items.has(i))

## Identify a carried item. by: "skill" (knowledge first, then a check; one try per rank of the skill)
## or "magic" (always works). Returns {ok, detail}.
static func identify(node: Node, uid: String, by := "skill") -> Dictionary:
    var inv := _comp(node, "inventory") as GMInventoryComponent
    var item: Dictionary = inv.find_item(uid) if inv != null else {}
    if item.is_empty():
        return {"ok": false, "detail": "no such item: %s" % uid}
    if bool(item.get("identified", true)):
        return {"ok": true, "detail": "%s holds no secrets" % title_of(item)}
    var ident: Dictionary = _module_of(item).get("identification", {})
    if by == "magic" or not bool(ident.get("enabled", false)):
        return _reveal(node, inv, item, "by magic" if by == "magic" else "")
    if _recognizes(node, item):
        return _reveal(node, inv, item, "from what you already know")
    var check: Dictionary = ident.get("check", {}) if ident.get("check") is Dictionary else {}
    var sheet := _comp(node, "sheet") as GMSheetComponent
    if check.is_empty() or sheet == null:
        return {"ok": false, "detail": "only magic identifies %s" % title_of(item)}
    var r := _check(node, sheet, check, item)
    if r.has("error"):
        return {"ok": false, "detail": str(r.error)}
    if bool(r.success):
        return _reveal(node, inv, item, "(%s)" % r.text)
    var who := str(node.get_meta("gm_save_id", node.name))
    var tried: Dictionary = item.get("tried", {}) if item.get("tried") is Dictionary else {}
    tried[who] = int(sheet.skills.get(str(check.skill), 0))
    item["tried"] = tried
    inv.touch()
    return {"ok": false, "detail": "you cannot make sense of it (%s); improve %s to try again" % [r.text, check.skill]}

static func _check(node: Node, sheet: GMSheetComponent, check: Dictionary, item: Dictionary) -> Dictionary:
    var skill := str(check.get("skill", ""))
    var who := str(node.get_meta("gm_save_id", node.name))
    var tried: Dictionary = item.get("tried", {}) if item.get("tried") is Dictionary else {}
    var rank := int(sheet.skills.get(skill, 0))
    if tried.has(who) and int(tried[who]) >= rank:
        return {"error": "you already tried; improve %s to try again" % skill}
    return sheet.check(_check_spec(sheet, check, item))

static func _reveal(node: Node, inv: GMInventoryComponent, item: Dictionary, how: String) -> Dictionary:
    item["identified"] = true
    item.erase("tried")
    var sheet := _comp(node, "sheet") as GMSheetComponent
    if sheet != null:
        sheet.learn_items(_known_ids(item))
    inv.touch()
    inv.emit_event(&"item_identified", {"uid": str(item.get("uid", "")), "name": str(item.get("name", "")), "how": how})
    sync(node)
    return {"ok": true, "detail": "identified %s%s" % [str(item.get("name", "")), " " + how if not how.is_empty() else ""]}

## Repair a carried item: a kit (when the module names one), then a check. Magic repairs use restore().
static func repair(node: Node, uid: String) -> Dictionary:
    var inv := _comp(node, "inventory") as GMInventoryComponent
    var item: Dictionary = inv.find_item(uid) if inv != null else {}
    if item.is_empty():
        return {"ok": false, "detail": "no such item: %s" % uid}
    var dur: Dictionary = _module_of(item).get("durability", {})
    if not (item.get("durability") is Dictionary) or not bool(dur.get("enabled", false)):
        return {"ok": false, "detail": "%s does not wear" % title_of(item)}
    if int(item.durability.current) >= int(item.durability.max):
        return {"ok": true, "detail": "%s is sound" % title_of(item)}
    var rep: Dictionary = dur.get("repair", {}) if dur.get("repair") is Dictionary else {}
    var kit := str(rep.get("kit", ""))
    var by_tool := tool_for(node, str(rep.get("tool", ""))) if not str(rep.get("tool", "")).is_empty() else {}
    if not by_tool.is_empty() and str(by_tool.get("uid", "")) == uid:
        by_tool = {}  # a tool does not mend itself
    if not by_tool.is_empty():
        kit = ""
    if not kit.is_empty():
        var found := inv.find_item(kit)
        if found.is_empty():
            var kit_base := _base(_module_of(item), kit)
            return {"ok": false, "detail": "repairs need a %s" % str(kit_base.get("name", kit))}
        inv.consume(str(found.get("uid", kit)))
    var note := ""
    if rep.get("check") is Dictionary:
        var sheet := _comp(node, "sheet") as GMSheetComponent
        if sheet == null:
            return {"ok": false, "detail": "repairs take skill this character lacks"}
        var r := sheet.check(_check_spec(sheet, rep.check, item))
        if r.has("error"):
            return {"ok": false, "detail": str(r.error)}
        if not bool(r.success):
            return {"ok": false, "detail": "the repair failed (%s)" % r.text}
        note = " (%s)" % r.text
    var amount := int(floor(GMAdvancement.evaluate(str(rep.get("amount", "10")), _names(node, item))))
    return restore(node, uid, maxi(1, amount), note)

static func _check_spec(sheet: GMSheetComponent, check: Dictionary, item: Dictionary) -> Dictionary:
    var skill := str(check.get("skill", ""))
    var spec := {"attribute": str(sheet.skill_attributes.get(skill, "")), "skill": skill}
    var names := {"item_level": float(item.get("item_level", 1))}
    if check.has("dc"):
        spec["dc"] = floor(GMAdvancement.evaluate(str(check.dc), names))
    else:
        spec["difficulty"] = int(floor(GMAdvancement.evaluate(str(check.get("difficulty", "1")), names)))
    return spec

## Restore durability without a check (magic, or a repair that succeeded).
static func restore(node: Node, uid: String, amount: int, note := "") -> Dictionary:
    var inv := _comp(node, "inventory") as GMInventoryComponent
    var item: Dictionary = inv.find_item(uid) if inv != null else {}
    if item.is_empty() or not (item.get("durability") is Dictionary):
        return {"ok": false, "detail": "nothing to mend"}
    var was_broken := is_broken(item)
    item.durability["current"] = mini(int(item.durability.max), int(item.durability.current) + amount)
    inv.touch()
    inv.emit_event(&"item_repaired", {"uid": str(item.get("uid", "")), "name": str(item.get("name", "")), "durability": int(item.durability.current)})
    if was_broken:
        sync(node)
    return {"ok": true, "detail": "%s is at %d/%d%s" % [title_of(item), int(item.durability.current), int(item.durability.max), note]}

## Use a carried item with a `use` effect: drink, read, apply. target: another carried item, for item effects.
static func use(node: Node, uid: String, target := "") -> Dictionary:
    var inv := _comp(node, "inventory") as GMInventoryComponent
    var item: Dictionary = inv.find_item(uid) if inv != null else {}
    if item.is_empty():
        return {"ok": false, "detail": "no such item: %s" % uid}
    var needs := (Engine.get_main_loop() as SceneTree).root.get_node_or_null("GMNeeds")
    if item.get("food") is Dictionary and needs != null:  # survival needs (docs/NEEDS.md)
        if not (item.get("ingredient") is Dictionary):
            return needs.eat(node, item)
        var fed: Dictionary = needs.eat(node, item, false)
        var learned := GMCrafting.eat(node, item)
        return {"ok": true, "detail": "%s %s" % [str(fed.detail), str(learned.get("detail", "")).replace("You eat %s." % str(item.get("name", "")), "").strip_edges()]}
    if item.get("ingredient") is Dictionary:
        return GMCrafting.eat(node, item)
    if item.get("potion") is Dictionary:
        return GMCrafting.drink(node, item)
    var use_def: Dictionary = item.get("use", {}) if item.get("use") is Dictionary else {}
    if use_def.is_empty():
        return {"ok": false, "detail": "%s has no use" % title_of(item)}
    var e := GMRules.effect(GMRules.effects_for(_module_of(item)), str(use_def.get("effect", "")))
    var value := float(use_def.get("value", 0))
    var out := {}
    match str(e.get("apply", "")):
        "heal":
            var health := _comp(node, "health") as GMHealthComponent
            if health == null:
                return {"ok": false, "detail": "nothing to heal"}
            out = {"ok": true, "detail": "restored %s health" % _num(health.heal(value))}
        "modifier", "tick":
            var fx := _comp(node, "effects") as GMEffectsComponent
            if fx == null:
                return {"ok": false, "detail": "this character cannot take effects"}
            var built := _effect_parts([{"effect": e.id, "value": value}], GMRules.effects_for(_module_of(item)))
            fx.add_effect({"id": "use:%s" % str(item.get("base", uid)), "name": str(e.get("name", "")), "kind": "debuff" if bool(e.get("harmful", false)) else "buff",
                "duration": float(use_def.get("duration", GMTuning.number("items.use_duration"))), "source": "item", "modifiers": built.modifiers, "tick": built.tick})
            out = {"ok": true, "detail": "%s for %ss" % [str(e.get("name", "")), _num(float(use_def.get("duration", GMTuning.number("items.use_duration"))))]}
        "special":
            if target.is_empty() or target == uid:
                return {"ok": false, "detail": "%s needs another item as its target" % title_of(item)}
            match str(e.id):
                "identify":
                    out = identify(node, target, "magic")
                "repair":
                    out = restore(node, target, int(value), " by magic")
                _:
                    return {"ok": false, "detail": "%s cannot be used" % title_of(item)}
            if not bool(out.ok):
                return out
        _:
            return {"ok": false, "detail": "%s cannot be used" % title_of(item)}
    inv.emit_event(&"item_used", {"uid": str(item.get("uid", uid)), "name": str(item.get("name", "")), "effect": str(e.get("id", ""))})
    inv.consume(str(item.get("uid", uid)))
    return out

## Modifiers and ticks for a list of {effect, value}.
static func _effect_parts(list: Array, effects: Dictionary) -> Dictionary:
    var mods := {}
    var tick := {}
    for a in list:
        var e := GMRules.effect(effects, str(a.get("effect", "")))
        var v := float(a.get("value", 0)) * float(e.get("sign", 1))
        match str(e.get("apply", "")):
            "modifier":
                var target := str(e.get("target", ""))
                var m: Dictionary = mods.get(target, {})
                if str(e.get("op", "add")) == "percent":
                    m["mul"] = float(m.get("mul", 1.0)) * (1.0 + v / 100.0)
                else:
                    m["add"] = float(m.get("add", 0.0)) + v
                mods[target] = m
            "tick":
                tick["health"] = float(tick.get("health", 0.0)) + v
    return {"modifiers": mods, "tick": tick}

## Bring the "item:<uid>" effects in line with what the character has equipped. Changes nothing when they match.
static func sync(node: Node) -> void:
    var inv := _comp(node, "inventory") as GMInventoryComponent
    var fx := _comp(node, "effects") as GMEffectsComponent
    if inv == null or fx == null:
        return
    if inv.is_grid():
        inv.update_encumbrance()
    var wanted := {}
    for slot in inv.equipped:
        var item := inv.find_item(str(inv.equipped[slot]))
        if item.is_empty() or is_broken(item) or str(item.get("module", "")).is_empty():
            continue
        var list: Array = []
        if bool(item.get("identified", true)):
            list = (item.get("affixes", []) as Array).filter(func(a: Dictionary) -> bool: return str(a.get("trigger", "equipped")) == "equipped")
        var parts := _effect_parts(list, GMRules.effects_for(_module_of(item)))
        var mods: Dictionary = parts.modifiers
        if float(item.get("armor", 0.0)) > 0.0 and not hits_on(node):  # without hit locations, a piece's armor counts everywhere
            var armor_mod: Dictionary = mods.get("health.armor", {})
            armor_mod["add"] = float(armor_mod.get("add", 0.0)) + float(item.armor)
            mods["health.armor"] = armor_mod
        var base_mods: Dictionary = item.get("modifiers", {}) if item.get("modifiers") is Dictionary else {}
        for target in base_mods:
            var m: Dictionary = mods.get(target, {})
            if base_mods[target].has("add"):
                m["add"] = float(m.get("add", 0.0)) + float(base_mods[target].add)
            if base_mods[target].has("mul"):
                m["mul"] = float(m.get("mul", 1.0)) * float(base_mods[target].mul)
            mods[target] = m
        if mods.is_empty() and (parts.tick as Dictionary).is_empty():
            continue
        var id := "item:%s" % str(item.get("uid", ""))
        wanted[id] = {"id": id, "name": str(item.get("name", "")), "kind": "buff", "duration": 0.0, "source": "item", "modifiers": mods, "tick": parts.tick}
    for e in fx.effects.duplicate():
        if str(e.id).begins_with("item:") and not wanted.has(str(e.id)):
            fx.remove_effect(str(e.id), false)
    for id in wanted:
        var have: Dictionary = {}
        for e in fx.effects:
            if str(e.id) == id:
                have = e
        if have.is_empty() or _sig(have.modifiers) != _sig(wanted[id].modifiers) or _sig(have.tick) != _sig(wanted[id].tick) or str(have.name) != str(wanted[id].name):
            fx.add_effect(wanted[id])

static func _sig(v: Variant) -> String:
    if v is Dictionary:
        var keys: Array = (v as Dictionary).keys()
        keys.sort()
        return "{" + ",".join(keys.map(func(k: Variant) -> String: return "%s:%s" % [k, _sig(v[k])])) + "}"
    if v is float or v is int:
        return "%.3f" % float(v)
    return str(v)

## After a blow lands: the weapon's on-hit affixes, then wear on the weapon and on one piece of the target's armor.
static func on_attack(attacker: Node, target: Node) -> void:
    var inv := _comp(attacker, "inventory") as GMInventoryComponent
    var weapon: Dictionary = inv.equipped_item("main_hand") if inv != null else {}
    if not weapon.is_empty() and not is_broken(weapon) and bool(weapon.get("identified", true)):
        var effects := GMRules.effects_for(_module_of(weapon))
        for a in weapon.get("affixes", []):
            if str(a.get("trigger", "")) != "on_hit":
                continue
            var e := GMRules.effect(effects, str(a.get("effect", "")))
            if str(e.get("apply", "")) != "damage":  # lasting effects on hit (infusions): docs/CRAFTING.md
                if is_instance_valid(target) and not GMCrafting.module_for(attacker).is_empty():
                    GMCrafting._apply(attacker, target, {"id": "item:%s" % str(weapon.get("uid", "")), "name": str(weapon.get("name", ""))},
                        [{"effect": str(e.id), "magnitude": float(a.value), "duration": GMTuning.number("crafting.on_hit_duration")}], GMCrafting.module_for(attacker))
                continue
            var hurtbox := _comp(target, "hurtbox") as GMHurtboxComponent
            var health := _comp(target, "health") as GMHealthComponent
            var dealt := 0.0
            if hurtbox != null:
                dealt = hurtbox.receive_damage(float(a.value), attacker, StringName(str(e.get("damage_type", "magic"))))
            elif health != null:
                dealt = health.apply_damage(float(a.value), StringName(str(e.get("damage_type", "magic"))))
            if dealt > 0.0:
                inv.emit_event(&"item_effect", {"uid": str(weapon.get("uid", "")), "effect": str(e.id), "damage": dealt,
                    "target": str(target.get_meta("gm_save_id", target.name)) if is_instance_valid(target) else ""})
    if not weapon.is_empty() and weapon.get("coating") is Dictionary:
        GMCrafting.on_hit(attacker, target, weapon)
    if not weapon.is_empty():
        wear(attacker, weapon)
    var tinv := _comp(target, "inventory") as GMInventoryComponent
    if tinv != null and not hits_on(target):
        var pieces: Array = []
        for slot in tinv.equipped:
            var piece := tinv.find_item(str(tinv.equipped[slot]))
            if str(piece.get("kind", "")) == "armor" and piece.get("durability") is Dictionary and not is_broken(piece):
                pieces.append(piece)
        if not pieces.is_empty():
            wear(target, pieces[rng.randi() % pieces.size()])

## The items module whose body map a character wears gear by: its sheet system's, else the player's.
static func body_module(node: Node) -> Dictionary:
    var sheet := _comp(node, "sheet") as GMSheetComponent
    var system_id := sheet.system_id if sheet != null else str(GMSheetComponent.player_values().get("system_id", ""))
    return GMRules.for_system(system_id, "items")

static func _hits(module: Dictionary) -> Dictionary:
    var body: Dictionary = module.get("body", {}) if module.get("body") is Dictionary else {}
    return body.get("hits", {}) if body.get("hits") is Dictionary else {}

## Whether blows strike body regions, so worn pieces protect where they cover (docs/ITEMS.md, Hit locations).
static func hits_on(node: Node) -> bool:
    return _comp(node, "inventory") != null and bool(_hits(body_module(node)).get("enabled", false))

## A blow strikes a region chosen by the regions' hit weights. Every intact piece covering it adds its armor; the
## outermost one takes the wear. Returns the damage that gets through (at least hits.min_damage).
static func absorb(node: Node, amount: float, damage_type: StringName) -> float:
    if amount <= 0.0 or not hits_on(node):
        return amount
    var module := body_module(node)
    var hits := _hits(module)
    if not (hits.get("types", []) as Array).has(String(damage_type)):
        return amount
    var reg := regions(module)
    var total := 0.0
    for k in reg:
        total += float(reg[k].hit)
    if total <= 0.0:
        return amount
    var roll := rng.randf() * total
    var region := ""
    for k in reg:
        roll -= float(reg[k].hit)
        if roll < 0.0:
            region = str(k)
            break
    if region.is_empty():
        region = str(reg.keys()[-1])
    var inv := _comp(node, "inventory") as GMInventoryComponent
    var pieces := inv.worn_on(region)
    var armor := 0.0
    var outer := {}
    for p in pieces:
        if not is_broken(p):
            armor += float(p.get("armor", 0.0))
            if outer.is_empty():
                outer = p
    var through := minf(amount, maxf(float(hits.get("min_damage", 0)), amount - armor))
    if not outer.is_empty():
        wear(node, outer)
    inv.emit_event(&"hit_location", {"region": region, "region_name": str(reg[region].name), "armor": armor, "absorbed": amount - through,
        "piece": title_of(outer) if not outer.is_empty() else ""})
    return through

## One chance of wear: the module's wear_chance (the wearer's skills lower it); unbreakable items never wear.
static func wear(node: Node, item: Dictionary) -> void:
    if not (item.get("durability") is Dictionary) or is_broken(item):
        return
    var dur: Dictionary = _module_of(item).get("durability", {})
    if not bool(dur.get("enabled", false)):
        return
    if bool(item.get("identified", true)):
        for a in item.get("affixes", []):
            if str(a.get("effect", "")) == "unbreakable":
                return
    var chance := GMAdvancement.evaluate(str(dur.get("wear_chance", "0")), _names(node, item))
    if rng.randf() >= chance:
        return
    var inv := _comp(node, "inventory") as GMInventoryComponent
    item.durability["current"] = maxi(0, int(item.durability.current) - maxi(1, int(dur.get("loss", 1))))
    if inv != null:
        inv.touch()
        if is_broken(item):
            inv.emit_event(&"item_broken", {"uid": str(item.get("uid", "")), "name": str(item.get("name", ""))})
            sync(node)

## What an agent is told about its gear: equipped slots and every carried item with its description.
static func summary(node: Node) -> Dictionary:
    var inv := _comp(node, "inventory") as GMInventoryComponent
    if inv == null:
        return {}
    var items: Array = []
    for item in inv.items.slice(0, GMTuning.integer("agents.gear_items_shown")):
        if not (item is Dictionary):
            continue
        var uid := str(item.get("uid", item.get("id", "")))
        var entry := {"uid": uid, "name": title_of(item), "count": int(item.get("count", 1)),
            "equipped": inv.equipped.values().has(uid), "text": "; ".join(describe(item).slice(1))}
        if item.get("grid") is Dictionary:
            entry["at"] = [str(item.grid.get("in", "pack")), int(item.grid.get("x", 0)), int(item.grid.get("y", 0)), int(item.grid.get("a", 0))]
        for k in ["tier", "kind", "slot", "layer", "side"]:
            if item.has(k) and not str(item[k]).is_empty():
                entry[k] = str(item[k])
        if item.get("covers") is Array:
            entry["covers"] = (item.covers as Array).duplicate()
        if item.has("identified"):
            entry["identified"] = bool(item.identified)
        items.append(entry)
    var worn := {}
    for slot in inv.equipped:
        worn[slot] = title_of(inv.find_item(str(inv.equipped[slot])))
    var out := {"equipped": worn, "items": items, "weight": snappedf(inv.current_weight(), 0.1), "weight_capacity": snappedf(inv.capacity(), 0.1)}
    if inv.is_grid():
        var sizes := {}
        var all := inv.grids()
        for gid in all:
            sizes[gid] = "%dx%d" % [all[gid].x, all[gid].y]
        var enc := inv.encumbrance()
        out["grid"] = {"grids": sizes, "full": snappedf(inv.fullness(), 0.01)}
        out["load"] = snappedf(float(enc.load), 0.01)
        out["speed"] = snappedf(float(enc.speed), 0.01)
    if node is Node2D:
        var near: Array = []
        for c in containers_near(node as Node2D):
            var cinv := _comp(c, "inventory") as GMInventoryComponent
            near.append({"id": str(c.get_meta("gm_save_id", c.name)), "name": str(c.get_meta("gm_blueprint_context", {}).get("name", c.get_meta("gm_blueprint_context", {}).get("blueprint_id", "container"))),
                "opened": cinv.filled or cinv.loot_table.is_empty(), "items": cinv.items.slice(0, GMTuning.integer("agents.container_items_shown")).map(func(i: Dictionary) -> Dictionary: return {"uid": str(i.get("uid", i.get("id", ""))), "name": title_of(i)})})
        if not near.is_empty():
            out["containers"] = near
    return out

# ------------------------------------------------------------------ containers

## Move an item from one inventory to another (a chest, a corpse, a character): where it fits, or at
## place {in, x, y, a}. A stack moves whole. Returns {ok, detail, uid}.
static func transfer(from_node: Node, to_node: Node, uid: String, place: Dictionary = {}) -> Dictionary:
    var src := _comp(from_node, "inventory") as GMInventoryComponent
    var dst := _comp(to_node, "inventory") as GMInventoryComponent
    if src == null or dst == null:
        return {"ok": false, "detail": "nothing to move between"}
    var item := src.find_item(uid)
    if item.is_empty():
        return {"ok": false, "detail": "no such item: %s" % uid}
    if src.equipped.values().has(str(item.get("uid", ""))):
        return {"ok": false, "detail": "%s is worn; take it off first" % title_of(item)}
    if item.get("bag") is Array and src.is_grid() and GMGrid.occupancy(src.items, str(item.get("uid", "")), src.inv_module()).size() > 0:
        return {"ok": false, "detail": "empty %s first" % title_of(item)}
    var copy := item.duplicate(true)
    copy.erase("grid")
    var got := receive(to_node, copy)
    if not got.ok:
        return {"ok": false, "detail": "no room for %s" % title_of(item)}
    var note := ""
    if not place.is_empty() and dst.is_grid() and not dst.find_item(str(got.uid)).is_empty():
        var placed := dst.place(str(got.uid), str(place.get("in", "pack")), int(place.get("x", 0)), int(place.get("y", 0)), float(place.get("a", 0)))
        if not placed.ok:
            note = " (it went where it fit)"
    src.remove_item(str(item.get("uid", uid)))
    return {"ok": true, "detail": "moved %s%s" % [title_of(item), note], "uid": str(got.uid)}

## Fill a container from its loot table, once: the first time anyone opens it.
static func fill_container(node: Node, item_level := 1, seed_text := "") -> void:
    var inv := _comp(node, "inventory") as GMInventoryComponent
    if inv == null or inv.filled:
        return
    inv.filled = true
    if not inv.loot_table.is_empty():
        var table: Variant = GMFileUtil.read_json("res://content/loot_tables/%s.json" % inv.loot_table) if not inv.loot_table.contains("/") else null
        if table is Dictionary:
            var text := seed_text if not seed_text.is_empty() else str(node.get_meta("gm_save_id", node.name))
            var module := GMRules.for_system(str(GMSheetComponent.player_values().get("system_id", "")), "items")
            for item in GMLootTable.roll(table.get("entries", []), text.hash(), int(table.get("rolls", 1)), {"module": module, "item_level": item_level, "seed_text": text}):
                for piece in pair_up(module, item, "%s:%s" % [text, str(item.get("uid", ""))]):
                    receive(node, piece)
    inv.touch()

## Leave what a fallen character carried, worn gear included, plus `extra` (loot), in a corpse container at
## its feet. The corpse grid grows until everything fits. Returns the corpse, or null when nothing was carried.
## The corpse decays, and goes once emptied (inventory.corpse_decay_hours, inventory.empty_corpse_minutes).
static func leave_corpse(dead: Node2D, extra: Array = [], parent: Node = null) -> Node:
    var inv := _comp(dead, "inventory") as GMInventoryComponent
    var carried: Array = []
    if inv != null:
        for item in inv.items:
            if item is Dictionary:
                var copy: Dictionary = item.duplicate(true)
                copy.erase("grid")
                carried.append(copy)
    carried.append_array(extra.map(func(e: Dictionary) -> Dictionary: return e.duplicate(true)))
    if carried.is_empty():
        return null
    var module: Dictionary = inv.inv_module() if inv != null else {}
    if module.is_empty():
        module = GMRules.for_system(str(GMSheetComponent.player_values().get("system_id", "")), "inventory")
    var fallback: Array = GMTuning.ints("items.fallback_corpse")
    var size: Array = (module.get("containers", {}) as Dictionary).get("corpse", fallback) if module.get("containers") is Dictionary else fallback
    var w := int(size[0])
    var h := int(size[1])
    var placed: Array = []
    while true:
        placed.clear()
        var ok := true
        for item in carried:
            var spot := GMGrid.find_spot(GMGrid.occupancy(placed, "pack", module), Vector2i(w, h), item, module) if not module.is_empty() else {}
            if spot.is_empty() and not module.is_empty():
                ok = false
                break
            var copy: Dictionary = item.duplicate(true)
            if not spot.is_empty():
                spot["in"] = "pack"
                copy["grid"] = spot
            placed.append(copy)
        if ok or h >= GMTuning.integer("items.corpse_max_rows"):
            break
        h += GMTuning.integer("items.corpse_growth_rows")
    var who := str(dead.get_meta("gm_save_id", dead.name))
    var context := {"blueprint_id": "corpse", "name": "the remains of %s" % str(dead.get_meta("gm_blueprint_context", {}).get("name", who))}
    var clock := (Engine.get_main_loop() as SceneTree).root.get_node_or_null("GMClock")
    if clock != null:
        context["died_at"] = float(clock.get("minutes"))  # game minutes: the corpse decays from here (corpse_actor.gd)
    var regions := (Engine.get_main_loop() as SceneTree).root.get_node_or_null("GMRegions")
    if regions != null and not str(regions.get("world_id")).is_empty():
        context["region"] = regions.key_at(dead.global_position)
    var world := (Engine.get_main_loop() as SceneTree).root.get_node_or_null("GMWorld")
    var values := {"grid": [w, h], "module": str(module.get("module_id", "none")), "filled": true, "items": placed}
    var corpse: Node = world.spawn_entity(CORPSE_SCENE, parent if parent != null else dead.get_parent(), "corpse_%s" % who,
        {"components": [{"type": "inventory", "component_id": "inventory", "values": values}]}, context, {}) if world != null else null
    if corpse is Node2D:
        (corpse as Node2D).global_position = dead.global_position
    return corpse

## Inventories within reach of a character: chests, corpses, anything with an inventory and no sheet.
static func containers_near(node: Node2D, reach := -1.0) -> Array:
    if reach < 0.0:
        reach = GMTuning.number("items.container_reach")
    var out: Array = []
    for other in node.get_tree().get_nodes_in_group("gm_persistent"):
        if other == node or not (other is Node2D) or other.is_queued_for_deletion():
            continue
        if _comp(other, "inventory") != null and _comp(other, "sheet") == null and _comp(other, "health") == null \
                and (other as Node2D).global_position.distance_to(node.global_position) <= reach:
            out.append(other)
    out.sort_custom(func(a: Node2D, b: Node2D) -> bool: return a.global_position.distance_to(node.global_position) < b.global_position.distance_to(node.global_position))
    return out
