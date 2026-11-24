extends CharacterBody2D
class_name GMExperienceGem

## The amount of experience granted on collection.
@export var experience_value: float = 10.0

## Attraction radius for the "vacuum" effect.
@export var attraction_radius: float = 200.0

## Speed of attraction when within radius.
@export var attraction_speed: float = 400.0

## Maximum speed the gem can reach while moving.
@export var max_speed: float = 600.0

var _target_actor: Node2D = null

func _ready() -> void:
	# Set to a specific layer if needed, following GM movement rules.
	# We use a simple Area2D or similar for detection if preferred, 
	# but for this entity we'll poll for actors in a small radius 
	# or rely on the physics engine.
	pass

func _physics_process(delta: float) -> void:
	if _target_actor == null:
		_find_nearest_actor()
	
	if _target_actor != null:
		var direction := ( _target_actor.global_position - global_position ).normalized()
		var distance := global_position.distance_to(_target_actor.global_position)
		
		if distance < attraction_radius:
			velocity = direction * attraction_speed
		else:
			velocity = velocity.move_toward(Vector2.ZERO, attraction_speed * delta)
			_target_actor = null # Lose target if too far
			
		velocity = velocity.limit_length(max_speed)
		move_and_slide()

func _find_nearest_actor() -> void:
	# In the Game Master starter, actors are usually in the 'actors' group.
	var actors = get_tree().get_nodes_in_group("actors")
	var nearest: Node2D = null
	var min_dist := INF
	
	for actor in actors:
		if actor is Node2D:
			var dist := global_position.distance_to(actor.global_position)
			if dist < min_dist:
				min_dist = dist
				nearest = actor
	
	if nearest and min_dist < attraction_radius:
		_target_actor = nearest

func _on_body_entered(body: Node) -> void:
	# Check if the body that entered is an actor with a sheet.
	var sheet = body.get_node_or_null("RuntimeComponents/sheet") as GMSheetComponent
	if sheet:
		grant_experience(sheet)
		queue_free()

func grant_experience(sheet: GMSheetComponent) -> void:
	# Grant the XP using the existing gain_xp method in GMSheetComponent.
	sheet.gain_xp(experience_value, "collected experience gem")
	print("Collected experience gem: +%f XP" % experience_value)
