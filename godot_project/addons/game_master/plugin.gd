@tool
extends EditorPlugin

const PORT := 8765
const RESOURCE_SCRIPT := preload("res://addons/game_master/game_entity_resource.gd")
const OUTPUT_ROOT := "res://generated_resources"

var _server := TCPServer.new()
var _peers: Array[StreamPeerTCP] = []
var _buffers: Dictionary = {}
var _status_label: Label


func _enter_tree() -> void:
    var err := _server.listen(PORT, "127.0.0.1")
    if err != OK:
        push_error("Game Master Bridge could not listen on 127.0.0.1:%d (error %d)" % [PORT, err])
    _status_label = Label.new()
    _status_label.text = "Game Master MCP: listening on 127.0.0.1:%d" % PORT
    add_control_to_bottom_panel(_status_label, "Game Master MCP")


func _exit_tree() -> void:
    if _status_label:
        remove_control_from_bottom_panel(_status_label)
        _status_label.queue_free()
    for peer in _peers:
        peer.disconnect_from_host()
    _peers.clear()
    _buffers.clear()
    _server.stop()


func _process(_delta: float) -> void:
    if _server.is_connection_available():
        var peer := _server.take_connection()
        if peer:
            peer.set_no_delay(true)
            _peers.append(peer)
            _buffers[peer.get_instance_id()] = ""

    var disconnected: Array[StreamPeerTCP] = []
    for peer in _peers:
        peer.poll()
        if peer.get_status() != StreamPeerTCP.STATUS_CONNECTED:
            disconnected.append(peer)
            continue

        var available := peer.get_available_bytes()
        if available <= 0:
            continue

        var packet := peer.get_data(available)
        if packet[0] != OK:
            disconnected.append(peer)
            continue

        var key := peer.get_instance_id()
        var buffer: String = _buffers.get(key, "")
        buffer += packet[1].get_string_from_utf8()
        if buffer.length() > 2_000_000:
            _send(peer, {"ok": false, "error": "Request too large"})
            disconnected.append(peer)
            continue

        while buffer.contains("\n"):
            var split_at := buffer.find("\n")
            var line := buffer.substr(0, split_at)
            buffer = buffer.substr(split_at + 1)
            if line.strip_edges().is_empty():
                continue
            _handle_line(peer, line)
        _buffers[key] = buffer

    for peer in disconnected:
        _buffers.erase(peer.get_instance_id())
        _peers.erase(peer)
        peer.disconnect_from_host()


func _handle_line(peer: StreamPeerTCP, line: String) -> void:
    var parsed: Variant = JSON.parse_string(line)
    if not parsed is Dictionary:
        _send(peer, {"ok": false, "error": "Invalid JSON request"})
        return

    var command: String = str(parsed.get("command", ""))
    var payload: Dictionary = parsed.get("payload", {})
    var result: Dictionary = {}

    match command:
        "ping":
            result = {"status": "online", "godot_version": Engine.get_version_info()}
        "get_project_info":
            result = {
                "project_name": ProjectSettings.get_setting("application/config/name", "Godot Project"),
                "project_path": ProjectSettings.globalize_path("res://"),
                "godot_version": Engine.get_version_info()
            }
        "sync_entity_resource":
            result = _sync_entity_resource(payload.get("entity", {}))
        "create_entity_scene":
            result = _create_entity_scene(payload)
        "create_world_scene":
            result = _create_world_scene(payload)
        "place_entity_in_scene":
            result = _place_entity_in_scene(payload)
        "generate_blueprint_scene":
            result = _generate_blueprint_scene(payload)
        "generate_blueprint_instance":
            result = _generate_blueprint_instance(payload)
        _:
            _send(peer, {"ok": false, "error": "Unsupported command: " + command})
            return

    _send(peer, {"ok": true, "result": result})


