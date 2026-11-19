extends Node
class_name GMWorldManager

signal entity_spawned(save_id: String, entity: Node)
signal entity_despawned(save_id: String)
signal world_restored(spawned_count: int, removed_count: int)
signal world_restore_warning(message: String)

var spawned_entities: Dictionary = {}
var destroyed_ids: Dictionary = {}
var _index: Dictionary = {}
var _index_scene: Node = null

func spawn_entity(scene_path: String, parent: Node = null, save_id: String = "", entity_definition: Dictionary = {}, blueprint_context: Dictionary = {}, references: Dictionary = {}) -> Node:
    if scene_path.is_empty() or not GMFileUtil.resource_exists(scene_path):
        push_error("GMWorldManager: scene does not exist: %s" % scene_path)
        return null
    var packed := load(scene_path) as PackedScene
    if packed == null:
        push_error("GMWorldManager: resource is not a PackedScene: %s" % scene_path)
        return null
    var instance := packed.instantiate()
    if instance == null:
        return null
    var target_parent := parent if parent != null else get_tree().current_scene
    if target_parent == null:
        instance.free()
        push_error("GMWorldManager: no parent or current scene")
        return null
    var stable_id := save_id.strip_edges()
    if stable_id.is_empty():
        stable_id = "gm_%s_%s" % [str(Time.get_ticks_usec()), str(randi())]
    if _find_persistent(stable_id) != null:
        instance.free()
        push_error("GMWorldManager: duplicate persistent ID: %s" % stable_id)
        return null
    instance.set_meta("gm_save_id", stable_id)
    instance.set_meta("gm_scene_path", scene_path)
    instance.set_meta("gm_spawned_runtime", true)
    instance.set_meta("gm_entity_definition", entity_definition.duplicate(true))
    instance.set_meta("gm_blueprint_context", blueprint_context.duplicate(true))
    instance.set_meta("gm_entity_refs", references.duplicate(true))
    instance.add_to_group("gm_persistent")
    target_parent.add_child(instance)
    if not entity_definition.is_empty():
        var runtime := instance.get_node_or_null("RuntimeComponents") as GMEntityRuntime
        if runtime != null:
            var errors := runtime.configure_from_entity(entity_definition)
            for error in errors:
                world_restore_warning.emit("%s: %s" % [stable_id, error])
    spawned_entities[stable_id] = instance
    destroyed_ids.erase(stable_id)
    entity_spawned.emit(stable_id, instance)
    return instance

func despawn_entity(entity_or_id: Variant) -> bool:
    var entity: Node
    var stable_id := ""
    if entity_or_id is Node:
        entity = entity_or_id as Node
        stable_id = str(entity.get_meta("gm_save_id", ""))
    else:
        stable_id = str(entity_or_id)
        entity = _find_persistent(stable_id)
    if stable_id.is_empty() or entity == null or not is_instance_valid(entity):
        return false
    destroyed_ids[stable_id] = true
    spawned_entities.erase(stable_id)
    entity_despawned.emit(stable_id)
    entity.queue_free()
    return true

## Take a live entity out of the world without destroying it (region streaming). The same id may spawn again.
func release_entity(entity: Node) -> bool:
    if entity == null or not is_instance_valid(entity):
        return false
    var stable_id := str(entity.get_meta("gm_save_id", ""))
    spawned_entities.erase(stable_id)
    _index.erase(stable_id)
    _remove_node_now(entity)
    return true

