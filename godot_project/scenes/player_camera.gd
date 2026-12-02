extends Camera2D

## Camera that follows the player with spring-arm smoothing and isometric offset.
## Since this is a child of the player, the local position is the offset.

@export var smoothing_speed: float = 5.0
@export var iso_offset: Vector2 = Vector2(0, -64) # Shift camera up to center player in isometric view

var target_position: Vector2 = Vector2.ZERO
var current_position: Vector2 = Vector2.ZERO

func _ready() -> void:
	# We decouple the camera from the player's strict movement to allow smoothing.
	# To do this, we make the camera top_level so its position is in global space.
	set_as_top_level(true)
	target_position = get_parent().global_position
	current_position = target_position

func _process(delta: float) -> void:
	var player_pos = get_parent().global_position
	
	# Interpolate current position towards player position + isometric offset
	# This creates the 'spring-arm' feel where the camera catches up.
	target_position = player_pos + iso_offset
	current_position = current_position.lerp(target_position, smoothing_speed * delta)
	
	global_position = current_position
