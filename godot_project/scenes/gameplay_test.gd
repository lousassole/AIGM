extends Node2D

var player: Node2D
var enemy: Node2D
var quest_anchor: Node2D
var player_health: GMHealthComponent
var enemy_health: GMHealthComponent
var quest: GMQuestComponent
var status_label: Label
var info_label: Label
var enemy_defeated := false

func _ready() -> void:
    _create_ui()
    _create_entities()
    _set_status("Ready. %s" % GMInput.hints([["Move", "move_up", "move_left", "move_down", "move_right"], ["Attack", "attack"], ["Save", "save_game"], ["Load", "load_game"]]))

func _create_ui() -> void:
    var canvas := CanvasLayer.new()
    add_child(canvas)
    info_label = Label.new()
    info_label.position = Vector2(16, 12)
    info_label.text = "GODOT GAME MASTER — GAMEPLAY TEST\n%s" % GMInput.hints([["Move", "move_up", "move_left", "move_down", "move_right"], ["Attack", "attack"], ["Save", "save_game"], ["Load", "load_game"]])
    canvas.add_child(info_label)
    status_label = Label.new()
    status_label.position = Vector2(16, 76)
    canvas.add_child(status_label)

func _create_entities() -> void:
    player = Node2D.new()
    player.name = "Player"
    player.position = Vector2(220, 260)
    player.add_to_group("gm_persistent")
    player.set_meta("gm_save_id", "demo_player")
    add_child(player)
    var player_runtime := GMEntityRuntime.new()
    player_runtime.name = "RuntimeComponents"
    player.add_child(player_runtime)
    player_runtime.configure_from_entity({"components": [
        {"type": "health", "component_id": "health", "values": {"max_health": 100, "current_health": 100}},
        {"type": "movement", "component_id": "movement", "values": {"speed": 190, "acceleration": 900}},
        {"type": "inventory", "component_id": "inventory", "values": {"items": [{"id": "healing_potion", "weight": 1}] }},
        {"type": "faction", "component_id": "faction", "values": {"faction_id": "heroes", "relationships": {"raiders": "hostile"}}},
        {"type": "quest", "component_id": "quest", "values": {"objectives": [{"id": "defeat_raider", "event": "demo_enemy_defeated", "target": 1}]}}
    ]})
    player_health = player_runtime.get_component_by_type("health") as GMHealthComponent
    quest = player_runtime.get_component_by_type("quest") as GMQuestComponent

    enemy = Node2D.new()
    enemy.name = "Raider"
    enemy.position = Vector2(500, 260)
    enemy.add_to_group("gm_persistent")
    enemy.set_meta("gm_save_id", "demo_raider")
    enemy.add_to_group("actors")
    add_child(enemy)
    var enemy_runtime := GMEntityRuntime.new()
    enemy_runtime.name = "RuntimeComponents"
    enemy.add_child(enemy_runtime)
    enemy_runtime.configure_from_entity({"components": [
        {"type": "health", "component_id": "health", "values": {"max_health": 40, "current_health": 40}},
        {"type": "faction", "component_id": "faction", "values": {"faction_id": "raiders", "relationships": {"heroes": "hostile"}}}
    ]})
    enemy_health = enemy_runtime.get_component_by_type("health") as GMHealthComponent
    enemy_health.died.connect(_on_enemy_defeated)

func _physics_process(delta: float) -> void:
    if is_instance_valid(enemy_health) and enemy_health.current_health <= 0.0:
        enemy_defeated = true
    if not is_instance_valid(player):
        return
    var direction := Input.get_vector("move_left", "move_right", "move_up", "move_down")
    var runtime := _runtime_for(player)
    if runtime != null:
        var movement := runtime.get_component_by_type("movement") as GMMovementComponent
        if movement != null:
            movement.move_direction(Vector3(direction.x, direction.y, 0), delta)
    if Input.is_action_just_pressed("attack"):
        _attack()
    if Input.is_action_just_pressed("save_game"):
        GMSaves.save_game("demo")
    if Input.is_action_just_pressed("load_game"):
        GMSaves.load_game("demo")
    queue_redraw()

func _attack() -> void:
    if enemy_defeated or not is_instance_valid(enemy):
        _set_status("The raider has already been defeated.")
        return
    if player.global_position.distance_to(enemy.global_position) > 85.0:
        _set_status("Move closer to attack.")
        return
    enemy_health.apply_damage(20.0, &"physical")
    _set_status("Hit! Raider health: %.0f / %.0f" % [enemy_health.current_health, enemy_health.max_health])

func _on_enemy_defeated() -> void:
    enemy_defeated = true
    GMEvents.publish(&"demo_enemy_defeated", {"enemy_id": "demo_raider"})
    _set_status("Raider defeated. Quest progress: %s" % str(quest.get_progress()))

func _runtime_for(node: Node) -> GMEntityRuntime:
    for child in node.get_children():
        if child is GMEntityRuntime:
            return child as GMEntityRuntime
    return null

func _set_status(message: String) -> void:
    if is_instance_valid(status_label):
        status_label.text = message

func _draw() -> void:
    if is_instance_valid(player):
        draw_circle(player.position, 19.0, Color(0.2, 0.65, 1.0))
        draw_circle(player.position, 23.0, Color(0.65, 0.85, 1.0, 0.35), false, 2.0)
    if is_instance_valid(enemy) and not enemy_defeated:
        draw_circle(enemy.position, 19.0, Color(0.85, 0.2, 0.18))
        draw_circle(enemy.position, 23.0, Color(1.0, 0.45, 0.35, 0.35), false, 2.0)
        draw_string(ThemeDB.fallback_font, enemy.position + Vector2(-22, -30), "RAIDER", HORIZONTAL_ALIGNMENT_LEFT, -1, 13, Color.WHITE)
    if is_instance_valid(player):
        draw_string(ThemeDB.fallback_font, player.position + Vector2(-22, 36), "PLAYER", HORIZONTAL_ALIGNMENT_LEFT, -1, 13, Color.WHITE)

func _enter_tree() -> void:
    _ensure_action("move_left", [KEY_A, KEY_LEFT])
    _ensure_action("move_right", [KEY_D, KEY_RIGHT])
    _ensure_action("move_up", [KEY_W, KEY_UP])
    _ensure_action("move_down", [KEY_S, KEY_DOWN])
    _ensure_action("attack", [KEY_SPACE])
    _ensure_action("save_game", [KEY_K])
    _ensure_action("load_game", [KEY_L])

func _ensure_action(action: StringName, keys: Array) -> void:
    if not InputMap.has_action(action):
        InputMap.add_action(action)
    for keycode in keys:
        var event := InputEventKey.new()
        event.physical_keycode = keycode
        if not InputMap.action_has_event(action, event):
            InputMap.action_add_event(action, event)