func restore_dynamic_entities(records: Array, scene_root: Node, saved_destroyed_ids: Array = []) -> Dictionary:
    var destroyed: Dictionary = {}
    for destroyed_id in saved_destroyed_ids:
        destroyed[str(destroyed_id)] = true
    var removed := 0
    var all_persistent: Array[Node] = []
    _collect_nodes(scene_root, all_persistent)
    for existing in all_persistent:
        var existing_id := str(existing.get_meta("gm_save_id", ""))
        if destroyed.has(existing_id):
            _remove_node_now(existing)
            spawned_entities.erase(existing_id)
            removed += 1
    var wanted: Dictionary = {}
    for record in records:
        if record is Dictionary and bool(record.get("runtime_spawned", false)):
            var record_id := str(record.get("id", ""))
            if not destroyed.has(record_id):
                wanted[record_id] = record
    var current: Array[Node] = []
    _collect_runtime_spawned(scene_root, current)
    for entity in current:
        var id := str(entity.get_meta("gm_save_id", ""))
        if not wanted.has(id):
            _remove_node_now(entity)
            spawned_entities.erase(id)
            removed += 1
    var spawned := 0
    for id in wanted:
        var record: Dictionary = wanted[id]
        var scene_path := str(record.get("scene_path", ""))
        var existing := _find_persistent(id)
        if existing != null:
            if bool(existing.get_meta("gm_spawned_runtime", false)) and str(existing.get_meta("gm_scene_path", "")) != scene_path:
                _remove_node_now(existing)
                spawned_entities.erase(id)
            else:
                continue
        if scene_path.is_empty():
            world_restore_warning.emit("Cannot reconstruct %s: saved scene_path is missing" % id)
            continue
        var parent_path := str(record.get("parent_path", "."))
        var parent := scene_root.get_node_or_null(NodePath(parent_path))
        if parent == null:
            parent = scene_root
            world_restore_warning.emit("Parent %s for %s was missing; restored under scene root" % [parent_path, id])
        var saved_definition: Dictionary = record.get("entity_definition", {})
        var saved_blueprint: Dictionary = record.get("blueprint_context", {})
        var saved_references: Dictionary = record.get("references", {})
        var entity := spawn_entity(scene_path, parent, id, saved_definition, saved_blueprint, saved_references)
        if entity != null:
            spawned += 1
    destroyed_ids = destroyed.duplicate(true)
    _validate_entity_references(scene_root)
    world_restored.emit(spawned, removed)
    return {"spawned": spawned, "removed": removed}

func _remove_node_now(node: Node) -> void:
    var parent := node.get_parent()
    if parent != null:
        parent.remove_child(node)
    node.free()

func _collect_runtime_spawned(node: Node, output: Array[Node]) -> void:
    if bool(node.get_meta("gm_spawned_runtime", false)):
        output.append(node)
    for child in node.get_children():
        _collect_runtime_spawned(child, output)

func _find_persistent(save_id: String) -> Node:
    ## O(1): runtime-spawned entities come from spawned_entities, scene-authored ones from a
    ## per-scene index built once. Nodes added to the scene by other means after the index was
    ## built are found only after refresh_index().
    var spawned: Variant = spawned_entities.get(save_id)
    if spawned != null and is_instance_valid(spawned) and (spawned as Node).is_inside_tree():
        return spawned
    var root := get_tree().current_scene
    if root == null:
        return null
    if _index_scene != root:
        refresh_index()
    var indexed: Variant = _index.get(save_id)
    if indexed != null and is_instance_valid(indexed) and (indexed as Node).is_inside_tree():
        return indexed
    return null

func refresh_index() -> void:
    _index.clear()
    _index_scene = get_tree().current_scene
    if _index_scene != null:
        _index_nodes(_index_scene)

func _index_nodes(node: Node) -> void:
    var id := str(node.get_meta("gm_save_id", ""))
    if not id.is_empty():
        _index[id] = node
    for child in node.get_children():
        _index_nodes(child)

func _validate_entity_references(root: Node) -> void:
    var nodes: Array[Node] = []
    _collect_nodes(root, nodes)
    var known: Dictionary = {}
    for node in nodes:
        var id := str(node.get_meta("gm_save_id", ""))
        if not id.is_empty():
            known[id] = true
    for node in nodes:
        var refs: Dictionary = node.get_meta("gm_entity_refs", {})
        for key in refs:
            var target_id := str(refs[key])
            if not known.has(target_id):
                world_restore_warning.emit("Entity %s has unresolved reference '%s' -> %s" % [str(node.get_meta("gm_save_id", "")), str(key), target_id])

func _collect_nodes(node: Node, output: Array[Node]) -> void:
    if node.is_in_group("gm_persistent"):
        output.append(node)
    for child in node.get_children():
        _collect_nodes(child, output)
