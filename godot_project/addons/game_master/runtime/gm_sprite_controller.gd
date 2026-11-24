class_name GMSpriteController extends Node

## Handles directional sprite mapping for entities.
## Maps movement velocity to discrete directional frames (N, S, E, W).

@export var target_sprite: Sprite2D
@export var directions: int = 4 # 4 for N,S,E,W; 8 for N,NE,E,SE,S,SW,W,NW

func _process(_delta: float) -> void:
	if not target_sprite:
		return
	
	var entity = get_parent()
	if not entity:
		return
	
	# We assume the entity has a 'velocity' property (CharacterBody2D/RigidBody2D)
	if "velocity" in entity:
		var vel = entity.velocity
		if vel.length() > 0.1:
			_update_direction(vel)

func _update_direction(velocity: Vector2) -> void:
	var angle = velocity.angle() # Radians
	# Convert angle to index: 0=Right, 1=Down, 2=Left, 3=Up (Standard Godot coordinates)
	# But we map to the Compass: N=0, E=1, S=2, W=3 for the asset layout
	
	var degrees = rad_to_deg(angle)
	if degrees < 0:
		degrees += 360.0
	
	var dir_index: int
	if directions == 4:
		# 4-way snapping: 0=E, 1=S, 2=W, 3=N
		dir_index = int(round(degrees / 90.0)) % 4
	else:
		# 8-way snapping
		dir_index = int(round(degrees / 45.0)) % 8
	
	# Apply the frame based on the direction index.
	# This assumes the Sprite2D has a sprite sheet where frames are ordered by direction.
	target_sprite.frame = dir_index
