extends Node
## The player's crafting on screen (docs/CRAFTING.md).
## - alchemy (H): carried ingredients with the effects the player knows, pick some, see what they are known to
##   share, brew; eat one to learn it; coat the weapon with a poison.
## - enchanting (N): pick a carried item, then a known effect (enchant, at an enchanter) or a potion (infuse);
##   disenchant; mark an item and fuse its crafted effects into another.
## The rules live in GMCrafting; agents reach them through their own actions.

var picked: Array = []      # ingredient base ids for the brew
var stock_choice := ""      # ingredient base selected in the stock list
var poison_choice := ""     # poison uid selected for coating
var item_choice := ""       # item uid selected on the enchanting screen
var effect_choice := ""     # known effect selected
var potion_choice := ""     # potion uid selected for infusing
var marked := ""            # item uid marked as the fusing source
var alchemy_message := ""
var enchant_message := ""

func _ready() -> void:
    var ui := get_node_or_null("/root/GMUI")
    if ui == null:
        return
    ui.register_getter("alchemy.stock", func() -> Variant: return stock_rows())
    ui.register_getter("alchemy.chosen", func() -> Variant: return chosen_rows())
    ui.register_getter("alchemy.preview", func() -> Variant: return brew_text())
    ui.register_getter("alchemy.poisons", func() -> Variant: return potion_rows(true))
    ui.register_getter("alchemy.message", func() -> Variant: return alchemy_message)
    ui.register_getter("enchant.items", func() -> Variant: return item_rows())
    ui.register_getter("enchant.known", func() -> Variant: return known_rows())
    ui.register_getter("enchant.potions", func() -> Variant: return potion_rows(false))
    ui.register_getter("enchant.preview", func() -> Variant: return enchant_text())
    ui.register_getter("enchant.message", func() -> Variant: return enchant_message)
    ui.register_action("alchemy_pick", func(_args: Dictionary, sel: String) -> bool: return pick(sel))
    ui.register_action("alchemy_drop", func(_args: Dictionary, sel: String) -> bool:
        picked.erase(sel)
        return true)
    ui.register_action("alchemy_clear", func(_args: Dictionary, _sel: String) -> bool:
        picked.clear()
        return true)
    ui.register_action("alchemy_brew", func(_args: Dictionary, _sel: String) -> bool: return brew())
    ui.register_action("alchemy_eat", func(_args: Dictionary, _sel: String) -> bool: return eat())
    ui.register_action("alchemy_poison", func(_args: Dictionary, sel: String) -> bool:
        poison_choice = sel
        return true)
    ui.register_action("alchemy_coat", func(_args: Dictionary, _sel: String) -> bool: return _alc(GMCrafting.coat(player(), poison_choice)))
    ui.register_action("enchant_item", func(_args: Dictionary, sel: String) -> bool:
        item_choice = sel
        return true)
    ui.register_action("enchant_effect", func(_args: Dictionary, sel: String) -> bool:
        effect_choice = sel
        return true)
    ui.register_action("enchant_potion", func(_args: Dictionary, sel: String) -> bool:
        potion_choice = sel
        return true)
    ui.register_action("enchant_apply", func(_args: Dictionary, _sel: String) -> bool: return _ench(GMCrafting.enchant(player(), item_choice, effect_choice)))
    ui.register_action("enchant_infuse", func(_args: Dictionary, _sel: String) -> bool: return _ench(GMCrafting.infuse(player(), item_choice, potion_choice)))
    ui.register_action("enchant_disenchant", func(_args: Dictionary, _sel: String) -> bool:
        var ok := _ench(GMCrafting.disenchant(player(), item_choice))
        if ok:
            item_choice = ""
        return ok)
    ui.register_action("enchant_mark", func(_args: Dictionary, _sel: String) -> bool:
        marked = item_choice
        enchant_message = "Marked %s to fuse." % str(_inv().find_item(marked).get("name", "nothing")) if _inv() != null else ""
        return not marked.is_empty())
    ui.register_action("enchant_fuse", func(_args: Dictionary, _sel: String) -> bool:
        var ok := _ench(GMCrafting.fuse(player(), item_choice, marked))
        if ok:
            marked = ""
        return ok)

