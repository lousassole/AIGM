@tool
extends Resource
class_name GameEntityResource

@export var entity_id: String = ""
@export var template_id: String = ""
@export var category: String = ""
@export var display_name: String = ""
@export_multiline var description: String = ""
@export var data: Dictionary = {}
@export var assets: Dictionary = {}
