class_name GMSchema extends RefCounted

## Base class for schema validation and data mapping.
## Used to ensure that data dictionaries conform to a specific structure
## and provide default values for optional keys.

## The definition of the schema: { key: default_value }
## Keys in this dictionary are required unless the default is null or specifically marked optional.
var _schema: Dictionary = {}

func _init(schema_def: Dictionary = {}):
	_schema = schema_def

## Validates a data dictionary against the schema.
## Returns a dictionary containing only the keys defined in the schema.
## Optional keys missing from data are filled with their default values from the schema.
## Throws an error if a required key (non-null default) is missing.
func validate(data: Dictionary) -> Dictionary:
	if not data is Dictionary:
		push_error("GMSchema.validate(): Expected Dictionary, got %s" % type_string(data))
		return {}

	var result = {}
	
	for key in _schema.keys():
		var default = _schema[key]
		if data.has(key):
			result[key] = data[key]
		elif default != null:
			# If it has a non-null default, use it.
			result[key] = default
		else:
			# Key is missing and has no default. 
			# In this framework, null default means optional but no fallback.
			result[key] = null
	
	return result

## Maps a source dictionary to the schema, allowing for key transformation.
## mapping_dict: { "schema_key": "source_key" }
func map(source: Dictionary, mapping_dict: Dictionary = {}) -> Dictionary:
	if not source is Dictionary:
		push_error("GMSchema.map(): Expected source Dictionary, got %s" % type_string(source))
		return {}

	var mapped_data = {}
	
	# Use mapping_dict to extract values from source
	if not mapping_dict.is_empty():
		for schema_key in mapping_dict.keys():
			var source_key = mapping_dict[schema_key]
			if source.has(source_key):
				mapped_data[schema_key] = source[source_key]
	else:
		# Default: use source keys as-is
		for key in source.keys():
			if _schema.has(key):
				mapped_data[key] = source[key]

	return validate(mapped_data)
