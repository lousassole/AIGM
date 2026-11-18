extends Node
class_name GMAppearanceManager
## GMAppearance: the appearance pool in the game, the player's character, and the character creator.
##
## The pool (content/appearance/catalog.json) is the GM's: slots, approved parts, palettes, and
## proportion morphs. A look is {"parts": {slot: part_id}, "colors": {channel: id or #rrggbb},
## "morphs": {id: value}}. Only approved parts are offered or drawn; pre-drawn art parts load
## through GMUI's asset checks (approved record, matching hash).
##
## Parts may carry tags (fantasy, gothic, street, ...). The GM sets a tag filter per campaign in
## content/appearance/campaigns.json; campaign_tags() reads the one for the active lore world. The
## creator and the player's character obey it. Plain validate(spec) stays approval-only, because
## NPC looks were already filtered when the GM's tools generated them.
##
## The player's character (a name and a look) is stored in the active profile. The creator screen
## edits a working copy; Confirm saves it and emits player_character_changed so the scene can redress
## the player. "Offer to the pool" writes the look to content/appearance/inbox/ for the GM to review;
## like the other bridges it works only while that folder exists.

var creator_target := ""   # entity id while the GM restyles an NPC; "" while the player edits their own look
## The GM's in-game tools (restyling NPCs in the creator). On in debug builds; a game turns them on or off.
var gm_tools := OS.is_debug_build()
var sheet_selected := ""   # "attribute:STR" or "skill:athletics" on the character sheet screen
var sheet_message := ""
signal player_character_changed(character: Dictionary)
signal creator_changed


var catalog_path := "res://content/appearance/catalog.json"
var inbox_path := "res://content/appearance/inbox"
var campaigns_path := "res://content/appearance/campaigns.json"
var catalog: Dictionary = {}
var creator_spec: Dictionary = {}
var creator_name := ""
var creator_category := ""
var creator_message := ""
var _textures: Dictionary = {}

func _ready() -> void:
    load_catalog()
    var ui := get_node_or_null("/root/GMUI")
    if ui == null:
        return
    ui.register_getter("creator.categories", func() -> Variant: return _categories())
    ui.register_getter("creator.options", func() -> Variant: return _options())
    ui.register_getter("creator.category.name", func() -> Variant: return _category_name())
    ui.register_getter("creator.summary", func() -> Variant: return summary_text(creator_spec))
    ui.register_getter("creator.name", func() -> Variant: return creator_name if not creator_name.is_empty() else "(unnamed)")
    ui.register_getter("creator.message", func() -> Variant: return creator_message)
    # The player's character sheet: level, experience, and raises (docs/ADVANCEMENT.md).
    ui.register_getter("sheet.title", func() -> Variant: return _sheet_title())
    ui.register_getter("sheet.progress", func() -> Variant: return _sheet_progress())
    ui.register_getter("sheet.attributes", func() -> Variant: return _sheet_items("attribute"))
    ui.register_getter("sheet.skills", func() -> Variant: return _sheet_items("skill"))
    ui.register_getter("sheet.message", func() -> Variant: return sheet_message)
    ui.register_action("sheet_select", func(_args: Dictionary, sel: String) -> bool:
        sheet_selected = sel
        return true)
    ui.register_action("sheet_raise", func(_args: Dictionary, _sel: String) -> bool: return raise_selected())
    ui.register_getter("creator.title", func() -> Variant: return "Restyle %s" % creator_name if not creator_target.is_empty() else "Character")
    ui.register_getter("creator.restyling", func() -> Variant: return not creator_target.is_empty())
    ui.register_getter("creator.color_free", func() -> Variant: return _free_channel() != "")
    ui.register_getter("creator.color", func() -> Variant: return _channel_hex(_free_channel()))
    ui.register_action("creator_color", func(_args: Dictionary, sel: String) -> bool: return pick_color(sel))
    ui.register_action("creator_category", func(_args: Dictionary, sel: String) -> bool: return select_category(sel))
    ui.register_action("creator_pick", func(_args: Dictionary, sel: String) -> bool: return pick(sel))
    ui.register_action("creator_randomize", func(_args: Dictionary, _sel: String) -> bool: return randomize_look())
    ui.register_action("creator_name", func(_args: Dictionary, text: String) -> bool: return set_creator_name(text))
    ui.register_action("creator_confirm", func(_args: Dictionary, _sel: String) -> bool: return confirm())
    ui.register_action("creator_offer", func(_args: Dictionary, _sel: String) -> bool: return offer_to_pool())