func player() -> Node:
    var agents := get_node_or_null("/root/GMAgents")
    var p: Variant = agents.get("player") if agents != null else null
    return p if is_instance_valid(p) else null

func _inv() -> GMInventoryComponent:
    return GMItemDatabase._comp(player(), "inventory") if is_instance_valid(player()) else null

func _alc(result: Dictionary) -> bool:
    alchemy_message = str(result.get("detail", ""))
    return bool(result.get("ok", false))

func _ench(result: Dictionary) -> bool:
    enchant_message = str(result.get("detail", ""))
    return bool(result.get("ok", false))

func open(screen: String) -> void:
    picked.clear()
    alchemy_message = ""
    enchant_message = ""
    var ui := get_node_or_null("/root/GMUI")
    if ui != null:
        ui.open_screen(screen)

# ------------------------------------------------------------------ alchemy

func _bases() -> Dictionary:
    return GMCrafting.ingredient_bases(GMCrafting.items_module_for(player()))

func _known_text(base: Dictionary) -> String:
    var al := GMCrafting.section(GMCrafting.module_for(player()), "alchemy")
    var effects := GMCrafting.effects_of(GMCrafting.module_for(player()))
    var known := GMCrafting.known_of(player(), base)
    var words: Array = []
    for e in (base.ingredient.get("effects", []) as Array):
        words.append(GMCrafting.effect_name(al, effects, str(e.effect)) if known.has(str(e.effect)) else "?")
    return ", ".join(words)

func stock_rows() -> Array:
    var inv := _inv()
    if inv == null:
        return []
    var bases := _bases()
    var out: Array = []
    var seen := {}
    for it in inv.items:
        var b := str(it.get("base", "")) if it is Dictionary else ""
        if bases.has(b) and not seen.has(b):
            seen[b] = true
            out.append({"id": b, "text": "%s%s x%d   %s" % ["* " if picked.has(b) else "", str(bases[b].name), GMCrafting.count_of(inv, b), _known_text(bases[b])]})
    return out

func chosen_rows() -> Array:
    var bases := _bases()
    return picked.map(func(b: String) -> Dictionary: return {"id": b, "text": str((bases.get(b, {}) as Dictionary).get("name", b))})

func pick(base: String) -> bool:
    stock_choice = base
    var al := GMCrafting.section(GMCrafting.module_for(player()), "alchemy")
    if base.is_empty() or picked.has(base):
        return false
    if picked.size() >= int((al.get("ingredients", [2, 3]) as Array)[-1]):
        alchemy_message = "No more ingredients fit this brew."
        return false
    picked.append(base)
    return true

## What the picked ingredients are known to share, from what the player knows (not the hidden truth).
func brew_text() -> String:
    var who := player()
    var module := GMCrafting.module_for(who)
    var al := GMCrafting.section(module, "alchemy")
    if al.is_empty() or picked.is_empty():
        return "Pick ingredients to brew."
    var bases := _bases()
    var counts := {}
    for b in picked:
        for id in GMCrafting.known_of(who, bases.get(b, {})):
            counts[id] = int(counts.get(id, 0)) + 1
    var effects := GMCrafting.effects_of(module)
    var shared: Array = counts.keys().filter(func(id: String) -> bool: return int(counts[id]) >= int(al.get("shared", 2)))
    var chance := clampf(GMCrafting._eval(al.get("chance", "100"), GMCrafting._names(who)), 0.0, 100.0)
    var words: Array = shared.map(func(id: String) -> String: return GMCrafting.effect_name(al, effects, id))
    return "Known to share: %s.   Chance %d%%." % ["nothing yet" if words.is_empty() else ", ".join(words), int(chance)]

func brew() -> bool:
    var ok := _alc(GMCrafting.brew(player(), picked.duplicate()))
    var inv := _inv()
    if inv != null:
        picked = picked.filter(func(b: String) -> bool: return GMCrafting.count_of(inv, b) > 0)
    return ok

