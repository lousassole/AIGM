extends Node
class_name GMWaveController

signal wave_started(wave_number: int, duration: float)
signal wave_ended(wave_number: int)

@export var wave_duration: float = 60.0
@export var inter_wave_duration: float = 15.0

var _current_wave: int = 0
var _timer: float = 0.0
var _is_wave_active: bool = false

func _process(delta: float) -> void:
    if not _is_wave_active:
        return
        
    _timer -= delta
    if _timer <= 0:
        _end_wave()

func start_wave(wave_number: int, duration: float = -1.0) -> void:
    _current_wave = wave_number
    _is_wave_active = true
    _timer = duration if duration > 0 else wave_duration
    wave_started.emit(_current_wave, _timer)

func _end_wave() -> void:
    _is_wave_active = false
    _timer = 0.0
    wave_ended.emit(_current_wave)

func is_wave_active() -> bool:
    return _is_wave_active

func get_current_wave() -> int:
    return _current_wave

func get_time_remaining() -> float:
    return _timer
