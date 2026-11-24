extends Node2D
class_name HordeSpawnerTest

var spawner: GMHordeSpawner

func _ready() -> void:
    spawner = GMHordeSpawner.new()
    add_child(spawner)
    
    # Mock threat scene
    var scene = PackedScene.new()
    spawner.threat_scene = scene
    
    test_wave_start_spawns()
    test_wave_inactive_no_spawns()
    
    get_tree().quit()

func test_wave_start_spawns() -> void:
    spawner.start_wave(1, 10.0)
    var wc = spawner.get("get_wave_controller").call()
    assert(wc.is_wave_active(), "Wave should be active")
    print("test_wave_start_spawns passed")

func test_wave_inactive_no_spawns() -> void:
    var spawner2 = GMHordeSpawner.new()
    add_child(spawner2)
    assert(!spawner2.get("get_wave_controller").call().is_wave_active(), "Wave should not be active by default")
    print("test_wave_inactive_no_spawns passed")

