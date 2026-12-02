extends Node2D
## Open world demo: GMRegions streams seeded regions (overworld chunks and dungeons) around the player.
## Move with the usual keys. Attack (nearest raider), walk over loot or keys to take them, use doors with
## interact (E): open, close, or unlock a locked one when you carry a key, or take stairs up and down.
## E also talks to a resident beside you: hand over a delivery, report back, or hear a quest offer.
## C opens the character creator; M opens the world map; J opens the quest log; P opens the character sheet;
## I opens the inventory. E beside a loot cache or a fallen raider opens it next to your pack; caches hold
## items made by the items rules module, better the farther and deeper. A raider leaves its gear and loot.
## GM tools (debug builds): R restyles the nearest NPC in the character creator.
## Save and load as usual.
## Fallen raiders leave corpses; caches and corpses keep what you leave in them; doors stay as you left them.

const WORLD_ID := "open_world"
const WORLD_SEED := 4242

var world: Node2D
var player: CharacterBody2D
var label: Label
var taken := 0
var _note := ""

func _ready() -> void:
    world = Node2D.new()
    world.name = "World"
    add_child(world)
    _create_player()
    var camera := Camera2D.new()
    player.add_child(camera)
    camera.set_script(load("res://scenes/player_camera.gd"))
    camera.position = Vector2(0, 0) # Spring arm/Iso offset handled in script
    var canvas := CanvasLayer.new()
    add_child(canvas)
    label = Label.new()
    label.position = Vector2(16, 16)
    canvas.add_child(label)
    GMAgents.player = player
    GMAppearance.player_character_changed.connect(_on_player_character_changed)
    var started := GMRegions.start(world, player, WORLD_ID, WORLD_SEED)
    if not started.ok:
        push_error(started.detail)

func _exit_tree() -> void:
    GMRegions.stop()
    if GMAppearance.player_character_changed.is_connected(_on_player_character_changed):
        GMAppearance.player_character_changed.disconnect(_on_player_character_changed)

func _on_player_character_changed(character: Dictionary) -> void:
    if is_instance_valid(player):
        GMAppearance.apply_to_entity(player, character.spec)

func _create_player() -> void:
    player = CharacterBody2D.new()
    player.name = "Player"
    player.position = Vector2(512, 512)
    player.add_to_group("actors")
    player.add_to_group("gm_persistent")
    player.set_meta("gm_save_id", "ow_player")
    world.add_child(player)
    var collision := CollisionShape2D.new()
    var shape := CircleShape2D.new()
    shape.radius = 12.0
    collision.shape = shape
    player.add_child(collision)
    var look := Node2D.new()
    look.set_script(load("res://scenes/player_visual.gd"))
    player.add_child(look)
    var runtime := GMEntityRuntime.new()
    runtime.name = "RuntimeComponents"
    player.add_child(runtime)
    runtime.configure_from_entity({"components": [
        {"type": "health", "component_id": "health", "values": {"max_health": 100, "current_health": 100}},
        {"type": "movement", "component_id": "movement", "values": {"speed": 220, "acceleration": 900}},
        {"type": "inventory", "component_id": "inventory", "values": {"slot_capacity": 12, "weight_capacity": 30}},
        {"type": "appearance", "component_id": "appearance", "values": {"spec": GMAppearance.player_character().spec}},
        {"type": "faction", "component_id": "faction", "values": {"faction_id": "heroes", "relationships": {"raiders": "hostile"}}},
        {"type": "combat", "component_id": "combat", "values": {"attack_power": 22, "attack_range": 58, "attack_cooldown": 0.45, "targeting": "hostile"}},
        {"type": "sheet", "component_id": "sheet", "values": GMSheetComponent.player_values()},
        {"type": "effects", "component_id": "effects", "values": {"effects": []}}]})
    GMNeeds.give_kit(player)  # starting supplies (content/characters/player.json kit)

## A raider falls: its gear and a roll of its loot table stay behind in a corpse.
func fall(foe: Node2D) -> void:
    var table: Variant = GMFileUtil.read_json("res://content/loot_tables/raider_guard_loot.json")
    var save_id := str(foe.get_meta("gm_save_id", foe.name))
    var drops: Array = []
    if table is Dictionary:
        var text := "%d:%s" % [WORLD_SEED, save_id]
        drops = GMLootTable.roll(table.get("entries", []), text.hash(), int(table.get("rolls", 1)), {"module": _items_module(), "item_level": _level_at(foe.global_position), "seed_text": text})
    GMItems.leave_corpse(foe, drops, GMRegions.container)
    GMWorld.despawn_entity(foe)
    taken += 1

## The nearest loot cache or corpse within reach, or null.
func _container_near() -> Node2D:
    var near: Array = GMItems.containers_near(player, GMTuning.number("inventory.reach_player"))
    return near[0] if not near.is_empty() else null

## Open a cache or corpse beside the pack. A cache fills the first time, at the item level of its region.
func open_container(node: Node2D) -> bool:
    return GMGear.open_container(node, _level_at(node.global_position), "%d:%s" % [WORLD_SEED, str(node.get_meta("gm_save_id", node.name))])

func _items_module() -> Dictionary:
    var sheet := _component(player, "sheet") as GMSheetComponent
    return GMRules.for_system(sheet.system_id if sheet != null else "", "items")

func _level_at(p: Vector2) -> int:
    return GMItems.level_for_key(_items_module(), GMRegions.key_at(p))

func _component(node: Node, kind: String) -> GMRuntimeComponent:
    var runtime := node.get_node_or_null("RuntimeComponents") as GMEntityRuntime
    return runtime.get_component_by_type(kind) if runtime != null else null

