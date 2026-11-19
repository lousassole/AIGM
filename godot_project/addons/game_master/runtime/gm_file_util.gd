extends RefCounted
class_name GMFileUtil
## Small, thread-safe file helpers shared by the profile and checkpoint managers.

static func valid_id(value: String) -> bool:
    ## Lowercase letters, digits, underscore, hyphen. First character alphanumeric. Max 48 characters.
    if value.is_empty() or value.length() > 48:
        return false
    for i in value.length():
        var c := value.unicode_at(i)
        var is_digit := c >= 48 and c <= 57
        var is_lower := c >= 97 and c <= 122
        if i == 0 and not (is_digit or is_lower):
            return false
        if not (is_digit or is_lower or c == 95 or c == 45):
            return false
    return true

static func sha256_hex(bytes: PackedByteArray) -> String:
    var ctx := HashingContext.new()
    ctx.start(HashingContext.HASH_SHA256)
    ctx.update(bytes)
    return ctx.finish().hex_encode()

static func write_atomic(path: String, bytes: PackedByteArray) -> Error:
    ## Writes a temporary file, then renames it over the destination.
    var dir_err := DirAccess.make_dir_recursive_absolute(path.get_base_dir())
    if dir_err != OK:
        return dir_err
    var tmp := path + ".tmp"
    var file := FileAccess.open(tmp, FileAccess.WRITE)
    if file == null:
        return FileAccess.get_open_error()
    file.store_buffer(bytes)
    var write_err := file.get_error()
    file.close()
    if write_err != OK:
        DirAccess.remove_absolute(tmp)
        return write_err
    var rename_err := DirAccess.rename_absolute(tmp, path)
    if rename_err != OK and FileAccess.file_exists(path):
        DirAccess.remove_absolute(path)
        rename_err = DirAccess.rename_absolute(tmp, path)
    return rename_err

static func read_json(path: String) -> Variant:
    if not FileAccess.file_exists(path):
        return null
    return JSON.parse_string(FileAccess.get_file_as_string(path))

static func remove_dir_recursive(path: String) -> Error:
    var dir = DirAccess.open(path)
    if dir == null:
        return DirAccess.get_open_error()
    dir.list_dir_begin()
    var file_name = dir.get_next()
    while file_name != "":
        if file_name != "." and file_name != "..":
            var full_path = path + "/" + file_name
            if dir.current_is_dir():
                remove_dir_recursive(full_path)
            else:
                DirAccess.remove_absolute(full_path)
        file_name = dir.get_next()
    return DirAccess.remove_absolute(path)

static func set_node_meta(node: Node, key: String, value: Variant) -> void:
    node.set_meta(StringName(key), value)

static func make_dir(path: String) -> Error:
    return DirAccess.make_dir_recursive_absolute(path)

static func remove(path: String) -> Error:
    return DirAccess.remove_absolute(path)

static func exists(path: String) -> bool:
    return DirAccess.dir_exists_absolute(path)

static func copy(from: String, to: String) -> Error:
    return DirAccess.copy_absolute(from, to)

static func rename(from: String, to: String) -> Error:
    return DirAccess.rename_absolute(from, to)

static func open(path: String) -> DirAccess:
    return DirAccess.open(path)

static func resource_exists(path: String) -> bool:
    return ResourceLoader.exists(path)