# ------------------------------------------------------------------- the pool

func load_catalog() -> bool:
    var data: Variant = GMFileUtil.read_json(catalog_path)
    catalog = data if data is Dictionary and data.get("slots") is Array and data.get("parts") is Dictionary and data.get("channels") is Dictionary else {}
    _textures.clear()
    return not catalog.is_empty()

## Whether a part fits a tag filter {"allow": [...], "block": [...]}. Untagged parts fit every filter.
static func fits(part: Dictionary, tags: Dictionary) -> bool:
    var own: Array = part.get("tags", []) if part.get("tags", []) is Array else []
    var allow: Array = tags.get("allow", []) if tags.get("allow", []) is Array else []
    var block: Array = tags.get("block", []) if tags.get("block", []) is Array else []
    var allowed := own.is_empty() or allow.is_empty()
    for t in own:
        if block.has(t):
            return false
        allowed = allowed or allow.has(t)
    return allowed

## The tag filter of the campaign being played (the active lore world, else "default"); {} when the GM set none.
func campaign_tags() -> Dictionary:
    var data: Variant = GMFileUtil.read_json(campaigns_path) if FileAccess.file_exists(campaigns_path) else null
    var lore := get_node_or_null("/root/GMLore")
    var campaign := str(lore.world_id) if lore != null and not str(lore.world_id).is_empty() else "default"
    var found: Variant = data.get("campaigns", {}).get(campaign) if data is Dictionary and data.get("campaigns") is Dictionary else null
    return found if found is Dictionary else {}

func usable_parts(slot: String, tags: Dictionary = {}) -> Array:
    var out: Array = []
    for part_id in catalog.get("parts", {}):
        var part: Dictionary = catalog.parts[part_id]
        if str(part.get("slot", "")) == slot and str(part.get("status", "approved")) == "approved" and fits(part, tags):
            out.append(str(part_id))
    return out

func _slot(id: String) -> Dictionary:
    for slot in catalog.get("slots", []):
        if str(slot.id) == id:
            return slot
    return {}

func _morph(id: String) -> Dictionary:
    for m in catalog.get("morphs", []):
        if str(m.id) == id:
            return m
    return {}

func _palette_has(channel: Dictionary, value: Variant) -> bool:
    for c in channel.get("palette", []):
        if str(c.id) == str(value):
            return true
    return false

## Problems with a look. Empty means every part is approved, every color allowed, every morph in range.
## With a tag filter, every part must also fit it.
func validate(spec: Variant, tags: Dictionary = {}) -> Array[String]:
    var errors: Array[String] = []
    if catalog.is_empty():
        return ["there is no appearance pool"]
    if not (spec is Dictionary) or not (spec.get("parts", {}) is Dictionary) or not (spec.get("colors", {}) is Dictionary) or not (spec.get("morphs", {}) is Dictionary):
        return ["a look has parts, colors, and morphs"]
    var parts: Dictionary = spec.get("parts", {})
    for slot_id in parts:
        if _slot(str(slot_id)).is_empty():
            errors.append("unknown slot %s" % slot_id)
        elif not str(parts[slot_id]).is_empty() and not usable_parts(str(slot_id)).has(str(parts[slot_id])):
            errors.append("%s: %s is not an approved part" % [slot_id, parts[slot_id]])
        elif not str(parts[slot_id]).is_empty() and not fits(catalog.parts[str(parts[slot_id])], tags):
            errors.append("%s: %s does not fit this campaign" % [slot_id, parts[slot_id]])
    for slot in catalog.slots:
        if bool(slot.get("required", false)) and str(parts.get(str(slot.id), "")).is_empty():
            errors.append("%s: a part is required" % slot.id)
    var colors: Dictionary = spec.get("colors", {})
    for channel_id in catalog.channels:
        var channel: Dictionary = catalog.channels[channel_id]
        var value: Variant = colors.get(channel_id)
        var free_ok := bool(channel.get("free", false)) and value is String and (value as String).length() == 7 and (value as String).begins_with("#") and (value as String).substr(1).is_valid_hex_number()
        if value == null or not (_palette_has(channel, value) or free_ok):
            errors.append("color %s is missing or not allowed" % channel_id)
    for channel_id in colors:
        if not catalog.channels.has(channel_id):
            errors.append("unknown color channel %s" % channel_id)
    var morphs: Dictionary = spec.get("morphs", {})
    for morph_id in morphs:
        var m := _morph(str(morph_id))
        var v: Variant = morphs[morph_id]
        if m.is_empty() or not (v is float or v is int) or float(v) < float(m.min) - 0.0001 or float(v) > float(m.max) + 0.0001:
            errors.append("morph %s is unknown or out of range" % morph_id)
    return errors

