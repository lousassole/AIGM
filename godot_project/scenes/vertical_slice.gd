extends Node2D

const GUARD_SCENE := "res://scenes/guard.tscn"
const PICKUP_SCENE := "res://scenes/pickup.tscn"
const BOUNTY_SCENE := "res://scenes/bounty.tscn"
const MAX_RAIDERS := 3
const TIMES_OF_DAY := {"dawn": Color(1.0, 0.86, 0.78), "day": Color(1, 1, 1), "dusk": Color(0.86, 0.7, 0.76), "night": Color(0.45, 0.5, 0.75)}

var player: Node2D
var guard: Node2D
var pickup: Node2D
var player_health: GMHealthComponent
var player_inventory: GMInventoryComponent
var player_quest: GMQuestComponent
var player_combat: GMCombatComponent
var guard_health: GMHealthComponent
var status_label: Label
var title_label: Label
var subtitle_label: Label
var guard_bar: ProgressBar
var player_visual: Node2D
var guard_visual: Node2D
var swing_cooldown := 0.0
var guard_home := Vector2(650, 350)
var world_seed := 7319
var _hud_open := false
var raiders: Array[Node2D] = []
var time_of_day := "day"
var _raider_seq := 0
var _shade: CanvasModulate
var _handlers := {}
var _restoring := false
var _player_hp := 100.0
var _message := "Find the raider guard, defeat it, and recover its loot."

func _ready() -> void:
    _create_ui()
    _hud_open = GMUI.open_screen("hud")
    _load_camp_layout()
    _create_player()
    _spawn_guard()
    _shade = CanvasModulate.new()
    _shade.name = "TimeOfDay"
    add_child(_shade)
    _register_director_handlers()
    _register_obstacles()
    GMCanon.canon_changed.connect(_on_canon_changed)
    GMAgents.npc_said.connect(_on_npc_said)
    GMAgents.player = player
    GMAppearance.player_character_changed.connect(_on_player_character_changed)
    GMCanon.note("I came to %s to deal with %s." % [_title_case(GMCanon.text("camp_title", "the raider camp")), GMCanon.text("guard_title", "the camp guard")])
    _refresh_ui()

func _exit_tree() -> void:
    if _hud_open:
        GMUI.close_screen("hud")
    for action_type in _handlers:
        GMDirector.unregister_action_handler(action_type, _handlers[action_type])
    if GMAgents.npc_said.is_connected(_on_npc_said):
        GMAgents.npc_said.disconnect(_on_npc_said)
    if GMAppearance.player_character_changed.is_connected(_on_player_character_changed):
        GMAppearance.player_character_changed.disconnect(_on_player_character_changed)
    if GMCanon.canon_changed.is_connected(_on_canon_changed):
        GMCanon.canon_changed.disconnect(_on_canon_changed)

func _create_ui() -> void:
    var canvas := CanvasLayer.new()
    add_child(canvas)
    var top := PanelContainer.new()
    top.position = Vector2(16, 84)
    top.custom_minimum_size = Vector2(360, 84)
    var top_box := VBoxContainer.new()
    top_box.add_theme_constant_override("separation", 5)
    top.add_child(top_box)
    var title := Label.new()
    title_label = title
    title.text = GMCanon.text("camp_title", "THE RAIDER CAMP")
    title.add_theme_font_size_override("font_size", 20)
    title.add_theme_color_override("font_color", Color(0.95,0.78,0.48))
    top_box.add_child(title)
    var subtitle := Label.new()
    subtitle_label = subtitle
    subtitle.text = GMCanon.text("camp_subtitle", "A GAME MASTER VERTICAL SLICE")
    subtitle.add_theme_font_size_override("font_size", 10)
    subtitle.add_theme_color_override("font_color", Color(0.65,0.72,0.69))
    top_box.add_child(subtitle)
    status_label = Label.new()
    status_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
    status_label.custom_minimum_size = Vector2(320, 28)
    top_box.add_child(status_label)
    var controls := Label.new()
    controls.text = _hints()  # the player's own keys (docs/MENUS.md)
    GMInput.bindings_changed.connect(func() -> void: controls.text = _hints())
    controls.position = Vector2(475, 620)
    controls.add_theme_font_size_override("font_size", 11)
    canvas.add_child(controls)
    canvas.add_child(top)
    guard_bar = ProgressBar.new()
    guard_bar.position = Vector2(0,0)
    guard_bar.size = Vector2(74, 7)
    guard_bar.show_percentage = false
    guard_bar.visible = false
    add_child(guard_bar)

