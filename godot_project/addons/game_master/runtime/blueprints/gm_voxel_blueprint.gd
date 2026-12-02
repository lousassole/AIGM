extends Node
class_name GMVoxelBlueprint
## Defines a pre-configured set of sub-voxel states to be instantiated.

## The blueprint's unique identifier.
@export var blueprint_id: String = \"new_blueprint\"

## The voxel data: keys are \"x,y,z\" relative to the blueprint origin, 
## values are material IDs.
## Example: {\"0,0,0\": \"GRANITE\", \"0,1,0\": \"SANDSTONE\"}
@export var voxel_data: Dictionary = {}

## The size of the blueprint in voxels.
@export var size: Vector3i = Vector3i(1, 1, 1)

## Returns the data for the blueprint.
func get_data() -> Dictionary:
	return voxel_data

## Validates if the blueprint has valid data.
func is_valid() -> bool:
	return not voxel_data.is_empty()