func normalize(spec: Dictionary) -> Dictionary:
    var parts := {}
    for slot in catalog.get("slots", []):
        var part_id := str(spec.get("parts", {}).get(str(slot.id), ""))
        if not part_id.is_empty():
            parts[str(slot.id)] = part_id
    var colors := {}
    for channel_id in catalog.get("channels", {}):
        colors[channel_id] = spec.get("colors", {}).get(channel_id, "")
    var morphs := {}
    for m in catalog.get("morphs", []):
        morphs[str(m.id)] = snappedf(float(spec.get("morphs", {}).get(str(m.id), m.get("default", 1.0))), 0.001)
    return {"parts": parts, "colors": colors, "morphs": morphs}

## The first preset, or the first approved part of each required slot.
func default_spec(tags: Dictionary = {}) -> Dictionary:
    var presets: Dictionary = catalog.get("presets", {})
    var names := presets.keys()
    names.sort()
    for name in names:
        if validate(presets[name], tags).is_empty():
            return normalize(presets[name])
    var parts := {}
    for slot in catalog.get("slots", []):
        var options := usable_parts(str(slot.id), tags)
        if bool(slot.get("required", false)) and not options.is_empty():
            parts[str(slot.id)] = options[0]
    var colors := {}
    for channel_id in catalog.get("channels", {}):
        colors[channel_id] = str(catalog.channels[channel_id].palette[0].id)
    return normalize({"parts": parts, "colors": colors, "morphs": {}})

func random_spec(rng: RandomNumberGenerator, tags: Dictionary = {}) -> Dictionary:
    var parts := {}
    for slot in catalog.get("slots", []):
        var options := usable_parts(str(slot.id), tags)
        if not options.is_empty() and (bool(slot.get("required", false)) or GMTuning.strings("appearance.always_dressed").has(str(slot.id)) or rng.randf() < GMTuning.number("appearance.optional_part_chance")):
            parts[str(slot.id)] = options[rng.randi_range(0, options.size() - 1)]
    var colors := {}
    for channel_id in catalog.get("channels", {}):
        var palette: Array = catalog.channels[channel_id].palette
        colors[channel_id] = str(palette[rng.randi_range(0, palette.size() - 1)].id)
    var morphs := {}
    for m in catalog.get("morphs", []):
        morphs[str(m.id)] = rng.randf_range(float(m.min), float(m.max))
    return normalize({"parts": parts, "colors": colors, "morphs": morphs})

func color_of(channel_id: String, value: Variant) -> Color:
    var channel: Dictionary = catalog.get("channels", {}).get(channel_id, {})
    for c in channel.get("palette", []):
        if str(c.id) == str(value):
            return Color.from_string(str(c.color), Color.MAGENTA)
    return Color.from_string(str(value), Color.MAGENTA) if str(value).begins_with("#") else Color.MAGENTA