func _create_player() -> void:
    player = CharacterBody2D.new()
    player.name = "Player"
    player.position = Vector2(180, 350)
    player.add_to_group("actors")
    player.add_to_group("gm_persistent")
    player.set_meta("gm_save_id", "slice_player")
    add_child(player)
    var collision := CollisionShape2D.new()
    var shape := CircleShape2D.new()
    shape.radius = 12.0
    collision.shape = shape
    player.add_child(collision)
    player_visual = Node2D.new()
    player_visual.name = "PlayerVisual"
    player_visual.set_script(load("res://scenes/player_visual.gd"))
    player.add_child(player_visual)
    var runtime := GMEntityRuntime.new()
    runtime.name = "RuntimeComponents"
    player.add_child(runtime)
    var errors := runtime.configure_from_entity({"components": [
        {"type": "health", "component_id": "health", "values": {"max_health": 100, "current_health": 100}},
        {"type": "movement", "component_id": "movement", "values": {"speed": 185, "acceleration": 900}},
        {"type": "inventory", "component_id": "inventory", "values": {"slot_capacity": 12, "weight_capacity": 30}},
        {"type": "faction", "component_id": "faction", "values": {"faction_id": "heroes", "relationships": {"raiders": "hostile"}}},
        {"type": "combat", "component_id": "combat", "values": {"attack_power": 22, "attack_range": 58, "attack_cooldown": 0.45, "targeting": "hostile"}},
        {"type": "sheet", "component_id": "sheet", "values": GMSheetComponent.player_values()},
        {"type": "effects", "component_id": "effects", "values": {"effects": []}},
        {"type": "appearance", "component_id": "appearance", "values": {"spec": GMAppearance.player_character().spec}},
        {"type": "quest", "component_id": "quest", "values": {"objectives": [
            {"id": "defeat_guard", "event": "slice_guard_defeated", "target": 1},
            {"id": "recover_loot", "event": "slice_loot_collected", "target": 1}
        ]}}
    ]})
    for error in errors:
        push_warning(error)
    GMNeeds.give_kit(player)  # starting supplies (content/characters/player.json kit)
    player_health = runtime.get_component_by_type("health") as GMHealthComponent
    player_inventory = runtime.get_component_by_type("inventory") as GMInventoryComponent
    player_quest = runtime.get_component_by_type("quest") as GMQuestComponent
    player_combat = runtime.get_component_by_type("combat") as GMCombatComponent
    player_health.died.connect(_on_player_died)
    player_health.health_changed.connect(_on_player_health_changed)

func _guard_components(home: Vector2) -> Array:
    var blueprint := _read_json("res://content/blueprints/guard_patrol.json")
    var components: Array = blueprint.get("components", []).duplicate(true)
    for component in components:
        if str(component.get("type", "")) == "health":
            component["values"]["current_health"] = float(component["values"].get("max_health", 70))
        elif str(component.get("type", "")) == "movement":
            component["values"]["acceleration"] = 500
        elif str(component.get("type", "")) == "perception":
            component["values"]["detection_interval"] = 0.2
        elif str(component.get("type", "")) == "combat":
            component["values"]["attack_cooldown"] = 1.0
        elif str(component.get("type", "")) == "state_machine":
            component["values"].merge({
                "initial_state": "patrol", "attack_range": 46, "home_position": [home.x, home.y],
                "patrol_points": [[home.x - 55.0, home.y], [home.x + 55.0, home.y]], "patrol_speed_scale": 0.55,
                "states": {"patrol": {}, "pursue": {}, "attack": {"action": {"type": "attack_target"}, "then": "pursue"}, "return": {}},
                "transitions": [
                    {"from": "patrol", "event": "target_detected", "to": "pursue"},
                    {"from": "pursue", "event": "target_lost", "to": "return"},
                    {"from": "attack", "event": "target_lost", "to": "return"},
                    {"from": "return", "event": "target_detected", "to": "pursue"}
                ]
            }, true)
    return components

