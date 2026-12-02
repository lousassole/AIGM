extends Node
class_name GMBlueprintManager
## Manages the registration and instantiation of voxel blueprints.

## Loaded blueprints. blueprint_id -> GMVoxelBlueprint
var _blueprints: Dictionary = {}

## Registers a blueprint into the manager.
func register_blueprint(blueprint: GMVoxelBlueprint) -> void:
	if blueprint == null:
		push_error(\"Cannot register null blueprint\")
		return
	
	_blueprints[blueprint.blueprint_id] = blueprint

## Instantiates a blueprint into the world data.
## [param blueprint_id]: The ID of the blueprint to use.
## [param origin]: The world coordinates (x, y, z) where the blueprint should be placed.
## [param world_data]: The current world voxel data (dictionary of \"x,y,z\" -> material).
func instantiate_blueprint(blueprint_id: String, origin: Vector3i, world_data: Dictionary) -> void:
	if not _blueprints.has(blueprint_id):
		push_error(\"Blueprint not found: \" + blueprint_id)
		return
	
	var blueprint = _blueprints[blueprint_id]
	var data = blueprint.get_data()
	
	for coord_str in data.keys():
		var relative_coords = coord_str.split(\",\")
		var rx = int(relative_coords[0])
		var ry = int(relative_coords[1])
		var rz = int(relative_coords[2])
		
		var world_coord = \"%d,%d,%d\" % [
			origin.x + rx,
			origin.y + ry,
			origin.z + rz
		]
		
		world_data[world_coord] = data[coord_str]