## A pre-drawn art part: loads only when its asset record is approved and the file matches its hash.
func texture_for(asset_id: String) -> Texture2D:
    if _textures.has(asset_id):
        return _textures[asset_id]
    var ui := get_node_or_null("/root/GMUI")
    var record: Variant = GMFileUtil.read_json("res://content/ui/assets/%s.json" % asset_id) if asset_id.find("/") < 0 and asset_id.find("..") < 0 else null
    var tex: Texture2D = null
    if ui != null and record is Dictionary:
        var asset := {"id": asset_id, "sha256": str(record.get("sha256", "")), "file": str(record.get("file", "")), "format": str(record.get("format", ""))}
        if str(ui._asset_problem(asset)).is_empty():
            tex = ui._texture_for(asset)
    _textures[asset_id] = tex
    return tex

## Short text for the creator: the chosen part names.
func summary_text(spec: Dictionary) -> String:
    var names: Array = []
    for slot in catalog.get("slots", []):
        var part: Variant = catalog.get("parts", {}).get(str(spec.get("parts", {}).get(str(slot.id), "")))
        if part is Dictionary:
            names.append("%s: %s" % [slot.get("name", slot.id), part.get("name", "")])
    return ", ".join(names)

# --------------------------------------------------------- the player's character

func _character_path() -> String:
    var profiles := get_node_or_null("/root/GMProfiles")
    if profiles == null or str(profiles.get_active_id()).is_empty():
        return ""
    return profiles.profile_path(profiles.get_active_id(), "character.json")

## The active profile's character {name, spec}; the campaign's default look when none is saved, or when
## the saved one no longer validates or does not fit the campaign's tags.
func player_character() -> Dictionary:
    var tags := campaign_tags()
    var path := _character_path()
    var saved: Variant = GMFileUtil.read_json(path) if not path.is_empty() and FileAccess.file_exists(path) else null
    if saved is Dictionary and validate(saved.get("spec"), tags).is_empty():
        return {"name": str(saved.get("name", "")).left(GMTuning.integer("appearance.name_max")), "spec": normalize(saved.spec)}
    return {"name": "", "spec": default_spec(tags)}

func save_player_character(character_name: String, spec: Dictionary) -> Dictionary:
    var problems := validate(spec, campaign_tags())
    if not problems.is_empty():
        return {"ok": false, "detail": "; ".join(problems)}
    var path := _character_path()
    if path.is_empty():
        return {"ok": false, "detail": "no active profile to save the character in"}
    var character := {"name": _clean_name(character_name), "spec": normalize(spec)}
    if GMFileUtil.write_atomic(path, JSON.stringify(character, "  ").to_utf8_buffer()) != OK:
        return {"ok": false, "detail": "could not write the character"}
    player_character_changed.emit(character)
    return {"ok": true, "detail": "saved"}

## Control characters become spaces and runs of whitespace collapse, the same as the Python side does.
static func _clean_name(text: String) -> String:
    var out := ""
    for ch in text:
        out += ch if ch.unicode_at(0) >= 32 else " "
    return " ".join(out.split(" ", false)).left(GMTuning.integer("appearance.name_max"))

## Put a look on an entity: updates its appearance component, or adds a plain avatar when it has none.
func apply_to_entity(entity: Node, spec: Dictionary) -> bool:
    if entity == null or not validate(spec).is_empty():
        return false
    var runtime := entity.get_node_or_null("RuntimeComponents")
    var component: Variant = runtime.get_component_by_type("appearance") if runtime != null and runtime.has_method("get_component_by_type") else null
    if component != null:
        component.set_spec(spec)
        return true
    var avatar := entity.get_node_or_null("Avatar") as GMAvatar
    if avatar == null:
        avatar = GMAvatar.new()
        avatar.name = "Avatar"
        entity.add_child(avatar)
        entity.move_child(avatar, 0)
        entity.set_meta("gm_avatar_active", true)
        if entity is CanvasItem:
            (entity as CanvasItem).queue_redraw()
    avatar.set_spec(normalize(spec))
    return true

# -------------------------------------------------------------------- the creator

func open_creator() -> bool:
    if catalog.is_empty():
        return false
    var current := player_character()
    creator_target = ""
    creator_spec = current.spec
    creator_name = current.name
    creator_category = "preset"
    creator_message = ""
    creator_changed.emit()
    var ui := get_node_or_null("/root/GMUI")
    return ui != null and ui.open_screen("character_creator")