func eat() -> bool:
    var inv := _inv()
    if inv == null or stock_choice.is_empty():
        alchemy_message = "Choose an ingredient."
        return false
    for it in inv.items:
        if it is Dictionary and str(it.get("base", "")) == stock_choice:
            var ok := _alc(GMItemDatabase.use(player(), str(it.get("uid", it.get("id", "")))))
            if GMCrafting.count_of(inv, stock_choice) == 0:
                picked.erase(stock_choice)
            return ok
    return false

func potion_rows(harmful_only: bool) -> Array:
    var inv := _inv()
    if inv == null:
        return []
    var out: Array = []
    for it in inv.items:
        if it is Dictionary and it.get("potion") is Dictionary and (not harmful_only or bool(it.potion.get("harmful", false))):
            out.append({"id": str(it.get("uid", "")), "text": "%s x%d" % [str(it.get("name", "")), maxi(1, int(it.get("count", 1)))]})
    return out

# ------------------------------------------------------------------ enchanting and infusing

func item_rows() -> Array:
    var inv := _inv()
    var module := GMCrafting.module_for(player())
    if inv == null or module.is_empty():
        return []
    var kinds := {}
    for part in GMCrafting.parts_of(module).values():
        for k in (part.get("kinds", {}) as Dictionary):
            kinds[k] = true
    var out: Array = []
    for it in inv.items:
        if it is Dictionary and kinds.has(str(it.get("kind", ""))):
            var magic: Array = (it.get("affixes", []) as Array).map(func(a: Dictionary) -> String:
                return "%s %d%s" % [str(a.get("name", a.get("effect", ""))), int(a.get("value", 0)), "x%d" % int(a.layers) if int(a.get("layers", 1)) > 1 else ""])
            out.append({"id": str(it.get("uid", "")), "text": "%s%s%s" % ["~ " if str(it.get("uid", "")) == marked else "", GMItemDatabase.title_of(it),
                ("   [%s]" % ", ".join(magic)) if not magic.is_empty() and bool(it.get("identified", true)) else ""]})
    return out

func known_rows() -> Array:
    var effects := GMCrafting.effects_of(GMCrafting.module_for(player()))
    return GMCrafting.known_enchantments(player()).map(func(id: String) -> Dictionary: return {"id": id, "text": str(GMRules.effect(effects, id).get("name", id))})

func enchant_text() -> String:
    var who := player()
    var inv := _inv()
    if inv == null:
        return ""
    var item := inv.find_item(item_choice)
    if item.is_empty():
        return "Choose an item."
    var module := GMCrafting.module_for(who)
    var lines: Array = []
    if not effect_choice.is_empty():
        var r := GMCrafting.enchant_result(module, GMCrafting.effects_of(module), item, effect_choice, GMCrafting._names(who))
        if bool(r.ok):
            var rb := GMItemDatabase._base(GMCrafting.items_module_for(who), str(r.reagent.base))
            lines.append("Enchant: %s   (needs %d %s, carrying %d)" % [GMCrafting._bound_text(r), int(r.reagent.count), str(rb.get("name", r.reagent.base)),
                GMCrafting.count_of(inv, str(r.reagent.base))])
        else:
            lines.append("Enchant: %s" % str(r.detail))
    var potion := inv.find_item(potion_choice)
    if potion.get("potion") is Dictionary:
        var r := GMCrafting.infuse_result(module, GMCrafting.effects_of(module), item, potion.potion, GMCrafting._names(who))
        lines.append("Infuse: %s" % (GMCrafting._bound_text(r) if bool(r.ok) else str(r.detail)))
    if not marked.is_empty() and marked != item_choice:
        var src := inv.find_item(marked)
        if not src.is_empty():
            var r := GMCrafting.fuse_result(module, GMCrafting.effects_of(module), item, src, GMCrafting._names(who))
            lines.append("Fuse %s in: %s" % [str(src.get("name", "")), GMCrafting._bound_text(r) if bool(r.ok) else str(r.detail)])
    return "\n".join(lines) if not lines.is_empty() else "Choose an effect or a potion."
