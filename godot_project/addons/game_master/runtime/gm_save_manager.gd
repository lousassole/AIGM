extends Node
class_name GMSaveManager

signal save_completed(path: String)
signal load_completed(path: String)
signal save_failed(reason: String)
signal load_failed(reason: String)

const SAVE_DIR := "user://saves"
const FORMAT_VERSION := 2

## Runtime systems outside entities (for example GM control of NPCs) save through extras.
## Extras ride only in slot saves; checkpoints use their own providers.
var _extras: Dictionary = {}  # name -> {capture: Callable, restore: Callable}

func register_extra(extra_name: String, capture: Callable, restore: Callable) -> void:
    _extras[extra_name] = {"capture": capture, "restore": restore}

func save_game(slot: String = "quick") -> bool:
    var state := capture_world_state()
    if state.is_empty():
        save_failed.emit("There is no current scene to save")
        return false
    var payload := {"format_version": FORMAT_VERSION, "saved_at": Time.get_datetime_string_from_system(true), "scene": state.scene, "entities": state.entities, "destroyed_ids": state.destroyed_ids, "extras": {}}
    for extra_name in _extras:
        if (_extras[extra_name].capture as Callable).is_valid():
            payload.extras[extra_name] = (_extras[extra_name].capture as Callable).call()
    var absolute_dir := ProjectSettings.globalize_path(SAVE_DIR)
    var dir := DirAccess.make_dir_recursive_absolute(absolute_dir)
    if dir != OK:
        save_failed.emit("Could not create save directory: %s" % dir)
        return false
    var path := _slot_path(slot)
    var file := FileAccess.open(path, FileAccess.WRITE)
    if file == null:
        save_failed.emit("Could not open save file: %s" % FileAccess.get_open_error())
        return false
    file.store_string(JSON.stringify(payload, "  "))
    file.close()
    save_completed.emit(path)
    return true

func load_game(slot: String = "quick") -> bool:
    var path := _slot_path(slot)
    if not FileAccess.file_exists(path):
        load_failed.emit("Save slot does not exist: %s" % slot)
        return false
    var file := FileAccess.open(path, FileAccess.READ)
    if file == null:
        load_failed.emit("Could not read save file")
        return false
    var parsed := JSON.new()
    var error := parsed.parse(file.get_as_text())
    file.close()
    if error != OK or not parsed.data is Dictionary:
        load_failed.emit("Save file is not valid JSON")
        return false
    var data: Dictionary = parsed.data
    var source_version := int(data.get("format_version", -1))
    if source_version < 1 or source_version > FORMAT_VERSION:
        load_failed.emit("Unsupported save format version: %s" % source_version)
        return false
    data = _migrate_save(data, source_version)
    if not apply_world_state(data):
        load_failed.emit("There is no current scene to restore into")
        return false
    var extras: Dictionary = data.get("extras", {}) if data.get("extras", {}) is Dictionary else {}
    for extra_name in _extras:
        if extras.has(extra_name) and extras[extra_name] is Dictionary and (_extras[extra_name].restore as Callable).is_valid():
            (_extras[extra_name].restore as Callable).call(extras[extra_name])
    load_completed.emit(path)
    return true

func _collect_nodes(node: Node, records: Array[Dictionary]) -> void:
    if node.is_in_group("gm_persistent"):
        var save_id := str(node.get_meta("gm_save_id", ""))
        var world := get_node_or_null("/root/GMWorld") as GMWorldManager
        if world != null and world.destroyed_ids.has(save_id):
            pass
        elif save_id.is_empty():
            push_warning("Persistent node %s has no gm_save_id and was skipped" % node.get_path())
        else:
            records.append(_capture_node(node, save_id))
    for child in node.get_children():
        _collect_nodes(child, records)

func _index_nodes(node: Node, output: Dictionary) -> void:
    if node.is_in_group("gm_persistent"):
        var save_id := str(node.get_meta("gm_save_id", ""))
        if not save_id.is_empty():
            output[save_id] = node
    for child in node.get_children():
        _index_nodes(child, output)

func capture_world_state() -> Dictionary:
    ## Plain-data snapshot of persistent entities. Returns {} when there is no current scene.
    ## Uses the engine's native group query instead of walking the tree in script.
    var scene := get_tree().current_scene
    if scene == null:
        return {}
    var world := get_node_or_null("/root/GMWorld") as GMWorldManager
    var records: Array[Dictionary] = []
    for node in get_tree().get_nodes_in_group("gm_persistent"):
        if node != scene and not scene.is_ancestor_of(node):
            continue
        var save_id := str(node.get_meta("gm_save_id", ""))
        if world != null and world.destroyed_ids.has(save_id):
            continue
        if save_id.is_empty():
            push_warning("Persistent node %s has no gm_save_id and was skipped" % node.get_path())
            continue
        records.append(_capture_node(node, save_id))
    return {"scene": scene.scene_file_path, "entities": records, "destroyed_ids": _destroyed_ids()}