func _spawn_guard() -> void:
    var components := _guard_components(guard_home)
    guard = GMWorld.spawn_entity(GUARD_SCENE, self, "slice_guard", {"components": components}, {"blueprint_id": "guard_patrol", "generation_seed": world_seed, "role": "camp_guard"}, {"home": "slice_guard_post"})
    if not is_instance_valid(guard):
        _set_message("Could not spawn guard. Check the guard scene path.")
        return
    guard.global_position = guard_home
    var runtime := _runtime_for(guard)
    guard_health = runtime.get_component_by_type("health") as GMHealthComponent if runtime != null else null
    if guard_health != null:
        guard_health.died.connect(_on_guard_defeated)
        guard_health.health_changed.connect(_on_guard_health_changed)
        guard_bar.visible = true

func _physics_process(delta: float) -> void:
    if not is_instance_valid(player):
        return
    var direction := Input.get_vector("move_left", "move_right", "move_up", "move_down")
    var movement := _runtime_for(player).get_component_by_type("movement") as GMMovementComponent
    if movement != null:
        movement.move_direction(Vector3(direction.x, direction.y, 0.0), delta)
    if Input.is_action_just_pressed("attack"):
        _player_attack()
    swing_cooldown = maxf(0.0, swing_cooldown - delta)
    if Input.is_action_just_pressed("interact"):
        _interact()
    if Input.is_action_just_pressed("open_chat") and not GMUI.is_open("chat"):
        GMUI.open_screen("chat")
    if Input.is_action_just_pressed("open_character") and not GMUI.is_open("character_creator"):
        GMAppearance.open_creator()
    if Input.is_action_just_pressed("open_inventory") and not GMUI.is_open("inventory"):
        GMUI.open_screen("inventory")
    if Input.is_action_just_pressed("open_spellbook") and not GMUI.is_open("spellbook"):
        GMUI.open_screen("spellbook")
    if Input.is_action_just_pressed("open_rest") and not GMUI.is_open("rest"):
        GMUI.open_screen("rest")
    if Input.is_action_just_pressed("open_alchemy") and not GMUI.is_open("alchemy"):
        GMCraftingUI.open("alchemy")
    if Input.is_action_just_pressed("open_enchanting") and not GMUI.is_open("enchanting"):
        GMCraftingUI.open("enchanting")
    if Input.is_action_just_pressed("open_build") and not GMUI.is_open("build"):
        GMUI.open_screen("build")
    if Input.is_action_just_pressed("open_work") and not GMUI.is_open("work"):
        GMWork.message = ""
        GMUI.open_screen("work")
    if Input.is_action_just_pressed("cast_spell") and not GMUI.has_modal():
        var cast_result := GMSpellbook.cast_ready(player.get_global_mouse_position())
        if not str(cast_result.get("detail", "")).is_empty():
            _note_spell(str(cast_result.detail))
    if Input.is_action_just_pressed("open_sheet") and not GMUI.is_open("character_sheet"):
        GMAppearance.sheet_selected = ""
        GMUI.open_screen("character_sheet")
    if Input.is_action_just_pressed("talk"):
        GMAgents.start_listening()
    if Input.is_action_just_released("talk"):
        GMAgents.stop_listening()
    if Input.is_action_just_pressed("save_game"):
        if GMSaves.save_game("vertical_slice"):
            _set_message("World saved. Try defeating the guard, then reload to verify persistence.")
    if Input.is_action_just_pressed("load_game"):
        _restoring = true
        var loaded := GMSaves.load_game("vertical_slice")
        _restoring = false
        if loaded:
            _rebind_runtime_references()
            _set_message("World restored from save.")
    _refresh_ui()
    queue_redraw()

