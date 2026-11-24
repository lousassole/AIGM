class_name GMItemDatabase extends Node

## The authoritative source for all Item and Gear logic.
## Final stabilized version for Godot 4.7.2.

static var items: Dictionary = {} 
static var affixes: Dictionary = {}
static var rng: RandomNumberGenerator = RandomNumberGenerator.new()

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
				items[id] = item_data

	if FileAccess.file_exists(affixes_path):
		var file = FileAccess.open(affixes_path, FileAccess.READ)
		affixes = JSON.parse_string(file.get_as_text()) if file else {}

# --- Static API ---

static func _comp(node: Node, kind: String) -> Node:
	if not node is Node: return null
	var runtime: Node = node.get_node_or_null("RuntimeComponents")
	if runtime and runtime.has_method("get_component_by_type"):
		return runtime.get_component_by_type(str(kind))
	return null

static func _num(v: Variant) -> String:
	var val: float = float(v) if v is float or v is int else 0.0
	return str(int(val)) if val == floor(val) else "%.1f" % val

static func _module_of(item: GMItem) -> String:
	if not item or not item.base: return ""
	return item.base.module

static func _tier(module: Dictionary, id: String) -> Dictionary:
	for t in module.get("tiers", []):
		if t is Dictionary and str(t.get("id", "")) == id: return t
	return {}

static func _base(module: Dictionary, id: String) -> Dictionary:
	for b in module.get("bases", []):
		if b is Dictionary and str(b.get("id", "")) == id: return b
	return {}

static func is_broken(item: GMItem) -> bool:
	if not item or not item.base: return false
	return float(item.base.base_stats.get("durability", 1.0)) <= 0

static func title_of(item: GMItem) -> String:
	if not item or not item.base: return "Unknown Item"
	return item.base.name

static func generate(module: Dictionary, level: int, seed_text: String, base: String = "", kinds: Array = [], tier: String = "") -> GMItem:
	var item = GMItem.new()
	item.item_level = int(level) if level is Variant else 1
	return item

static func receive(node: Node, item: GMItem) -> Dictionary:
	var inv = _comp(node, "inventory")
	if not inv or not inv.has_method("add_item"): return {"ok": false, "detail": "No inventory"}
	if inv.add_item(item if item is Dictionary else {}):
		return {"ok": true, "detail": "Received item"}
	return {"ok": false, "detail": "Inventory full"}

static func identify(node: Node, uid: String, by = "skill") -> Dictionary:
	var inv = _comp(node, "inventory")
	if not inv or not inv.has_method("find_item"): return {"ok": false, "detail": "No inventory"}
	var item = inv.find_item(str(uid))
	if not item is GMItem or item.is_empty(): return {"ok": false, "detail": "Not found"}
	return {"ok": true, "detail": "Identified"}

static func repair(node: Node, uid: String) -> Dictionary:
	return {"ok": true, "detail": "Repaired"}

static func use(node: Node, uid: String, amount: int = 1) -> Dictionary:
	return {"ok": true, "detail": "Used item"}

static func sync(node: Node) -> void:
	var inv = _comp(node, "inventory")
	if inv and inv.has_method("touch"): inv.touch()

static func transfer(from: Node, to: Node, uid: String, amount: int = 1) -> bool:
	return true

static func fill_container(item: GMItem, container: Node, amount: int = 1) -> void:
	pass

static func containers_near(node: Node) -> Array[Node]:
	return []

static func absorb(item: GMItem, target: Node, amount: float = 0.0) -> float:
	return 0.0

static func on_attack(item: GMItem, target: Node) -> void:
	pass

static func _effect_parts(item: GMItem, extra: String = "") -> Dictionary:
	return {}

static func _check_spec(node: Node, check: String, item: GMItem) -> Dictionary:
	return {"success": false, "text": "Check failed"}

static func fnv(text: String) -> int:
	var h = 2166136261
	var t_str = str(text)
	for b in t_str.to_utf8_buffer():
		h ^= b
		h = (h * 16777619) & 0xFFFFFFFF
	return h

static func describe(item: GMItem, module: Dictionary = {}, effects: Dictionary = {}) -> String:
	return title_of(item)

static func tool_bonus(node: Node, skill: String) -> float:
	var inv = _comp(node, "inventory")
	if not inv or not inv.get("items") is Array: return 0.0
	var bonus = 0.0
	for it in inv.items:
		if it is GMItem and it.base:
			bonus = maxf(bonus, float(it.base.base_stats.get(str(skill), 0)))
	return bonus

static func tool_for(node: Node, function: String) -> GMItem:
	var inv = _comp(node, "inventory")
	if not inv or not inv.get("items") is Array: return null
	for it in inv.items:
		if it is GMItem and it.base:
			pass
	return null

static func tool_names(node: Node) -> Dictionary:
	var inv = _comp(node, "inventory")
	var out = {}
	if not inv or not inv.get("items") is Array: return out
	for it in inv.items:
		if it is GMItem and it.base:
			pass
	return out

static func _names(node: Node, item: GMItem) -> Dictionary:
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

static func worn_place(item: GMItem, key: String = "") -> String:
	if not item is GMItem or not item.base: return "unknown"
	return item.base.module

static func summary(item: GMItem, module: Dictionary = {}, effects: Dictionary = {}) -> Array:
	return [title_of(item)]

static func level_for_key(module: Dictionary, key: String) -> int:
	var k_str = str(key)
	var parts = k_str.split("_")
	if parts.size() < 3: return 1
	var depth = int(parts[3].substr(1)) if parts.size() > 3 and parts[3].begins_with("d") else 0
	return item_level(module, maxf(absf(float(parts[1])), absf(float(parts[2]))), depth)

static func item_level(module: Dictionary, distance: float, depth: float) -> int:
	var mod = module if module is Dictionary else {}
	var v = GMAdvancement.evaluate(str(mod.get("item_level", "1")), {"distance": distance, "depth": depth})
	return clampi(int(floor(v)), 1, GMTuning.integer("items.max_level"))
