class_name GMItemUtils extends Object

## Zero-dependency utility layer for GMItem logic.

# --- Randomness Helpers ---

static func rand_range(min_val: float, max_val: float) -> float:
	return randf_range(min_val, max_val)

static func randi_range(min_val: int, max_val: int) -> int:
	return randi_range(min_val, max_val)

# --- Core Helpers ---

static func _comp(node: Node, kind: String):
	if not node is Node: return null
	var runtime = node.get_node_or_null("RuntimeComponents")
	if runtime and runtime.has_method("get_component_by_type"):
		return runtime.get_component_by_type(str(kind))
	return null

static func _num(v: Variant) -> String:
	var val = float(v) if v is Variant else 0.0
	return str(int(val)) if val == floor(val) else "%.1f" % val

static func _module_of(item: GMItem) -> Dictionary:
	if not item is GMItem: return {}
	return item.base.module if item.base else {}

static func _tier(module: Dictionary, id: Variant) -> Dictionary:
	if not module is Dictionary: return {}
	for t in module.get("tiers", []):
		if t is Dictionary and str(t.get("id", "")) == str(id): return t
	return {}

static func _base(module: Dictionary, id: Variant) -> Dictionary:
	if not module is Dictionary: return {}
	for b in module.get("bases", []):
		if b is Dictionary and str(b.get("id", "")) == str(id): return b
	return {}

static func is_broken(item: GMItem) -> bool:
	if not item is GMItem or not item.base: return false
	return float(item.base.base_stats.get("durability", 1.0)) <= 0

static func title_of(item: GMItem) -> String:
	if not item is GMItem or not item.base: return "Unknown Item"
	return item.base.name

static func fnv(text: Variant) -> int:
	var h = 2166136261
	var t_str = str(text)
	for b in t_str.to_utf8_buffer():
		h ^= b
		h = (h * 16777619) & 0xFFFFFFFF
	return h