func _nearest_foe() -> Node2D:
    var best: Node2D = null
    for foe in [guard] + raiders:
        if is_instance_valid(foe) and (best == null or player.global_position.distance_to(foe.global_position) < player.global_position.distance_to(best.global_position)):
            best = foe
    return best

func _player_attack() -> void:
    var target := _nearest_foe()
    if target == null:
        _set_message("No living guard is nearby.")
        return
    if player_combat.attack(target):
        if is_instance_valid(player_visual):
            player_visual.call("play_swing")
        _set_message("You strike the guard." if target == guard else "You strike the raider.")
    else:
        _set_message("Out of range, cooling down, or no valid hostile target.")

func _on_guard_defeated() -> void:
    if not is_instance_valid(guard):
        return
    GMEvents.publish(&"slice_guard_defeated", {"entity_id": "slice_guard"})
    GMCanon.note("I defeated %s at %s." % [GMCanon.text("guard_title", "the camp guard"), _title_case(GMCanon.text("camp_title", "the raider camp"))])
    _set_message("Guard defeated. Loot dropped nearby!")
    var loot_data := _read_json("res://content/loot_tables/raider_guard_loot.json")
    var drops := GMLootTable.roll(loot_data.get("entries", []), world_seed, int(loot_data.get("rolls", 1)))
    if not drops.is_empty():
        pickup = GMWorld.spawn_entity(PICKUP_SCENE, self, "slice_loot_1", {}, {"source_blueprint": "guard_patrol", "loot_seed": world_seed}, {})
        if is_instance_valid(pickup):
            pickup.global_position = guard.global_position + Vector2(30, 0)
            pickup.set_meta("gm_item", drops[0])
    GMWorld.despawn_entity(guard)
    guard = null
    guard_health = null
    guard_bar.visible = false

func _collect_pickup() -> void:
    if not is_instance_valid(pickup):
        _set_message("There is no loot nearby.")
        return
    if player.global_position.distance_to(pickup.global_position) > 65.0:
        _set_message("Move closer to the loot and press %s." % GMInput.key_text("interact").get_slice(" / ", 0))
        return
    var item: Dictionary = pickup.get_meta("gm_item", {"id": "healing_potion", "name": "Healing Potion", "weight": 0.5, "count": 1})
    if player_inventory.add_item(item):
        GMEvents.publish(&"slice_loot_collected", {"item_id": str(item.get("id", "unknown"))})
        GMWorld.despawn_entity(pickup)
        pickup = null
        _set_message("Collected %s × %s." % [str(item.get("name", item.get("id", "item"))), str(item.get("count", 1))])
    else:
        _set_message("Inventory is full or too heavy.")

func _on_player_died() -> void:
    _set_message("You were defeated. Load your last save with L.")

func _rebind_runtime_references() -> void:
    player = get_node_or_null("Player") as Node2D
    GMAgents.player = player
    player_visual = player.get_node_or_null("PlayerVisual") as Node2D if is_instance_valid(player) else null
    var player_runtime := _runtime_for(player) if is_instance_valid(player) else null
    if player_runtime != null:
        player_health = player_runtime.get_component_by_type("health") as GMHealthComponent
        player_inventory = player_runtime.get_component_by_type("inventory") as GMInventoryComponent
        player_quest = player_runtime.get_component_by_type("quest") as GMQuestComponent
        player_combat = player_runtime.get_component_by_type("combat") as GMCombatComponent
        if player_health != null and not player_health.health_changed.is_connected(_on_player_health_changed):
            player_health.health_changed.connect(_on_player_health_changed)
        if player_health != null and not player_health.died.is_connected(_on_player_died):
            player_health.died.connect(_on_player_died)
    guard = _find_by_save_id("slice_guard") as Node2D
    pickup = _find_by_save_id("slice_loot_1") as Node2D
    var guard_runtime := _runtime_for(guard) if is_instance_valid(guard) else null
    guard_health = guard_runtime.get_component_by_type("health") as GMHealthComponent if guard_runtime != null else null
    if guard_health != null:
        if not guard_health.health_changed.is_connected(_on_guard_health_changed):
            guard_health.health_changed.connect(_on_guard_health_changed)
        if not guard_health.died.is_connected(_on_guard_defeated):
            guard_health.died.connect(_on_guard_defeated)
    guard_bar.visible = is_instance_valid(guard_health)
    raiders.clear()
    for child in get_children():
        if str(child.get_meta("gm_save_id", "")).begins_with("slice_raider_"):
            _bind_raider(child as Node2D)

