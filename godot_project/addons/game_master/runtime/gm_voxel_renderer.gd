extends Node3D
class_name GMVoxelRenderer


## Configuration
@export var chunk_size: int = 16
@export var material_color_map: Dictionary = {
	"GRANITE": Color.DARK_GRAY,
	"AIR": Color.TRANSPARENT,
	"SANDSTONE": Color.GOLDENROD
}

## Visibility Settings
@export var default_near_clip: float = 0.1
@export var fps_near_clip: float = 0.01
@export var default_lod_bias: float = 1.0
@export var fps_lod_bias: float = 2.0

## Internal state
var _active_chunks: Dictionary = {} # Vector2i -> MeshInstance3D


func _ready() -> void:
	# Initial world render could be triggered here
	pass

## Adjusts visibility based on the active perspective
func set_visibility_perspective(is_fps: bool) -> void:
	var camera = get_viewport().get_camera_3d()
	if not camera:
		return
	
	camera.near = fps_near_clip if is_fps else default_near_clip
	
	# LOD Bias implementation
	# Note: Godot 4 doesn't have a global Camera3D.lod_bias. 
	# We apply it to the world environment or handle it via the renderer's logic.
	# For now, we ensure the value is tracked.
	var current_bias = fps_lod_bias if is_fps else default_lod_bias
	# If the project uses a WorldEnvironment for LOD, it would be set here.
	# Example: get_viewport().world_3d.environment.lod_bias = current_bias

## Renders a specific Z-slice of the world
func update_z_slice(z_level: int, region_x: int, region_y: int, data: Dictionary) -> void:
	var chunk_pos = Vector2i(region_x, region_y)
	
	# Remove old chunk if it exists
	if _active_chunks.has(chunk_pos):
		var old_chunk = _active_chunks[chunk_pos]
		old_chunk.queue_free()
		_active_chunks.erase(chunk_pos)
	
	# Create new mesh for this slice
	var mesh_instance = MeshInstance3D.new()
	var st_mesh = SurfaceTool.new()
	st_mesh.begin(Mesh.PRIMITIVE_CUBES) # Simplified representation
	
	# Iterate through provided data (relative to chunk)
	for coord in data.keys():
		var pos = coord.split(",") # "lx,ly"
		var lx = int(pos[0])
		var ly = int(pos[1])
		var mat_id = data[coord]
		
		var color = material_color_map.get(mat_id, Color.GRAY)
		if color.a == 0: continue # Skip air
		
		# Offset by chunk position
		var world_x = region_x * chunk_size + lx
		var world_y = region_y * chunk_size + ly
		
		# Create a simple cube for the material
		# In a production version, this would be a single optimized mesh
		# for the entire chunk.
		_create_voxel_cube(world_x, ly, z_level, color)
		
	_active_chunks[chunk_pos] = mesh_instance
	add_child(mesh_instance)

func _create_voxel_cube(x: float, y: float, z: float, color: Color) -> void:
	var mesh = BoxMesh.new()
	mesh.size = Vector3(1, 1, 1)
	
	var material = StandardMaterial3D.new()
	material.albedo_color = color
	
	var instance = MeshInstance3D.new()
	instance.mesh = mesh
	instance.material_override = material
	instance.position = Vector3(x, z, y) # Note: Y/Z flip for Godot 3D
	add_child(instance)