func _sync_entity_resource(entity: Dictionary) -> Dictionary:
    if entity.is_empty() or not entity.has("id"):
        return {"error": "Entity data is missing an id"}

    var category := str(entity.get("category", "custom")).validate_filename()
    var entity_id := str(entity.get("id", "")).validate_filename()
    var directory := OUTPUT_ROOT.path_join(category)
    var absolute_dir := ProjectSettings.globalize_path(directory)
    DirAccess.make_dir_recursive_absolute(absolute_dir)

    var resource := RESOURCE_SCRIPT.new()
    resource.entity_id = entity_id
    resource.template_id = str(entity.get("template_id", ""))
    resource.category = category
    resource.display_name = str(entity.get("name", entity_id))
    resource.description = str(entity.get("description", ""))
    resource.data = entity.duplicate(true)
    resource.assets = entity.get("assets", {}).duplicate(true)

    var resource_path := directory.path_join(entity_id + ".tres")
    var error := ResourceSaver.save(resource, resource_path)
    if error != OK:
        return {"error": "ResourceSaver failed with error %d" % error}

    get_editor_interface().get_resource_filesystem().scan()
    return {"saved": true, "resource_path": resource_path, "entity_id": entity_id}


func _safe_name(value: String) -> String:
    var cleaned := value.strip_edges().validate_filename()
    return cleaned if not cleaned.is_empty() else "Generated"


func _scene_root(dimension: String, root_name: String) -> Node:
    var root: Node
    match dimension:
        "3d":
            root = Node3D.new()
        "node":
            root = Node.new()
        _:
            root = Node2D.new()
    root.name = _safe_name(root_name)
    return root


func _make_entity_node(entity: Dictionary, dimension: String, position: Dictionary = {}) -> Node:
    var entity_name := str(entity.get("name", entity.get("id", "Entity")))
    var node := _scene_root(dimension, entity_name)
    node.set_meta("game_entity_id", str(entity.get("id", "")))
    node.set_meta("game_template_id", str(entity.get("template_id", "")))
    node.set_meta("game_entity_data", entity.duplicate(true))

    if dimension == "2d":
        (node as Node2D).position = Vector2(float(position.get("x", 0.0)), float(position.get("y", 0.0)))
        var sprite_path := str(entity.get("assets", {}).get("sprite", entity.get("assets", {}).get("icon", "")))
        if sprite_path.begins_with("res://") and ResourceLoader.exists(sprite_path):
            var texture := load(sprite_path) as Texture2D
            if texture:
                var sprite := Sprite2D.new()
                sprite.texture = texture
                sprite.name = "Visual"
                node.add_child(sprite)
                sprite.owner = node
    elif dimension == "3d":
        (node as Node3D).position = Vector3(float(position.get("x", 0.0)), float(position.get("y", 0.0)), float(position.get("z", 0.0)))
        var model_path := str(entity.get("assets", {}).get("model", ""))
        if model_path.begins_with("res://") and ResourceLoader.exists(model_path):
            var packed := load(model_path) as PackedScene
            if packed:
                var model := packed.instantiate()
                model.name = "Visual"
                node.add_child(model)
                model.owner = node
    return node


func _set_scene_owners(node: Node, scene_root: Node) -> void:
    for child in node.get_children():
        child.owner = scene_root
        _set_scene_owners(child, scene_root)


func _save_packed_scene(root: Node, output_path: String) -> Dictionary:
    _set_scene_owners(root, root)
    var packed := PackedScene.new()
    var pack_error := packed.pack(root)
    if pack_error != OK:
        root.free()
        return {"error": "PackedScene.pack failed with error %d" % pack_error}
    var save_error := ResourceSaver.save(packed, output_path)
    root.free()
    if save_error != OK:
        return {"error": "ResourceSaver.save failed with error %d" % save_error}
    get_editor_interface().get_resource_filesystem().scan()
    return {"saved": true, "scene_path": output_path}


func _create_entity_scene(payload: Dictionary) -> Dictionary:
    var entity: Dictionary = payload.get("entity", {})
    if entity.is_empty() or not entity.has("id"):
        return {"error": "Entity data is missing an id"}
    var dimension := str(payload.get("dimension", "2d"))
    var scene_name := _safe_name(str(payload.get("scene_name", entity.get("name", "Entity"))))
    var directory := "res://scenes/generated"
    DirAccess.make_dir_recursive_absolute(ProjectSettings.globalize_path(directory))
    var root := _make_entity_node(entity, dimension)
    return _save_packed_scene(root, directory.path_join(scene_name + ".tscn"))