func _categories() -> Array:
    var out: Array = [{"id": "preset", "text": "Presets"}]
    for slot in catalog.get("slots", []):
        out.append({"id": "slot:%s" % slot.id, "text": str(slot.get("name", slot.id))})
    for channel_id in catalog.get("channels", {}):
        out.append({"id": "color:%s" % channel_id, "text": str(catalog.channels[channel_id].get("name", channel_id))})
    for m in catalog.get("morphs", []):
        out.append({"id": "morph:%s" % m.id, "text": str(m.get("name", m.id))})
    return out

func _category_name() -> String:
    for c in _categories():
        if str(c.id) == creator_category:
            return str(c.text)
    return ""

func _morph_steps(m: Dictionary) -> Array:
    var steps := maxi(2, int(m.get("steps", 5)))
    var out: Array = []
    for i in steps:
        out.append(snappedf(lerpf(float(m.min), float(m.max), float(i) / float(steps - 1)), 0.001))
    return out

func _options() -> Array:
    var out: Array = []
    var kind := creator_category.get_slice(":", 0)
    var id := creator_category.get_slice(":", 1) if creator_category.contains(":") else ""
    match kind:
        "preset":
            var names: Array = catalog.get("presets", {}).keys()
            names.sort()
            for name in names:
                if validate(catalog.presets[name], campaign_tags()).is_empty():
                    out.append({"id": str(name), "text": str(catalog.presets[name].get("name", name))})
        "slot":
            var current := str(creator_spec.get("parts", {}).get(id, ""))
            if not bool(_slot(id).get("required", false)):
                out.append({"id": "", "text": "%sNone" % ("> " if current.is_empty() else "")})
            for part_id in usable_parts(id, campaign_tags()):
                out.append({"id": part_id, "text": "%s%s" % ["> " if part_id == current else "", catalog.parts[part_id].get("name", part_id)]})
        "color":
            var chosen := str(creator_spec.get("colors", {}).get(id, ""))
            if chosen.begins_with("#"):  # a free color from the picker
                out.append({"id": chosen, "text": "> Custom %s" % chosen})
            for c in catalog.get("channels", {}).get(id, {}).get("palette", []):
                out.append({"id": str(c.id), "text": "%s%s" % ["> " if str(c.id) == chosen else "", str(c.id).capitalize()]})
        "morph":
            var m := _morph(id)
            var value := float(creator_spec.get("morphs", {}).get(id, m.get("default", 1.0)))
            var steps := _morph_steps(m)
            var words: Array = m.get("words", [])
            for i in steps.size():
                var label := str(words[i]).capitalize() if i < words.size() else "%d%%" % roundi(float(steps[i]) * 100.0)
                out.append({"id": str(steps[i]), "text": "%s%s" % ["> " if is_equal_approx(float(steps[i]), value) else "", label]})
    return out

func select_category(category: String) -> bool:
    for c in _categories():
        if str(c.id) == category:
            creator_category = category
            creator_changed.emit()
            return true
    return false

## Choose an option of the current category. Refuses anything that would make the look invalid.
func pick(option: String) -> bool:
    var kind := creator_category.get_slice(":", 0)
    var id := creator_category.get_slice(":", 1) if creator_category.contains(":") else ""
    var next := creator_spec.duplicate(true)
    match kind:
        "preset":
            if not catalog.get("presets", {}).has(option):
                return false
            next = normalize(catalog.presets[option])
        "slot":
            if option.is_empty():
                (next.parts as Dictionary).erase(id)
            else:
                next.parts[id] = option
        "color":
            next.colors[id] = option
        "morph":
            if not option.is_valid_float():
                return false
            next.morphs[id] = float(option)
        _:
            return false
    if not validate(next, campaign_tags()).is_empty():
        return false
    creator_spec = normalize(next)
    creator_message = ""
    creator_changed.emit()
    return true

func randomize_look() -> bool:
    var rng := RandomNumberGenerator.new()
    rng.randomize()  # a player's own dice: not part of the seeded simulation
    creator_spec = random_spec(rng, campaign_tags())
    creator_message = ""
    creator_changed.emit()
    return true

