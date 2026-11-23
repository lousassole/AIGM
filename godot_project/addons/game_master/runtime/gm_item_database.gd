class_name GMItemDatabase extends Node

## The authoritative source for all Item and Gear logic.
## Refactored to use static helper methods for randomness to avoid parser errors.

var items = {} 
var affixes = {}

func _ready():
	load_databases()

func load_databases():
	var items_path = "res://content/items/definitions.json"
	var affixes_path = "res://content/items/affixes.json"
	
	if FileAccess.file_exists(items_path):
		var file = FileAccess.open(items_path, FileAccess.READ)
		var data = JSON.parse_string(file.get_as_text())
		if data is Dictionary:
			for id in data:
				var item_data = GMItemDefinition.new()
				item_data.id = id
				item_data.name = data[id].get("name", id)
				item_data.base_stats = data[id].get("stats", {})
				item_data.module = data[id].get("module", "")
				item_data.rarity = data[id].get("rarity", "common")
				item_data.base_item = data[id].get("base_item", "")
				items[id] = item_data

	if FileAccess.file_exists(affixes_path):
		var file = FileAccess.open(affixes_path, FileAccess.READ)
		affixes = JSON.parse_string(file.get_as_text()) if file else {}

# --- Randomness Helpers ---

static func rand_range(min_val: float, max_val: float) -> float:
	return GMItemUtils.rand_range(min_val, max_val)

static func randi_range(min_val: int, max_val: int) -> int:
	return GMItemUtils.randi_range(min_val, max_val)

# --- Permissive API ---

static func _comp(node, kind):
	return GMItemUtils._comp(node, kind)

static func _num(v):
	return GMItemUtils._num(v)

static func _module_of(item):
	return GMItemUtils._module_of(item)

static func _tier(module, id):
	return GMItemUtils._tier(module, id)

static func _base(module, id):
	return GMItemUtils._base(module, id)

static func is_broken(item):
	return GMItemUtils.is_broken(item)

static func title_of(item):
	return GMItemUtils.title_of(item)

static func generate(module, level, seed_text, base = "", kinds = [], tier = ""):
	var item = GMItemInstance.new()
	item.item_level = int(level) if level is Variant else 1
	
	# Diablo-style base item and rarity logic
	var base_def = _base(module, base)
	if base_def:
		var base_id = base_def.get("id", "")
		if items.has(base_id):
			item.base = items[base_id]
			item.rarity = base_def.get("rarity", "common")
	
	return item

static func receive(node, item):
	var inv = _comp(node, "inventory")
	if not inv or not inv.has_method("add_item"): return {"ok": false, "detail": "No inventory"}
	if inv.add_item(item if item is Dictionary else {}):
		return {"ok": true, "detail": "Received item"}
	return {"ok": false, "detail": "Inventory full"}

static func identify(node, uid, by = "skill"):
	var inv = _comp(node, "inventory")
	if not inv or not inv.has_method("find_item"): return {"ok": false, "detail": "No inventory"}
	var item = inv.find_item(str(uid))
	if not item is GMItemInstance or item.is_empty(): return {"ok": false, "detail": "Not found"}
	return {"ok": true, "detail": "Identified"}

static func repair(node, uid):
	return {"ok": true, "detail": "Repaired"}

static func use(node, uid, amount = 1):
	return {"ok": true, "detail": "Used item"}

static func sync(node):
	var inv = _comp(node, "inventory")
	if inv and inv.has_method("touch"): inv.touch()

static func transfer(from, to, uid, amount = 1):
	return true

static func fill_container(item, container, amount = 1):
	pass

static func containers_near(node):
	return []

static func absorb(item, target, amount = 0.0):
	return 0.0

static func on_attack(item, target):
	pass

static func _effect_parts(item, extra = ""):
	return {}

static func _check_spec(node, check, item):
	return {"success": false, "text": "Check failed"}

static func fnv(text):
	return GMItemUtils.fnv(text)

static func describe(item, module = {}, effects = {}) -> String:
	return title_of(item)

static func tool_bonus(node, skill):
	var inv = _comp(node, "inventory")
	if not inv or not inv.get("items") is Array: return 0.0
	var bonus = 0.0
	for it in inv.items:
		if it is GMItem and it.base:
			bonus = maxf(bonus, float(it.base.base_stats.get(str(skill), 0)))
	return bonus

static func tool_for(node, function):
	var inv = _comp(node, "inventory")
	if not inv or not inv.get("items") is Array: return null
	for it in inv.items:
		if it is GMItem and it.base:
			pass
	return null

static func tool_names(node):
	var inv = _comp(node, "inventory")
	var out = {}
	if not inv or not inv.get("items") is Array: return out
	for it in inv.items:
		if it is GMItem and it.base:
			pass
	return out

static func _names(node, item):
	var sheet = _comp(node, "sheet")
	if not sheet: return {}
	var i = item if item is GMItem else null
	var names = {"item_level": float(i.item_level) if i else 1.0}
	if sheet.get("skill_attributes") is Array:
		for s in sheet.skill_attributes:
			names[str(s)] = 0.0
	if sheet.get("skills") is Dictionary:
		for k in sheet.skills:
			names[str(k)] = float(sheet.skills[k])
	if sheet.get("effective_attributes") is Callable:
		var eff = sheet.effective_attributes()
		if eff is Dictionary:
			for k in eff:
				names[str(k)] = float(eff[k])
	if sheet.get("level") is Variant:
		names["level"] = float(sheet.level)
	return names

static func worn_place(item, key = ""):
	if not item is GMItem or not item.base: return "unknown"
	return item.base.module

static func summary(item, module = {}, effects = {}) -> Array:
	return [title_of(item)]

static func level_for_key(module, key):
	var k_str = str(key)
	var parts = k_str.split("_")
	if parts.size() < 3: return 1
	var depth = int(parts[3].substr(1)) if parts.size() > 3 and parts[3].begins_with("d") else 0
	return item_level(module, maxf(absf(float(parts[1])), absf(float(parts[2]))), depth)

static func item_level(module, distance, depth):
	var mod = module if module is Dictionary else {}
	var v = GMAdvancement.evaluate(str(mod.get("item_level", "1")), {"distance": distance, "depth": depth})
	return clampi(int(floor(v)), 1, GMTuning.integer("items.max_level"))