func _create_world_scene(payload: Dictionary) -> Dictionary:
    var dimension := str(payload.get("dimension", "2d"))
    var scene_name := _safe_name(str(payload.get("scene_name", "World")))
    var entities: Array = payload.get("entities", [])
    var positions: Dictionary = payload.get("positions", {})
    var root := _scene_root(dimension, scene_name)
    for entity_variant in entities:
        if not entity_variant is Dictionary:
            continue
        var entity: Dictionary = entity_variant
        var entity_id := str(entity.get("id", ""))
        var node := _make_entity_node(entity, dimension, positions.get(entity_id, {}))
        root.add_child(node)
        node.owner = root
    var directory := "res://scenes/worlds"
    DirAccess.make_dir_recursive_absolute(ProjectSettings.globalize_path(directory))
    return _save_packed_scene(root, directory.path_join(scene_name + ".tscn"))


func _place_entity_in_scene(payload: Dictionary) -> Dictionary:
    var scene_path := str(payload.get("scene_path", ""))
    if not scene_path.begins_with("res://") or not scene_path.ends_with(".tscn"):
        return {"error": "Invalid scene path"}
    if not ResourceLoader.exists(scene_path):
        return {"error": "Scene does not exist: " + scene_path}
    var packed := load(scene_path) as PackedScene
    if packed == null:
        return {"error": "Could not load PackedScene: " + scene_path}
    var root := packed.instantiate()
    if root == null:
        return {"error": "Could not instantiate scene"}
    var entity: Dictionary = payload.get("entity", {})
    if entity.is_empty():
        root.free()
        return {"error": "Entity data is empty"}
    var dimension := "3d" if root is Node3D else ("2d" if root is Node2D else "node")
    var node := _make_entity_node(entity, dimension, payload.get("position", {}))
    root.add_child(node)
    node.owner = root
    return _save_packed_scene(root, scene_path)


func _generate_blueprint_scene(payload: Dictionary) -> Dictionary:
    var blueprint: Dictionary = payload.get("blueprint", {})
    var tileset: Dictionary = payload.get("tileset", {})
    if blueprint.is_empty() or tileset.is_empty():
        return {"error": "Blueprint and tileset definitions are required"}
    var dimension := str(blueprint.get("dimension", "2d"))
    if dimension != str(tileset.get("dimension", "2d")):
        return {"error": "Blueprint and tileset dimensions do not match"}
    var scene_name := _safe_name(str(payload.get("scene_name", blueprint.get("blueprint_id", "Level"))))
    var directory := "res://scenes/blueprints"
    DirAccess.make_dir_recursive_absolute(ProjectSettings.globalize_path(directory))
    var output_path := directory.path_join(scene_name + ".tscn")
    if ResourceLoader.exists(output_path):
        return {"error": "Scene already exists; choose a new scene_name to avoid overwriting: " + output_path}

    var tile_size: Dictionary = tileset.get("tile_size", {})
    var tile_lookup: Dictionary = {}
    for tile_variant in tileset.get("tiles", []):
        if tile_variant is Dictionary:
            tile_lookup[str(tile_variant.get("tile_id", ""))] = tile_variant

    var root := _scene_root(dimension, scene_name)
    root.set_meta("game_blueprint_id", str(blueprint.get("blueprint_id", "")))
    root.set_meta("game_tileset_id", str(tileset.get("tileset_id", "")))
    for cell_variant in blueprint.get("cells", []):
        if not cell_variant is Dictionary:
            continue
        var cell: Dictionary = cell_variant
        var tile_id := str(cell.get("tile_id", ""))
        if not tile_lookup.has(tile_id):
            root.free()
            return {"error": "Blueprint references missing tile: " + tile_id}
        var tile: Dictionary = tile_lookup[tile_id]
        var scene_path := str(tile.get("scene_path", ""))
        if not scene_path.begins_with("res://") or not ResourceLoader.exists(scene_path):
            root.free()
            return {"error": "Tile scene is missing or invalid: " + scene_path}
        var packed_tile := load(scene_path) as PackedScene
        if packed_tile == null:
            root.free()
            return {"error": "Tile scene is not a PackedScene: " + scene_path}
        var instance := packed_tile.instantiate()
        var cell_name := str(cell.get("name", ""))
        if not cell_name.is_empty():
            instance.name = _safe_name(cell_name)
        else:
            instance.name = _safe_name(tile_id + "_%d_%d_%d" % [int(cell.get("x", 0)), int(cell.get("y", 0)), int(cell.get("z", 0))])
        if dimension == "2d":
            if instance is Node2D:
                var node_2d := instance as Node2D
                node_2d.position = Vector2(float(cell.get("x", 0)) * float(tile_size.get("x", 64)), float(cell.get("y", 0)) * float(tile_size.get("y", 64)))
                node_2d.rotation_degrees = float(cell.get("rotation", 0.0))
                node_2d.scale = Vector2(-1.0 if cell.get("flip_x", false) else 1.0, -1.0 if cell.get("flip_y", false) else 1.0)
        else:
            if instance is Node3D:
                var node_3d := instance as Node3D
                node_3d.position = Vector3(float(cell.get("x", 0)) * float(tile_size.get("x", 4)), float(cell.get("y", 0)) * float(tile_size.get("y", 4)), float(cell.get("z", 0)) * float(tile_size.get("z", 4)))
                node_3d.rotation_degrees = Vector3(0.0, 0.0, float(cell.get("rotation", 0.0)))
                node_3d.scale = Vector3(-1.0 if cell.get("flip_x", false) else 1.0, -1.0 if cell.get("flip_y", false) else 1.0, 1.0)
        instance.set_meta("game_tile_id", tile_id)
        instance.set_meta("game_grid_x", int(cell.get("x", 0)))
        instance.set_meta("game_grid_y", int(cell.get("y", 0)))
        instance.set_meta("game_grid_z", int(cell.get("z", 0)))
        root.add_child(instance)
        instance.owner = root
    return _save_packed_scene(root, output_path)