func set_creator_name(text: String) -> bool:
    if not creator_target.is_empty():
        return false  # an NPC's name belongs to its character sheet
    creator_name = _clean_name(text)
    creator_changed.emit()
    return true

## GM tools: open the creator on an NPC's look. Confirm restyles the NPC; the name stays the character's.
func open_creator_for(entity: Node) -> bool:
    if not gm_tools or catalog.is_empty() or entity == null:
        return false
    var runtime := entity.get_node_or_null("RuntimeComponents")
    var component: Variant = runtime.get_component_by_type("appearance") if runtime != null and runtime.has_method("get_component_by_type") else null
    var id := str(entity.get_meta("gm_save_id", ""))
    if id.is_empty():
        return false
    var context: Variant = entity.get_meta("gm_blueprint_context", {})
    creator_target = id
    creator_spec = normalize(component.spec) if component != null and validate(component.spec).is_empty() else default_spec(campaign_tags())
    creator_name = str(context.get("name", id)) if context is Dictionary else id
    creator_category = "preset"
    creator_message = ""
    creator_changed.emit()
    var ui := get_node_or_null("/root/GMUI")
    return ui != null and ui.open_screen("character_creator")

func _confirm_restyle() -> bool:
    var agents := get_node_or_null("/root/GMAgents")
    var node: Node = agents._find(creator_target) if agents != null else null
    var problems := validate(creator_spec, campaign_tags())
    if node == null or not problems.is_empty() or not apply_to_entity(node, creator_spec):
        creator_message = "; ".join(problems) if not problems.is_empty() else "%s is no longer here" % creator_target
        creator_changed.emit()
        return false
    var events := get_node_or_null("/root/GMEvents")
    if events != null:  # the NPC's agent observes it; its living sheet picks the look up from the game
        events.publish(&"appearance.restyled", {"entity_id": creator_target, "spec": creator_spec.duplicate(true), "text": summary_text(creator_spec), "by": "gm"})
    creator_message = "Restyled %s." % creator_name
    creator_target = ""
    creator_changed.emit()
    var ui := get_node_or_null("/root/GMUI")
    if ui != null:
        ui.close_screen("character_creator")
    return true

## The free-color channel of the selected creator category ("primary", "secondary"), or "".
func _free_channel() -> String:
    if not creator_category.begins_with("color:"):
        return ""
    var id := creator_category.get_slice(":", 1)
    return id if bool(catalog.get("channels", {}).get(id, {}).get("free", false)) else ""

func _channel_hex(channel_id: String) -> String:
    if channel_id.is_empty():
        return ""
    var value := str(creator_spec.get("colors", {}).get(channel_id, ""))
    if value.begins_with("#"):
        return value
    for c in catalog.channels[channel_id].get("palette", []):
        if str(c.id) == value:
            return str(c.color)
    return "#ffffff"

## A free color for the selected channel, from the color picker. "#rrggbb" only.
func pick_color(hex: String) -> bool:
    var channel := _free_channel()
    if channel.is_empty():
        creator_message = "Choose Main color or Trim color first."
        creator_changed.emit()
        return false
    var clean := hex.strip_edges().to_lower()
    if clean.length() != 7 or not clean.begins_with("#") or not clean.substr(1).is_valid_hex_number():
        return false
    var next := creator_spec.duplicate(true)
    next.colors[channel] = clean
    if not validate(next, campaign_tags()).is_empty():
        return false
    creator_spec = normalize(next)
    creator_message = ""
    creator_changed.emit()
    return true

func confirm() -> bool:
    if not creator_target.is_empty():
        return _confirm_restyle()
    var result := save_player_character(creator_name, creator_spec)
    creator_message = "Saved." if result.ok else str(result.detail)
    creator_changed.emit()
    if result.ok:
        var ui := get_node_or_null("/root/GMUI")
        if ui != null:
            ui.close_screen("character_creator")
    return bool(result.ok)