func capture_world_delta(previous: Dictionary) -> Dictionary:
    ## Captures only entities whose signature differs from `previous` (id -> signature).
    ## Returns {scene, changed: {id: record}, removed: [ids], destroyed_ids, sigs: {id: signature}},
    ## or {} when there is no scene or a persistent ID is duplicated. With an empty `previous`
    ## every entity is changed, which makes this a full capture that also yields baseline signatures.
    var scene := get_tree().current_scene
    if scene == null:
        return {}
    var world := get_node_or_null("/root/GMWorld") as GMWorldManager
    var changed := {}
    var sigs := {}
    for node in get_tree().get_nodes_in_group("gm_persistent"):
        if node != scene and not scene.is_ancestor_of(node):
            continue
        var save_id := str(node.get_meta("gm_save_id", ""))
        if world != null and world.destroyed_ids.has(save_id):
            continue
        if save_id.is_empty():
            push_warning("Persistent node %s has no gm_save_id and was skipped" % node.get_path())
            continue
        if sigs.has(save_id):
            push_error("Checkpoint aborted: duplicate persistent ID '%s'" % save_id)
            return {}
        var sig := _signature(node)
        sigs[save_id] = sig
        if previous.get(save_id) != sig:
            changed[save_id] = _capture_node(node, save_id)
    var removed: Array = []
    for id in previous:
        if not sigs.has(id):
            removed.append(id)
    removed.sort()
    var destroyed := _destroyed_ids()
    destroyed.sort()
    return {"scene": scene.scene_file_path, "changed": changed, "removed": removed, "destroyed_ids": destroyed, "sigs": sigs}

func _signature(node: Node) -> Array:
    ## Everything _capture_node reads that can change after spawn. Component state is covered
    ## by gm_rev, which GMRuntimeComponent.mark_changed() bumps. gm_item is a plain dictionary
    ## that game code may edit directly, so it is hashed.
    var parent := node.get_parent()
    var parent_id := parent.get_instance_id() if parent != null else 0
    var item_hash := hash(node.get_meta("gm_item")) if node.has_meta("gm_item") else 0
    var rev := int(node.get_meta("gm_rev", 0))
    if node is Node2D:
        var n := node as Node2D
        return [n.position, n.rotation, n.scale, parent_id, item_hash, rev]
    if node is Node3D:
        var n3 := node as Node3D
        return [n3.position, n3.rotation, n3.scale, parent_id, item_hash, rev]
    return [parent_id, item_hash, rev]

func apply_world_state(data: Dictionary) -> bool:
    ## Applies a snapshot from capture_world_state. Returns false when there is no current scene.
    var scene := get_tree().current_scene
    if scene == null:
        return false
    var world := get_node_or_null("/root/GMWorld") as GMWorldManager
    if world != null:
        world.restore_dynamic_entities(data.get("entities", []), scene, data.get("destroyed_ids", []))
    var by_id: Dictionary = {}
    _index_nodes(scene, by_id)
    for record in data.get("entities", []):
        if not record is Dictionary:
            continue
        var node: Node = by_id.get(str(record.get("id", "")))
        if is_instance_valid(node):
            _restore_node(node, record)
    if world != null:
        world.destroyed_ids.clear()
        for destroyed_id in data.get("destroyed_ids", []):
            world.destroyed_ids[str(destroyed_id)] = true
    # The world no longer matches any checkpoint chain's baseline.
    var checkpoints := get_node_or_null("/root/GMCheckpoints")
    if checkpoints != null:
        checkpoints.invalidate_chains()
    return true

## One entity as a plain-data record (detached copy), the same shape a save holds.
func capture_entity(node: Node) -> Dictionary:
    return _capture_node(node, str(node.get_meta("gm_save_id", ""))).duplicate(true)

## Put a record's transform and component state back onto a live entity.
func restore_entity(node: Node, record: Dictionary) -> void:
    _restore_node(node, record)