func _find_by_save_id(save_id: String) -> Node:
    for child in get_children():
        if str(child.get_meta("gm_save_id", "")) == save_id:
            return child
    return null

func _runtime_for(node: Node) -> GMEntityRuntime:
    if not is_instance_valid(node):
        return null
    for child in node.get_children():
        if child is GMEntityRuntime:
            return child as GMEntityRuntime
    return null

func _refresh_ui() -> void:
    if is_instance_valid(status_label) and is_instance_valid(player_health):
        status_label.text = "PACK  %d%% full     %s" % [roundi(player_inventory.fullness() * 100.0), _message]
        GMUI.publish("player.health.current", player_health.current_health)
        GMUI.publish("player.health.max", player_health.max_health)
    if is_instance_valid(guard_bar) and is_instance_valid(guard_health) and is_instance_valid(guard):
        guard_bar.max_value = guard_health.max_health
        guard_bar.value = guard_health.current_health
        guard_bar.global_position = guard.global_position + Vector2(-37,-38)
    if is_instance_valid(player_quest):
        var progress := player_quest.get_progress()
        var defeated: Dictionary = progress.get("defeat_guard", {})
        var recovered: Dictionary = progress.get("recover_loot", {})
        GMUI.publish("quest.title", "Raider Camp")
        var bounty_text := _bounty_text()
        GMUI.publish("quest.progress", "Defeat the raider %d/%d, recover the loot %d/%d" % [int(defeated.get("current", 0)), int(defeated.get("target", 1)), int(recovered.get("current", 0)), int(recovered.get("target", 1))] + bounty_text)

## The player confirmed a look in the character creator: redress the avatar.
func _on_player_character_changed(character: Dictionary) -> void:
    if is_instance_valid(player):
        GMAppearance.apply_to_entity(player, character.spec)
        _set_message("%s is ready." % (character.name if not str(character.name).is_empty() else "Your character"))

func _on_player_health_changed(current: float, _maximum: float) -> void:
    # Only a loss of health is a hit. A load restores health without hurting anyone.
    if is_instance_valid(player_visual) and not _restoring and current < _player_hp - 0.01:
        player_visual.call("play_hurt")
    _player_hp = current

func _on_guard_health_changed(_current: float, _maximum: float) -> void:
    _refresh_ui()

func _set_message(message: String) -> void:
    _message = message
    _refresh_ui()

func _draw() -> void:
    draw_rect(Rect2(0,0,1024,720), Color("111a18"))
    draw_rect(Rect2(40,145,880,500), Color("26372d"))
    # Irregular paths and worn earth
    draw_colored_polygon(PackedVector2Array([Vector2(40,325),Vector2(260,305),Vector2(440,355),Vector2(610,330),Vector2(920,380),Vector2(920,445),Vector2(620,405),Vector2(430,430),Vector2(240,365),Vector2(40,390)]), Color("65533a"))
    draw_colored_polygon(PackedVector2Array([Vector2(470,145),Vector2(545,145),Vector2(565,290),Vector2(510,390),Vector2(455,390),Vector2(495,280)]), Color("756044",0.75))
    for x in range(60,900,40):
        for y in range(165,645,40):
            draw_circle(Vector2(x + ((x*y)%13),y + ((x+y)%9)), 1.4, Color(0.72,0.68,0.49,0.12))
    # Palisade perimeter
    for x in range(55,910,22):
        draw_rect(Rect2(x,151,14,25), Color("514638"))
        draw_line(Vector2(x+2,151),Vector2(x+7,142),Color("857458"),2)
        draw_rect(Rect2(x,615,14,25), Color("514638"))
    for y in range(180,615,24):
        draw_rect(Rect2(43,y,18,15),Color("514638"))
        draw_rect(Rect2(899,y,18,15),Color("514638"))
    # Tents, crates, fire pit and supplies
    _draw_tent(Vector2(190,235), Color("8b6844"))
    _draw_tent(Vector2(785,235), Color("665b48"))
    _draw_crate(Vector2(300,485))
    _draw_crate(Vector2(335,480))
    _draw_crate(Vector2(740,490))
    draw_circle(Vector2(510,500),25,Color("30251d"))
    draw_circle(Vector2(510,500),15,Color("e27a32"))
    draw_circle(Vector2(510,500),7,Color("ffd27a"))
    for i in range(5):
        var a := float(i)*TAU/5.0
        draw_circle(Vector2(510,500)+Vector2(cos(a),sin(a))*30,5,Color("77746b"))
    # Guard post and lookout marker
    draw_rect(Rect2(guard_home-Vector2(36,34),Vector2(72,68)),Color(0.18,0.13,0.1,0.35),false,2)
    draw_string(ThemeDB.fallback_font, Vector2(guard_home.x-31,guard_home.y-43), "WATCH", HORIZONTAL_ALIGNMENT_LEFT,-1,10,Color("d7c39d"))
    if is_instance_valid(player):
        draw_circle(player.position+Vector2(0,19),19,Color(0,0,0,0.15))