## Offer the look being edited to the GM's pool. Returns false (with a message) when the GM is not taking offers.
func offer_to_pool() -> bool:
    var problems := validate(creator_spec, campaign_tags())
    if not problems.is_empty():
        creator_message = "; ".join(problems)
    elif creator_name.is_empty():
        creator_message = "Name the character before offering it."
    elif not DirAccess.dir_exists_absolute(inbox_path):
        creator_message = "The game master is not taking looks right now."
    else:
        var waiting := 0
        var dir := DirAccess.open(inbox_path)
        if dir != null:
            for file_name in dir.get_files():
                waiting += 1 if str(file_name).begins_with("look_") else 0
        if waiting >= GMTuning.integer("appearance.max_waiting_offers"):
            creator_message = "The game master has many looks to review. Try again later."
        else:
            var profiles := get_node_or_null("/root/GMProfiles")
            var offer := {"name": creator_name, "spec": normalize(creator_spec), "note": "",
                "profile": str(profiles.get_active_id()) if profiles != null else ""}
            var path := inbox_path.path_join("look_%d_%d.json" % [int(Time.get_unix_time_from_system()), Time.get_ticks_usec() % 1000000])
            if GMFileUtil.write_atomic(path, JSON.stringify(offer).to_utf8_buffer()) == OK:
                creator_message = "Offered to the game master for review."
                creator_changed.emit()
                return true
            creator_message = "Could not send the look."
    creator_changed.emit()
    return false

# ------------------------------------------------------------------ character sheet

func _player_sheet() -> Node:
    var agents := get_node_or_null("/root/GMAgents")
    return agents._component(agents.player, "sheet") if agents != null and is_instance_valid(agents.player) else null

func _sheet_title() -> String:
    var sheet := _player_sheet()
    if sheet == null:
        return "No character sheet"
    var who := str(player_character().get("name", ""))
    var arch: String = str(sheet.archetype).capitalize()
    return "%s%s, level %d" % [(who + " — ") if not who.is_empty() else "", arch if not arch.is_empty() else str(sheet.system().get("name", "")), sheet.level]

func _sheet_progress() -> String:
    var sheet := _player_sheet()
    if sheet == null:
        return ""
    var p: Dictionary = sheet.progress_summary()
    var lines: Array = []
    if p.model == "levels":
        lines.append("Experience %d%s" % [int(p.xp), (" / %d for level %d" % [int(p.next_level_xp), sheet.level + 1]) if p.next_level_xp != null else " (highest level)"])
        lines.append("To spend: %d attribute point%s, %d skill point%s" % [int(p.points.get("attribute", 0)), "" if int(p.points.get("attribute", 0)) == 1 else "s",
            int(p.points.get("skill", 0)), "" if int(p.points.get("skill", 0)) == 1 else "s"])
    else:
        lines.append("Experience %d, unspent %d" % [int(p.xp), int(float(p.xp) - float(p.spent))])
    return "\n".join(lines)

## {id, text} items: each rating with the price of its next raise.
func _sheet_items(kind: String) -> Array:
    var sheet := _player_sheet()
    if sheet == null:
        return []
    var sys: Dictionary = sheet.system()
    var out: Array = []
    var entries: Array = sys.get("attributes", []) if kind == "attribute" else sys.get("skills", [])
    for e in entries:
        var id := str(e.id)
        var value := int((sheet.attributes if kind == "attribute" else sheet.skills).get(id, 0))
        var r: Dictionary = GMAdvancement.raise_check(sys, {"attributes": sheet.attributes, "skills": sheet.skills, "archetype": sheet.archetype}, sheet.progress, kind, id)
        var unit := "xp" if str(r.get("currency", "")) == "experience" else "pt"
        var price := "  (+1: %s %s)" % [GMAdvancement._num(float(r.cost)), unit] if r.ok else ""
        out.append({"id": "%s:%s" % [kind, id], "text": "%s %d%s" % [str(e.get("name", id.capitalize())), value, price]})
    return out

## Raise the rating selected on the character sheet screen.
func raise_selected() -> bool:
    var sheet := _player_sheet()
    var parts := sheet_selected.split(":")
    if sheet == null or parts.size() != 2:
        sheet_message = "Select an attribute or a skill first."
        creator_changed.emit()
        return false
    var r: Dictionary = sheet.raise_rating(parts[0], parts[1], "player")
    sheet_message = str(r.detail)
    creator_changed.emit()
    return bool(r.ok)