func _instantiate_registered_scene(scene_path: String, fallback_dimension: String, node_name: String) -> Node:
    if scene_path.is_empty():
        return _scene_root(fallback_dimension, node_name)
    if not scene_path.begins_with("res://") or not ResourceLoader.exists(scene_path):
        return null
    var packed := load(scene_path) as PackedScene
    if packed == null:
        return null
    var node := packed.instantiate()
    node.name = _safe_name(node_name)
    return node


func _apply_instance_transform(node: Node, transform: Dictionary, dimension: String) -> void:
    if dimension == "3d" and node is Node3D:
        var n := node as Node3D
        var pos: Variant = transform.get("position", {})
        var rot: Variant = transform.get("rotation", {})
        var scl: Variant = transform.get("scale", {})
        if pos is Dictionary:
            n.position = Vector3(float(pos.get("x", 0.0)), float(pos.get("y", 0.0)), float(pos.get("z", 0.0)))
        if rot is Dictionary:
            n.rotation_degrees = Vector3(float(rot.get("x", 0.0)), float(rot.get("y", 0.0)), float(rot.get("z", 0.0)))
        if scl is Dictionary:
            n.scale = Vector3(float(scl.get("x", 1.0)), float(scl.get("y", 1.0)), float(scl.get("z", 1.0)))
    elif dimension != "3d" and node is Node2D:
        var n2 := node as Node2D
        var pos2: Variant = transform.get("position", {})
        var scl2: Variant = transform.get("scale", {})
        if pos2 is Dictionary:
            n2.position = Vector2(float(pos2.get("x", 0.0)), float(pos2.get("y", 0.0)))
        n2.rotation_degrees = float(transform.get("rotation_degrees", transform.get("rotation", 0.0)))
        if scl2 is Dictionary:
            n2.scale = Vector2(float(scl2.get("x", 1.0)), float(scl2.get("y", 1.0)))


