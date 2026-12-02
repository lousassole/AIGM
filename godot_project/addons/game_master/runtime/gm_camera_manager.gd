class_name GMCameraManager extends Node
## Manages camera transitions, FOV, and projection modes.
## Handles switching between different view perspectives (e.g., Perspective vs Orthographic).

signal camera_changed(new_camera: Camera3D)

enum ProjectionMode {
	PERSPECTIVE,
	ORTHOGRAPHIC
}

@export_group("Defaults")
@export var default_fov: float = 75.0
@export var default_size: float = 10.0

@export_group("Transitions")
@export var transition_duration: float = 0.5
@export var transition_type: Tween.TransitionType = Tween.TRANS_SINE
@export var transition_ease: Tween.EaseType = Tween.EASE_IN_OUT

var _current_camera: Camera3D
var _transition_tween: Tween

func _ready() -> void:
	_current_camera = get_viewport().get_camera_3d()

## Transitions the view to a target camera.
func transition_to_camera(target_camera: Camera3D, duration: float = -1.0) -> void:
	if not target_camera:
		push_error("GMCameraManager: Target camera is null")
		return
		
	if _current_camera == target_camera:
		return

	var time = duration if duration >= 0.0 else transition_duration
	
	if time <= 0.0:
		_switch_camera_immediate(target_camera)
		return

	_perform_smooth_transition(target_camera, time)

## Sets the FOV of the current camera.
func set_fov(fov: float, duration: float = -1.0) -> void:
	if not _current_camera:
		return

	var time = duration if duration >= 0.0 else transition_duration
	
	if time <= 0.0:
		_current_camera.fov = fov
		return

	if _transition_tween:
		_transition_tween.kill()
	
	_transition_tween = create_tween()
	_transition_tween.tween_property(_current_camera, "fov", fov, time)
	_transition_tween.set_trans(transition_type)
	_transition_tween.set_ease(transition_ease)

## Sets the projection mode and size for the current camera.
func set_projection_mode(mode: ProjectionMode, size: float = -1.0, duration: float = -1.0) -> void:
	if not _current_camera:
		return

	var target_size = size if size >= 0.0 else default_size
	var is_ortho = (mode == ProjectionMode.ORTHOGRAPHIC)
	
	if duration <= 0.0:
		_apply_projection_immediate(is_ortho, target_size)
	else:
		# Projection changes are usually binary (Perspective vs Ortho).
		# We transition the size/FOV then snap the mode if needed, 
		# or simply snap if a smooth blend isn't supported by the engine's Camera3D.
		# For simplicity and stability, we snap the mode but can interpolate the size.
		_apply_projection_immediate(is_ortho, target_size)

func _switch_camera_immediate(target_camera: Camera3D) -> void:
	if _current_camera:
		_current_camera.current = false
	
	target_camera.current = true
	_current_camera = target_camera
	camera_changed.emit(target_camera)
	_update_visibility_settings(target_camera)

func _perform_smooth_transition(target_camera: Camera3D, duration: float) -> void:
	if _transition_tween:
		_transition_tween.kill()
	
	# Create a temporary camera for the transition to avoid popping
	var transition_cam = Camera3D.new()
	add_child(transition_cam)
	
	transition_cam.global_transform = _current_camera.global_transform
	transition_cam.fov = _current_camera.fov
	transition_cam.current = true
	
	_transition_tween = create_tween().set_parallel(true)
	_transition_tween.tween_property(transition_cam, "global_transform", target_camera.global_transform, duration)
	_transition_tween.set_trans(transition_type)
	_transition_tween.set_ease(transition_ease)
	_transition_tween.tween_property(transition_cam, "fov", target_camera.fov, duration)
	_transition_tween.set_trans(transition_type)
	_transition_tween.set_ease(transition_ease)
	
	_transition_tween.chain().callback(_on_transition_complete.bind(transition_cam, target_camera))

func _on_transition_complete(temp_cam: Camera3D, target_camera: Camera3D) -> void:
	target_camera.current = true
	_current_camera = target_camera
	temp_cam.queue_free()
	camera_changed.emit(target_camera)
	_update_visibility_settings(target_camera)

func _apply_projection_immediate(is_ortho: bool, size: float) -> void:
	if not _current_camera:
		return
		
	_current_camera.projection = Camera3D.PROJECTION_ORTHOGRAPHIC if is_ortho else Camera3D.PROJECTION_PERSPECTIVE
	if is_ortho:
		_current_camera.size = size
	
	_update_visibility_settings(_current_camera)

func _update_visibility_settings(camera: Camera3D) -> void:
	# Use the renderer to apply the correct clip planes and LOD bias based on camera type
	# We assume the camera's name or a meta tag identifies if it is an FPS camera.
	var is_fps = camera.name.to_lower().contains(\"fps\") or camera.get_meta(\"is_fps\", false)
	var renderer = get_tree().root.find_child(\"GMVoxelRenderer\", true, false) as GMVoxelRenderer
	if renderer:
		renderer.set_visibility_perspective(is_fps)