func _region_entities(blueprint: String) -> Array[Node2D]:
    var out: Array[Node2D] = []
    for node in get_tree().get_nodes_in_group("gm_persistent"):
        var context: Variant = node.get_meta("gm_blueprint_context", {})
        if node is Node2D and context is Dictionary and str(context.get("blueprint_id", "")) == blueprint and context.has("region"):
            out.append(node)
    return out

## GM tools: the nearest NPC with a look within reach, or null.
func _npc_near() -> Node2D:
    var best: Node2D = null
    var best_d := 64.0
    for node in get_tree().get_nodes_in_group("gm_persistent"):
        if node is Node2D and node != player and _component(node, "appearance") != null:
            var d := (node as Node2D).global_position.distance_to(player.global_position)
            if d < best_d:
                best_d = d
                best = node
    return best

## The nearest settlement resident within talking distance, or null.
func _resident_near() -> Node2D:
    var best: Node2D = null
    var best_d := 52.0
    for node in get_tree().get_nodes_in_group("gm_persistent"):
        var context: Variant = node.get_meta("gm_blueprint_context", {})
        if node is Node2D and context is Dictionary and context.has("role"):
            var d := (node as Node2D).global_position.distance_to(player.global_position)
            if d < best_d:
                best_d = d
                best = node
    return best

func _physics_process(delta: float) -> void:
    var direction := Input.get_vector("move_left", "move_right", "move_up", "move_down")
    var movement := _component(player, "movement") as GMMovementComponent
    if movement != null:
        movement.move_direction(Vector3(direction.x, direction.y, 0.0), delta)
    if Input.is_action_just_pressed("attack"):
        var foes := _region_entities("guard_patrol")
        foes.sort_custom(func(a: Node2D, b: Node2D) -> bool: return a.global_position.distance_to(player.global_position) < b.global_position.distance_to(player.global_position))
        if not foes.is_empty() and (_component(player, "combat") as GMCombatComponent).attack(foes[0]):
            var health := _component(foes[0], "health") as GMHealthComponent
            if health != null and health.current_health <= 0.0:
                fall(foes[0])
    for found in _region_entities("door_key"):
        if found.global_position.distance_to(player.global_position) < 24.0:
            var opens := str(found.get_meta("gm_blueprint_context", {}).get("key_id", ""))
            (_component(player, "inventory") as GMInventoryComponent).add_item({"id": opens if not opens.is_empty() else "key", "kind": "key",
                "name": "Iron key", "opens": opens, "weight": 0.1})
            GMWorld.despawn_entity(found)
            _note = "You found a key%s." % (" (%s)" % opens if not opens.is_empty() else "")
    var chest := _container_near()
    if Input.is_action_just_pressed("interact") and not GMMagic.spellmakers_near(player).is_empty() and not GMUI.is_open("spellmaker"):
        GMSpellbook.open_maker()
    elif Input.is_action_just_pressed("interact") and chest != null and not GMUI.is_open("container"):
        open_container(chest)
    elif Input.is_action_just_pressed("interact") and _resident_near() != null:
        _note = str(GMQuests.talk_to(_resident_near()).detail)
    elif Input.is_action_just_pressed("interact"):
        var doors := GMRegions.doors_near(player.global_position, GMRegions.door_reach)
        var stairs := GMRegions.stairs_near(player.global_position, GMRegions.door_reach)
        if not stairs.is_empty() and (doors.is_empty() or float(stairs[0].distance) <= float(doors[0].distance)):
            _note = str(GMRegions.use_stairs(str(stairs[0].id), player).detail)
        elif doors.is_empty():
            _note = "No door or stairs within reach."
        else:
            var d: Dictionary = doors[0]
            var verb := "unlock" if bool(d.locked) else "toggle"
            var result := GMRegions.use_door(str(d.id), verb, player)
            if result.ok and verb == "unlock":
                result = GMRegions.use_door(str(d.id), "open", player)
            _note = str(result.detail)
    if Input.is_action_just_pressed("open_character") and not GMUI.is_open("character_creator"):
        GMAppearance.open_creator()
    if Input.is_action_just_pressed("open_map") and not GMUI.is_open("world_map"):
        GMUI.open_screen("world_map")
    if Input.is_action_just_pressed("open_quests") and not GMUI.is_open("quests"):
        GMUI.open_screen("quests")
    if Input.is_action_just_pressed("restyle_npc") and GMAppearance.gm_tools and not GMUI.is_open("character_creator"):
        var npc := _npc_near()
        _note = "Restyling %s." % str(npc.get_meta("gm_blueprint_context", {}).get("name", npc.name)) if npc != null and GMAppearance.open_creator_for(npc) else "No NPC within reach to restyle."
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
    if Input.is_action_just_pressed("save_game"):
        GMSaves.save_game(WORLD_ID)
    if Input.is_action_just_pressed("load_game"):
        GMSaves.load_game(WORLD_ID)
    var key := GMRegions.key_at(player.global_position)
    var m := GMRegions.manifest_of(key)
    var place := str(m.get("place_name", "")) if not str(m.get("place_name", "")).is_empty() else str(m.get("landmark", {}).get("name", ""))
    label.text = "%s  %s%s  %s %s  regions loaded: %d  raiders fallen: %d\n%s\n%s" % [GMClock.text(), key, "  " + place if not place.is_empty() else "",
        m.get("biome", "?"), m.get("kind", "?"), GMRegions.loaded_keys().size(), taken, _note,
        GMInput.hints([["Interact", "interact"], ["Inventory", "open_inventory"], ["Work", "open_work"], ["Build", "open_build"], ["Rest", "open_rest"], ["Menu", "open_menu"]])]

## A spell's outcome on the status line.
func _note_spell(text: String) -> void:
    _note = text