func _draw_tent(center: Vector2, color: Color) -> void:
    draw_colored_polygon(PackedVector2Array([center+Vector2(-52,22),center+Vector2(0,-35),center+Vector2(52,22)]),color)
    draw_colored_polygon(PackedVector2Array([center+Vector2(0,-35),center+Vector2(15,22),center+Vector2(52,22)]),color.darkened(0.25))
    draw_line(center+Vector2(0,-35),center+Vector2(0,22),Color("3d3025"),2)
    draw_rect(Rect2(center+Vector2(-10,5),Vector2(20,17)),Color("30271f"))

func _draw_crate(center: Vector2) -> void:
    draw_rect(Rect2(center-Vector2(13,12),Vector2(26,24)),Color("8a6038"))
    draw_rect(Rect2(center-Vector2(13,12),Vector2(26,24)),Color("c09158"),false,2)
    draw_line(center+Vector2(-11,-9),center+Vector2(11,9),Color("5e412a"),2)
    draw_line(center+Vector2(11,-9),center+Vector2(-11,9),Color("5e412a"),2)

func _load_camp_layout() -> void:
    var camp := _read_json("res://content/blueprints/raider_camp.json")
    world_seed = int(camp.get("metadata", {}).get("generation_seed", world_seed))
    for child in camp.get("children", []):
        if str(child.get("blueprint_id", "")) != "guard_patrol":
            continue
        var placement: Dictionary = child.get("transform", {})
        var at: Dictionary = placement.get("position", {})
        guard_home = Vector2(float(at.get("x", guard_home.x)), float(at.get("y", guard_home.y)))
        break

func _read_json(path: String) -> Dictionary:
    if not FileAccess.file_exists(path):
        push_warning("Missing game data file: %s" % path)
        return {}
    var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(path))
    return parsed if parsed is Dictionary else {}

# ------------------------------------------------------------------ Director actions
# The World Director proposes; these handlers decide what a proposal does in this slice.
# GMDirector checks permissions and GM override before any handler runs.

func _register_director_handlers() -> void:
    _handlers = {"request_encounter": _director_encounter, "propose_quest": _director_quest, "modify_world": _director_world}
    for action_type in _handlers:
        GMDirector.register_action_handler(action_type, _handlers[action_type])

func _prune_raiders() -> void:
    raiders = raiders.filter(func(r: Node2D) -> bool: return is_instance_valid(r))

func _bind_raider(raider: Node2D) -> void:
    if raider == null or raiders.has(raider):
        return
    raiders.append(raider)
    var health := _runtime_for(raider).get_component_by_type("health") as GMHealthComponent if _runtime_for(raider) != null else null
    if health != null and not health.has_meta("slice_bound"):
        health.set_meta("slice_bound", true)
        health.died.connect(_on_raider_defeated.bind(raider))