func _generate_blueprint_instance(payload: Dictionary) -> Dictionary:
    var manifest: Dictionary = payload.get("manifest", {})
    var instances: Array = manifest.get("instances", [])
    if instances.is_empty():
        return {"error": "Instance manifest contains no blueprint instances"}
    var root_record: Dictionary = instances[0]
    var root_params: Dictionary = root_record.get("parameters", {})
    var dimension := str(root_params.get("dimension", root_record.get("dimension", root_record.get("metadata", {}).get("dimension", "2d"))))
    if dimension not in ["2d", "3d"]:
        dimension = "2d"
    var scene_name := _safe_name(str(payload.get("scene_name", manifest.get("instance_id", "BlueprintInstance"))))
    var directory := "res://scenes/generated_instances"
    DirAccess.make_dir_recursive_absolute(ProjectSettings.globalize_path(directory))
    var output_path := directory.path_join(scene_name + ".tscn")
    if ResourceLoader.exists(output_path):
        return {"error": "Scene already exists; refusing to overwrite: " + output_path}

    var node_by_id: Dictionary = {}
    var root: Node = null
    for record_variant in instances:
        if not record_variant is Dictionary:
            continue
        var record: Dictionary = record_variant
        var iid := str(record.get("instance_id", ""))
        var blueprint_id := str(record.get("blueprint_id", "Blueprint"))
        var scene_path := str(record.get("scene_path", ""))
        var prefab: Dictionary = record.get("prefab", {})
        if scene_path.is_empty() and prefab.get("kind", "") == "resource":
            scene_path = str(prefab.get("path", ""))
        var node := _instantiate_registered_scene(scene_path, dimension, blueprint_id)
        if node == null:
            if root != null:
                root.free()
            return {"error": "Could not instantiate blueprint scene for " + blueprint_id + " from " + scene_path}
        node.name = _safe_name(iid.get_file() if iid.contains("/") else iid)
        node.set_meta("game_blueprint_id", blueprint_id)
        node.set_meta("game_blueprint_version", int(record.get("blueprint_version", 1)))
        node.set_meta("game_instance_id", iid)
        node.set_meta("game_parameters", record.get("parameters", {}))
        _apply_instance_transform(node, record.get("transform", {}), dimension)

        var parent_id := str(record.get("parent_instance_id", ""))
        if parent_id.is_empty():
            if root != null:
                node.free()
                root.free()
                return {"error": "Manifest contains multiple root blueprint instances"}
            root = node
        else:
            if not node_by_id.has(parent_id):
                node.free()
                if root != null:
                    root.free()
                return {"error": "Parent instance not found before child: " + parent_id}
            (node_by_id[parent_id] as Node).add_child(node)
        node_by_id[iid] = node

        # Registered scene components become child nodes; non-scene references remain as metadata.
        var component_records: Array = []
        for component_variant in record.get("components", []):
            if not component_variant is Dictionary:
                continue
            var component: Dictionary = component_variant
            var resolved: Dictionary = component.get("resolved", {})
            if resolved.get("kind", "") == "resource" and str(resolved.get("source_kind", "")) == "scene":
                var component_node := _instantiate_registered_scene(str(resolved.get("path", "")), dimension, str(resolved.get("resource_id", "Component")))
                if component_node == null:
                    if root != null:
                        root.free()
                    return {"error": "Could not load scene component: " + str(resolved.get("resource_id", ""))}
                node.add_child(component_node)
            elif resolved.get("kind", "") == "selection":
                for selected_variant in resolved.get("selected", []):
                    if not selected_variant is Dictionary:
                        continue
                    var selected: Dictionary = selected_variant
                    if str(selected.get("source_kind", "")) == "scene" and not str(selected.get("path", "")).is_empty():
                        var selected_node := _instantiate_registered_scene(str(selected.get("path", "")), dimension, str(selected.get("resource_id", "SelectedComponent")))
                        if selected_node == null:
                            if root != null:
                                root.free()
                            return {"error": "Could not load selected scene component: " + str(selected.get("resource_id", ""))}
                        node.add_child(selected_node)
                    else:
                        component_records.append(selected)
            else:
                component_records.append(component)
        node.set_meta("game_components", component_records)
        node.set_meta("game_references", record.get("references", []))

    if root == null:
        return {"error": "Manifest has no root instance"}
    root.set_meta("game_instance_manifest", manifest)
    return _save_packed_scene(root, output_path)


func _send(peer: StreamPeerTCP, response: Dictionary) -> void:
    peer.put_data((JSON.stringify(response) + "\n").to_utf8_buffer())
