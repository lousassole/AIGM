extends Node2D
class_name GMHordeSpawner

@export var threat_scene: PackedScene
@export var sector_boundary: float = 1200.0
@export var spawn_intensity: float = 1.5 
@export var escalation_factor: float = 1.15 

var _wave_controller: GMWaveController
var _timer: float = 0.0
var _current_intensity: float = 0.0
var _start_time: float = 0.0

func _ready() -> void:
    _current_intensity = spawn_intensity
    _start_time = Time.get_unix_time_from_system()
    _wave_controller = GMWaveController.new()
    add_child(_wave_controller)

func _process(delta: float) -> void:
    if not _wave_controller.is_wave_active():
        return

    var elapsed = Time.get_unix_time_from_system() - _start_time
    _current_intensity = spawn_intensity * pow(escalation_factor, elapsed / 30.0)
    
    _timer += delta
    if _timer >= (1.0 / _current_intensity):
        _spawn_threat()
        _timer = 0.0

func _spawn_threat() -> void:
    if not threat_scene: return
    
    var threat = threat_scene.instantiate()
    add_child(threat)
    
    var pos = GMCombatUtils.get_random_circle_position(global_position, sector_boundary)
    threat.global_position = pos
    threat.add_to_group("threats")

func start_wave(wave_number: int, duration: float = -1.0) -> void:
    _wave_controller.start_wave(wave_number, duration)
    _start_time = Time.get_unix_time_from_system()

func end_wave() -> void:
    _wave_controller._end_wave()

func get_wave_controller() -> GMWaveController:
    return _wave_controller