func _spawn_raider(at: Vector2) -> Node2D:
    _raider_seq += 1
    while _find_by_save_id("slice_raider_%d" % _raider_seq) != null:
        _raider_seq += 1
    var raider := GMWorld.spawn_entity(GUARD_SCENE, self, "slice_raider_%d" % _raider_seq, {"components": _guard_components(at)},
        {"blueprint_id": "guard_patrol", "generation_seed": world_seed + _raider_seq, "role": "director_encounter"}, {}) as Node2D
    if raider == null:
        return null
    raider.global_position = at
    _bind_raider(raider)
    return raider

func _on_raider_defeated(raider: Node2D) -> void:
    if not is_instance_valid(raider):
        return
    GMEvents.publish(&"slice_raider_defeated", {"entity_id": str(raider.get_meta("gm_save_id", ""))})
    raiders.erase(raider)
    GMWorld.despawn_entity(raider)
    _set_message("A raider falls.")

func _director_encounter(payload: Dictionary) -> Dictionary:
    _prune_raiders()
    var room := MAX_RAIDERS - raiders.size()
    if room <= 0:
        return {"ok": false, "detail": "%d raiders already roam; the limit is %d" % [raiders.size(), MAX_RAIDERS]}
    var spawned := 0
    for i in mini(clampi(int(payload.get("count", 1)), 1, 2), room):
        var angle := float(_raider_seq + i) * 2.4
        var at := (player.global_position + Vector2(cos(angle), sin(angle)) * 240.0).clamp(Vector2(60, 140), Vector2(1220, 640))
        if _spawn_raider(at) != null:
            spawned += 1
    if spawned > 0:
        _set_message("Raiders approach!")
    return {"ok": spawned > 0, "detail": "spawned %d raider(s)" % spawned}

func _bounty_quest() -> GMQuestComponent:
    var bounty := _find_by_save_id("slice_bounty")
    var runtime := _runtime_for(bounty) if bounty != null else null
    return runtime.get_component_by_type("quest") as GMQuestComponent if runtime != null else null

func _director_quest(payload: Dictionary) -> Dictionary:
    if str(payload.get("objective", "defeat_raiders")) != "defeat_raiders":
        return {"ok": false, "detail": "This slice offers only defeat_raiders bounties"}
    var current := _bounty_quest()
    if current != null and not current.completed:
        return {"ok": false, "detail": "A bounty is already active"}
    _prune_raiders()
    if raiders.is_empty():
        return {"ok": false, "detail": "No raiders roam to hunt; request an encounter first"}
    if current != null:
        GMWorld.despawn_entity(_find_by_save_id("slice_bounty"))
    var title := str(payload.get("title", "")).strip_edges().left(40)
    var target := mini(clampi(int(payload.get("count", 1)), 1, 3), raiders.size())
    var bounty := GMWorld.spawn_entity(BOUNTY_SCENE, self, "slice_bounty", {"components": [{"type": "quest", "component_id": "quest",
        "values": {"objectives": [{"id": "bounty", "event": "slice_raider_defeated", "target": target}]}}]},
        {"title": title if not title.is_empty() else "Raider bounty", "decision": str(payload.get("decision", ""))}, {})
    if bounty == null:
        return {"ok": false, "detail": "Could not post the bounty"}
    _set_message("Bounty posted: %s" % _bounty_title())
    return {"ok": true, "detail": "posted '%s': defeat %d raider(s)" % [_bounty_title(), target]}

func _bounty_title() -> String:
    var bounty := _find_by_save_id("slice_bounty")
    return str((bounty.get_meta("gm_blueprint_context", {}) as Dictionary).get("title", "Raider bounty")) if bounty != null else ""

func _bounty_text() -> String:
    var quest := _bounty_quest()
    if quest == null:
        return ""
    var obj: Dictionary = quest.get_progress().get("bounty", {})
    if quest.completed:
        return " | %s: done" % _bounty_title()
    return " | %s: %d/%d" % [_bounty_title(), int(obj.get("current", 0)), int(obj.get("target", 1))]

