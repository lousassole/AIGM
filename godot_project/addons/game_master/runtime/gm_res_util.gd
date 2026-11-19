extends RefCounted
class_name GMResUtil
## Resource management utilities for safely loading, duplicating, and validating Godot resources.

static func load_safe(path: String, type: Variant) -> Resource:
	## Loads a resource and returns it if it matches the expected type. Returns null otherwise.
	if path.is_empty():
		return null
	
	var res := load(path)
	if res == null:
		push_warning("GMResUtil: Resource not found at path: %s" % path)
		return null
		
	if not res.is_class(type) and not res is type:
		push_warning("GMResUtil: Resource at %s is not of type %s" % [path, type])
		return null
		
	return res

static func duplicate_deep(res: Resource) -> Resource:
	## Creates a deep copy of a resource. If the resource has nested resources, they are duplicated recursively.
	if res == null:
		return null
		
	var copy := res.duplicate(true)
	return copy

static func get_resource_path(res: Resource) -> String:
	## Returns the path to the resource if it is saved to disk, otherwise returns an empty string.
	if res == null:
		return ""
	return res.resource_path

static func is_valid(res: Resource) -> bool:
	## Checks if a resource is valid and not null.
	return res != null