func _capture_node(node: Node, save_id: String) -> Dictionary:
    ## The definition, blueprint context, and references are shared, not copied. They are set once
    ## at spawn and never mutated, so a worker thread can read them safely.
    var record := {"id": save_id, "components": {}, "runtime_spawned": bool(node.get_meta("gm_spawned_runtime", false)), "scene_path": str(node.get_meta("gm_scene_path", "")), "entity_definition": node.get_meta("gm_entity_definition", {}), "blueprint_context": node.get_meta("gm_blueprint_context", {}), "references": node.get_meta("gm_entity_refs", {}), "custom_data": {}}
    if node.has_meta("gm_item"):
        record["custom_data"]["gm_item"] = node.get_meta("gm_item").duplicate(true)
    var scene_root := get_tree().current_scene
    record["parent_path"] = str(scene_root.get_path_to(node.get_parent())) if scene_root != null and node.get_parent() != null and node != scene_root else "."
    if node is Node2D:
        var n := node as Node2D
        record["transform_2d"] = {"position": [n.position.x, n.position.y], "rotation": n.rotation, "scale": [n.scale.x, n.scale.y]}
    elif node is Node3D:
        var n3 := node as Node3D
        record["transform_3d"] = {"position": [n3.position.x, n3.position.y, n3.position.z], "rotation": [n3.rotation.x, n3.rotation.y, n3.rotation.z], "scale": [n3.scale.x, n3.scale.y, n3.scale.z]}
    for child in node.get_children():
        if child is GMEntityRuntime:
            var runtime := child as GMEntityRuntime
            for component_id in runtime.components:
                var component: GMRuntimeComponent = runtime.components[component_id]
                record.components[component_id] = {"type": str(component.get_meta("component_type", "")), "state": component.capture_state()}
    return record

func _restore_node(node: Node, record: Dictionary) -> void:
    var custom_data: Dictionary = record.get("custom_data", {})
    for key in custom_data:
        node.set_meta(str(key), custom_data[key].duplicate(true) if custom_data[key] is Dictionary or custom_data[key] is Array else custom_data[key])
    if node is Node2D and record.has("transform_2d"):
        var t: Dictionary = record.transform_2d
        var n := node as Node2D
        var pos: Array = t.get("position", [n.position.x, n.position.y])
        var scl: Array = t.get("scale", [n.scale.x, n.scale.y])
        n.position = Vector2(float(pos[0]), float(pos[1]))
        n.rotation = float(t.get("rotation", n.rotation))
        n.scale = Vector2(float(scl[0]), float(scl[1]))
    elif node is Node3D and record.has("transform_3d"):
        var t3: Dictionary = record.transform_3d
        var n3 := node as Node3D
        var pos3: Array = t3.get("position", [n3.position.x, n3.position.y, n3.position.z])
        var rot3: Array = t3.get("rotation", [n3.rotation.x, n3.rotation.y, n3.rotation.z])
        var scl3: Array = t3.get("scale", [n3.scale.x, n3.scale.y, n3.scale.z])
        n3.position = Vector3(float(pos3[0]), float(pos3[1]), float(pos3[2]))
        n3.rotation = Vector3(float(rot3[0]), float(rot3[1]), float(rot3[2]))
        n3.scale = Vector3(float(scl3[0]), float(scl3[1]), float(scl3[2]))
    var components: Dictionary = record.get("components", {})
    for child in node.get_children():
        if child is GMEntityRuntime:
            var runtime := child as GMEntityRuntime
            for component_id in components:
                if runtime.components.has(component_id):
                    var saved: Dictionary = components[component_id]
                    var component: GMRuntimeComponent = runtime.components[component_id]
                    if str(saved.get("type", "")) == str(component.get_meta("component_type", "")):
                        component.restore_state(saved.get("state", {}))

func _migrate_save(source: Dictionary, source_version: int) -> Dictionary:
    var migrated := source.duplicate(true)
    if source_version < 2:
        migrated["destroyed_ids"] = []
        for record in migrated.get("entities", []):
            if record is Dictionary:
                record["runtime_spawned"] = false
                record["scene_path"] = str(record.get("scene_path", ""))
                record["parent_path"] = str(record.get("parent_path", "."))
                record["entity_definition"] = record.get("entity_definition", {})
                record["blueprint_context"] = record.get("blueprint_context", {})
                record["references"] = record.get("references", {})
        migrated["format_version"] = 2
    return migrated

func _destroyed_ids() -> Array:
    var world := get_node_or_null("/root/GMWorld") as GMWorldManager
    return world.destroyed_ids.keys() if world != null else []

func _slot_path(slot: String) -> String:
    var safe := slot.strip_edges().validate_filename()
    if safe.is_empty():
        safe = "quick"
    return "%s/%s.json" % [SAVE_DIR, safe]