func _director_world(payload: Dictionary) -> Dictionary:
    var keys := payload.keys().filter(func(k: Variant) -> bool: return not ["decision", "reason"].has(str(k)))
    if keys != ["time_of_day"]:
        return {"ok": false, "detail": "This slice lets the Director change only time_of_day"}
    var wanted := str(payload.time_of_day)
    if not TIMES_OF_DAY.has(wanted):
        return {"ok": false, "detail": "time_of_day must be dawn, day, dusk, or night"}
    time_of_day = wanted
    _shade.color = TIMES_OF_DAY[wanted]
    return {"ok": true, "detail": "time of day is now %s" % wanted}

# --------------------------------------------------------------------------- canon

func _on_canon_changed(key: String, _old: Variant, _new: Variant, _retcon: String) -> void:
    if key == "text.camp_title" and is_instance_valid(title_label):
        title_label.text = GMCanon.text("camp_title", title_label.text)
    elif key == "text.camp_subtitle" and is_instance_valid(subtitle_label):
        subtitle_label.text = GMCanon.text("camp_subtitle", subtitle_label.text)

func _title_case(value: String) -> String:
    return value.to_lower().capitalize() if value == value.to_upper() else value

# ---------------------------------------------------------------------- talking

## E near a living guard approaches it without words; its agent decides how to react.
## To talk, press T and type (or /w to whisper, /s to shout), or hold V to speak into the microphone.
func _interact() -> void:
    if is_instance_valid(player) and not GMMagic.spellmakers_near(player).is_empty():
        GMSpellbook.open_maker()
        return
    if is_instance_valid(guard) and is_instance_valid(player) and player.global_position.distance_to(guard.global_position) <= 90.0:
        GMAgents.player_addresses("slice_guard")
        _set_message("You approach %s." % GMCanon.text("guard_title", "the camp guard"))
        return
    _collect_pickup()

const SOUNDS := {"grunt": "grunts", "sigh": "sighs", "laugh": "laughs", "growl": "growls", "groan": "groans", "hum": "hums"}
const GESTURES := {"nod": "nods", "wave": "waves", "shrug": "shrugs", "glare": "glares at you", "bow": "bows", "turn_away": "turns away"}

func _on_npc_said(entity_id: String, text: String, expression: Dictionary) -> void:
    var who := (GMCanon.text("guard_title", "the camp guard") if entity_id == "slice_guard" else "a raider").capitalize()
    var parts: Array[String] = []
    if SOUNDS.has(str(expression.get("vocalize", ""))):
        parts.append(SOUNDS[str(expression.vocalize)])
    if GESTURES.has(str(expression.get("emote", ""))):
        parts.append(GESTURES[str(expression.emote)])
    var manner := " and ".join(parts)
    if text.is_empty():
        _set_message("%s %s." % [who, manner])
    elif manner.is_empty():
        _set_message("%s: \"%s\"" % [who, text])
    else:
        _set_message("%s %s: \"%s\"" % [who, manner, text])

# -------------------------------------------------------------------- pathfinding

const TENTS := [Vector2(190, 235), Vector2(785, 235)]
const CRATES := [Vector2(300, 485), Vector2(335, 480), Vector2(740, 490)]

## The drawn camp has no colliders; these rectangles tell NPC pathfinding what to walk around.
func _register_obstacles() -> void:
    GMAgents.pathfinder.set_bounds(Rect2(0, 0, 1280, 720))
    GMAgents.pathfinder.clear_obstacles()
    for center in TENTS:
        GMAgents.pathfinder.add_obstacle(Rect2(center + Vector2(-52, -35), Vector2(104, 57)))
    for center in CRATES:
        GMAgents.pathfinder.add_obstacle(Rect2(center - Vector2(13, 12), Vector2(26, 24)))

## A spell's outcome on the status line.
func _note_spell(text: String) -> void:
    _set_message(text)

## The controls line, from the current bindings.
func _hints() -> String:
    return GMInput.hints([["Move", "move_up", "move_left", "move_down", "move_right"], ["Attack", "attack"], ["Loot", "interact"],
        ["Character", "open_character"], ["Save", "save_game"], ["Load", "load_game"], ["Menu", "open_menu"]])
