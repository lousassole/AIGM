extends Node
class_name GMCheckpointManager
## Fast, low-impact, verified snapshots of game state, stored per character profile.
##
## Main thread: one capture pass at a frame boundary. Every provider returns plain data
## detached from live state, so nothing is copied twice.
## Worker thread: canonicalise, hash, compress, write atomically.
## Restore: verify checksum and state hash, validate every provider, then apply.

signal checkpoint_completed(info: Dictionary)
signal checkpoint_skipped(info: Dictionary)
signal checkpoint_failed(reason: String)
signal checkpoint_restored(info: Dictionary)
signal restore_failed(reason: String)

const FORMAT_VERSION := 1
const RESTORE_LOCK := ".restore.lock"
const RESTORE_EPOCH := ".restore.epoch"
const RACY_SECONDS := 2
const SOURCE_PRIORITY := {"timer": 0, "pc": 1, "gm": 2}

var max_unpinned := 0      # checkpoints.max_unpinned, set at start
var autosave_interval_sec := 0.0:
    set(value):
        autosave_interval_sec = maxf(0.0, value)
        _configure_timer()
## Most recent timings (microseconds) and sizes (bytes).
var stats := {"capture_usec": 0, "worker_usec": 0, "raw_bytes": 0, "stored_bytes": 0, "restore_usec": 0}

## Timer checkpoints store only what changed since the previous checkpoint of the same slot.
## Player and GM checkpoints are always full. A full checkpoint starts every chain.
var delta_enabled := true
var delta_sources: Array = ["timer"]
## Longest chain of deltas after a full checkpoint.
var delta_max_chain := 0   # checkpoints.delta_max_chain, set at start
## Development check: capture every delta a second way and fail on any difference.
var verify_deltas := false

## Directories of JSON files that Python agents and Director memory write. Checkpoints
## snapshot them, so memories roll back with the world. Exported builds cannot write to res://,
## so they default to user://content/..., which matches a server root set to the user data directory.
var file_dirs: Array = default_file_dirs(OS.has_feature("editor"))

var _file_sigs: Dictionary = {}  # key -> {dir: {rel: signature}}
var _chains: Dictionary = {}    # "profile|slot" -> {last_id, length, composed}
var _epoch := 0
var _providers: Dictionary = {}
var _provider_order: Array[String] = []
var _busy := false
var _pending: Dictionary = {}
var _timer: Timer

static func _max_raw() -> int:
    return GMTuning.integer("checkpoints.max_raw_mb") * 1024 * 1024

func _ready() -> void:
    max_unpinned = GMTuning.integer("checkpoints.max_unpinned")
    delta_max_chain = GMTuning.integer("checkpoints.delta_max_chain")
    register_provider("entities", _capture_entities, _restore_entities, _validate_entities, {
        "capture": _delta_capture_entities, "apply": _apply_entities_delta,
        "commit": _delta_commit_entities, "reset": _delta_reset_entities})
    register_provider("director", _capture_director, _restore_director, _validate_director)
    register_provider("files", _capture_files, _restore_files, _validate_files, {
        "capture": _delta_capture_files, "apply": _apply_files_delta,
        "commit": _delta_commit_files, "reset": _delta_reset_files})
    _timer = Timer.new()
    _timer.one_shot = false
    _timer.timeout.connect(func() -> void: request_checkpoint("timer"))
    add_child(_timer)
    _configure_timer()

# ------------------------------------------------------------------ providers

func register_provider(id: String, capture: Callable, restore: Callable, validate: Callable = Callable(), delta: Dictionary = {}) -> void:
    ## capture() -> Dictionary of plain data detached from live state. Empty means failure.
    ## restore(Dictionary) -> bool. validate(Dictionary) -> bool is optional and runs for
    ## every provider before any restore begins.
    ## delta is optional and makes the provider incremental. It holds four Callables:
    ##   capture(key: String, want_delta: bool) -> {payload, token, is_delta}, or {} on failure.
    ##     When is_delta is false the payload is the same full form that capture() returns.
    ##   apply(base: Dictionary, payload: Dictionary) -> Dictionary: full state. Pure, runs on a worker thread.
    ##   commit(key: String, token: Variant): the checkpoint was written; token is the new baseline.
    ##   reset(key: String): drop the baseline for the key, or for all keys when key is "".
    if not _providers.has(id):
        _provider_order.append(id)
    _providers[id] = {"capture": capture, "restore": restore, "validate": validate, "delta": delta}

func unregister_provider(id: String) -> void:
    _providers.erase(id)
    _provider_order.erase(id)

func invalidate_chains() -> void:
    ## The world no longer matches any recorded baseline. The next checkpoint of every slot is full.
    _epoch += 1
    _chains.clear()
    for id in _provider_order:
        var delta: Dictionary = _providers[id].delta
        if not delta.is_empty():
            delta.reset.call("")

func is_busy() -> bool:
    return _busy

# ------------------------------------------------------------------- requests

func request_checkpoint(source: String = "gm", label: String = "", pinned: bool = false, slot: String = "", profile_id: String = "") -> bool:
    ## Sources: pc, gm, timer. Pinned checkpoints are never pruned. Requests that arrive
    ## during a capture coalesce into one follow-up per profile and slot.
    if not SOURCE_PRIORITY.has(source):
        checkpoint_failed.emit("Unknown checkpoint source: %s" % source)
        return false
    var pid := _resolve_profile(profile_id)
    if pid.is_empty():
        checkpoint_failed.emit("No active profile")
        return false
    var use_slot := slot if not slot.is_empty() else ("auto" if source == "timer" else "manual")
    if not GMFileUtil.valid_id(use_slot):
        checkpoint_failed.emit("Invalid slot: %s" % use_slot)
        return false
    var request := {"source": source, "label": label, "pinned": pinned, "slot": use_slot, "profile_id": pid}
    if _busy:
        var key := "%s|%s" % [pid, use_slot]
        _pending[key] = _merge_requests(_pending[key], request) if _pending.has(key) else request
        return true
    _busy = true
    _begin.call_deferred(request)
    return true

func compute_state_hash() -> String:
    ## Synchronous capture and canonical hash, for tests and diagnostics.
    var data := {}
    for id in _provider_order:
        var captured: Variant = _providers[id].capture.call()
        if not captured is Dictionary or captured.is_empty():
            return ""
        data[id] = captured
    var errors: Array = []
    var canonical: Variant = _canonicalize(data, errors, "")
    if not errors.is_empty():
        push_warning("compute_state_hash: %s" % "; ".join(errors))
        return ""
    return _state_hash(canonical)

## Hash of canonical state. Hashing uses Godot's default float precision: data is stored at full precision,
## but parsing a 17-digit float back can change its last digits, which would break the hash.
static func _state_hash(canonical: Variant) -> String:
    return GMFileUtil.sha256_hex(JSON.stringify(canonical, "", true, false).to_utf8_buffer())

# --------------------------------------------------------------------- queries

func list_checkpoints(profile_id: String = "", slot: String = "") -> Array[Dictionary]:
    var out: Array[Dictionary] = []
    var pid := _resolve_profile(profile_id)
    if pid.is_empty():
        return out
    for entry in _read_index(pid).checkpoints:
        if slot.is_empty() or entry.slot == slot:
            out.append((entry as Dictionary).duplicate(true))
    return out

func latest(slot: String = "", profile_id: String = "") -> Dictionary:
    var all := list_checkpoints(profile_id, slot)
    return all[all.size() - 1] if not all.is_empty() else {}

func set_pinned(checkpoint_id: String, pinned: bool, profile_id: String = "") -> bool:
    var pid := _resolve_profile(profile_id)
    if pid.is_empty():
        return false
    var index := _read_index(pid)
    for entry in index.checkpoints:
        if entry.id == checkpoint_id:
            entry["pinned"] = pinned
            return _write_index(pid, index)
    return false

func delete_checkpoint(checkpoint_id: String, confirm: bool = false, profile_id: String = "") -> bool:
    ## Refuses to delete a checkpoint that a later delta needs.
    if not confirm:
        return false
    var pid := _resolve_profile(profile_id)
    if pid.is_empty():
        return false
    var index := _read_index(pid)
    for entry in index.checkpoints:
        if str(entry.get("base", "")) == checkpoint_id:
            return false
    for i in index.checkpoints.size():
        if index.checkpoints[i].id == checkpoint_id:
            var slot := str(index.checkpoints[i].slot)
            DirAccess.remove_absolute(_checkpoint_path(pid, slot, checkpoint_id))
            index.checkpoints.remove_at(i)
            _drop_chain("%s|%s" % [pid, slot])
            return _write_index(pid, index)
    return false

func _drop_chain(key: String) -> void:
    _chains.erase(key)
    for id in _provider_order:
        var delta: Dictionary = _providers[id].delta
        if not delta.is_empty():
            delta.reset.call(key)

# --------------------------------------------------------------------- restore

func restore_checkpoint(checkpoint_id: String, profile_id: String = "") -> bool:
    ## Verifies everything and validates every provider before changing the world.
    ## A delta checkpoint restores through its whole chain, and every file is verified.
    if _busy:
        restore_failed.emit("A checkpoint is in progress")
        return false
    var started := Time.get_ticks_usec()
    var pid := _resolve_profile(profile_id)
    if pid.is_empty():
        restore_failed.emit("No active profile")
        return false
    var index := _read_index(pid)
    var entry := {}
    for candidate in index.checkpoints:
        if candidate.id == checkpoint_id:
            entry = candidate
    if entry.is_empty():
        restore_failed.emit("Unknown checkpoint: %s" % checkpoint_id)
        return false
    var chain: Array = []
    var cursor: Dictionary = entry
    while str(cursor.get("kind", "full")) == "delta":
        chain.push_front(cursor)
        var base_id := str(cursor.get("base", ""))
        var base := {}
        for candidate in index.checkpoints:
            if candidate.id == base_id:
                base = candidate
        if base.is_empty() or chain.size() > 256:
            restore_failed.emit("Checkpoint chain is broken at %s" % base_id)
            return false
        cursor = base
    chain.push_front(cursor)
    var providers: Dictionary = {}
    var header: Dictionary = {}
    for i in chain.size():
        var loaded := _load_checkpoint(pid, chain[i])
        if loaded.has("error"):
            restore_failed.emit(str(loaded.error))
            return false
        header = loaded.header
        if i == 0:
            providers = loaded.providers
            continue
        var delta_ids: Array = header.get("delta_providers", [])
        for id in loaded.providers:
            if delta_ids.has(id):
                if not _providers.has(id) or _providers[id].delta.is_empty() or not providers.get(id) is Dictionary:
                    restore_failed.emit("Checkpoint chain needs delta support for '%s'" % str(id))
                    return false
                providers[id] = _providers[id].delta.apply.call(providers[id], loaded.providers[id])
            else:
                providers[id] = loaded.providers[id]
    var stored_order: Array = header.get("providers", [])
    var composed: Dictionary = {}
    for id in stored_order:
        if not providers.get(str(id)) is Dictionary:
            restore_failed.emit("Checkpoint data for '%s' is invalid" % str(id))
            return false
        composed[str(id)] = providers[str(id)]
    var errors: Array = []
    var canonical: Variant = _canonicalize(composed, errors, "")
    if not errors.is_empty() or _state_hash(canonical) != str(header.get("state_hash", "")):
        restore_failed.emit("Checkpoint contents do not match their state hash")
        return false
    for id in stored_order:
        if not _providers.has(str(id)):
            restore_failed.emit("Checkpoint needs provider '%s', which is not registered" % str(id))
            return false
    for id in stored_order:
        var validate: Callable = _providers[str(id)].validate
        if validate.is_valid() and not bool(validate.call(composed[str(id)])):
            restore_failed.emit("Provider '%s' rejected the checkpoint data; nothing was changed" % str(id))
            return false
    for id in stored_order:
        if not bool(_providers[str(id)].restore.call(composed[str(id)])):
            restore_failed.emit("Provider '%s' failed while restoring; the world may be partially restored" % str(id))
            return false
    var missing: Array[String] = []
    for id in _provider_order:
        if not stored_order.has(id):
            missing.append(id)
    invalidate_chains()
    stats.restore_usec = Time.get_ticks_usec() - started
    checkpoint_restored.emit({"id": checkpoint_id, "slot": entry.slot, "label": entry.label, "kind": str(entry.get("kind", "full")), "chain_length": chain.size(), "providers": stored_order, "not_in_checkpoint": missing, "restore_usec": stats.restore_usec})
    return true

func _load_checkpoint(pid: String, entry: Dictionary) -> Dictionary:
    ## Reads one checkpoint file, verifying checksum, structure, and format.
    var stored := FileAccess.get_file_as_bytes(_checkpoint_path(pid, str(entry.slot), str(entry.id)))
    if stored.is_empty():
        return {"error": "Checkpoint file %s is missing or empty" % str(entry.id)}
    if GMFileUtil.sha256_hex(stored) != str(entry.file_sha256):
        return {"error": "Checkpoint file %s failed its checksum" % str(entry.id)}
    var raw := stored.decompress_dynamic(_max_raw(), FileAccess.COMPRESSION_GZIP)
    if raw.is_empty():
        return {"error": "Checkpoint %s could not be decompressed" % str(entry.id)}
    var doc: Variant = JSON.parse_string(raw.get_string_from_utf8())
    if not doc is Dictionary or not doc.get("header") is Dictionary or not doc.get("providers") is Dictionary:
        return {"error": "Checkpoint %s structure is invalid" % str(entry.id)}
    if int(doc.header.get("format", -1)) != FORMAT_VERSION:
        return {"error": "Unsupported checkpoint format: %s" % str(doc.header.get("format"))}
    if str(doc.header.get("id", "")) != str(entry.id):
        return {"error": "Checkpoint %s header does not match its index entry" % str(entry.id)}
    return {"header": doc.header, "providers": doc.providers}

# ---------------------------------------------------------- capture and worker

func _begin(request: Dictionary) -> void:
    var started := Time.get_ticks_usec()
    var pid: String = request.profile_id
    var key := "%s|%s" % [pid, request.slot]
    var index := _read_index(pid)
    var parent_id := ""
    var skip_hash := ""
    var known_ids := {}
    for entry in index.checkpoints:
        known_ids[str(entry.id)] = true
        if entry.slot == request.slot:
            parent_id = str(entry.id)
            skip_hash = str(entry.state_hash)
    var chain: Dictionary = _chains.get(key, {})
    if not chain.is_empty() and not known_ids.has(str(chain.last_id)):
        _drop_chain(key)
        chain = {}
    var want_delta := delta_enabled and not chain.is_empty() and delta_sources.has(request.source) \
        and not bool(request.pinned) and int(chain.length) < delta_max_chain
    var data := {}
    var order: Array[String] = []
    var delta_ids: Array[String] = []
    var tokens := {}
    var apply_fns := {}
    for id in _provider_order:
        var provider: Dictionary = _providers[id]
        var captured: Variant
        if provider.delta.is_empty():
            captured = provider.capture.call()
        else:
            var result: Dictionary = provider.delta.capture.call(key, want_delta)
            captured = result.get("payload")
            if not result.is_empty():
                tokens[id] = result.token
                apply_fns[id] = provider.delta.apply
                if bool(result.is_delta):
                    delta_ids.append(id)
        if not captured is Dictionary or captured.is_empty():
            _fail_job("Provider '%s' returned no data" % id)
            return
        data[id] = captured
        order.append(id)
    if order.is_empty():
        _fail_job("No providers are registered")
        return
    for id in delta_ids:
        if not (chain.composed as Dictionary).has(id):
            _fail_job("Delta baseline for '%s' is missing" % id)
            return
    if verify_deltas and not delta_ids.is_empty():
        var problem := _verify_delta(chain, data, delta_ids)
        if not problem.is_empty():
            _fail_job(problem)
            return
    stats.capture_usec = Time.get_ticks_usec() - started
    var checkpoint_id := "cp_%06d" % int(index.next_id)
    var job := {
        "data": data, "order": order, "id": checkpoint_id, "parent": parent_id,
        "skip_hash": skip_hash, "request": request, "key": key, "epoch": _epoch,
        "delta_ids": delta_ids, "tokens": tokens, "apply_fns": apply_fns,
        "base": str(chain.last_id) if not delta_ids.is_empty() else "",
        "prev_composed": chain.get("composed", {}),
        "chain_length": int(chain.get("length", 0)) + 1 if not delta_ids.is_empty() else 1,
        "path": _checkpoint_path(pid, str(request.slot), checkpoint_id),
    }
    WorkerThreadPool.add_task(_worker.bind(job), false, "gm_checkpoint")

func _verify_delta(chain: Dictionary, data: Dictionary, delta_ids: Array) -> String:
    for id in delta_ids:
        var errors: Array = []
        var provider: Dictionary = _providers[id]
        var full: Variant = _canonicalize(provider.capture.call(), errors, "")
        var composed: Variant = provider.delta.apply.call(chain.composed[id], _canonicalize(data[id], errors, ""))
        if not errors.is_empty():
            return "Delta verification could not canonicalize '%s'" % id
        if full != composed:
            var differing: Array = []
            _diff_paths(full, composed, id, differing, 0)
            return "Delta verification failed for '%s': a change was not tracked (%s)" % [id, ", ".join(differing.slice(0, 5))]
    return ""

func _diff_paths(a: Variant, b: Variant, path: String, out: Array, depth: int) -> void:
    if a == b or out.size() >= 5:
        return
    if depth < 3 and a is Dictionary and b is Dictionary:
        for key in (a as Dictionary).keys() + (b as Dictionary).keys():
            if (a as Dictionary).get(key) != (b as Dictionary).get(key):
                _diff_paths((a as Dictionary).get(key), (b as Dictionary).get(key), "%s/%s" % [path, str(key)], out, depth + 1)
    elif not out.has(path):
        out.append(path)

func _worker(job: Dictionary) -> void:
    var started := Time.get_ticks_usec()
    var errors: Array = []
    var payloads: Variant = _canonicalize(job.data, errors, "")
    job.erase("data")
    if not errors.is_empty():
        job["error"] = "Snapshot contains unsupported data: %s" % "; ".join(errors)
        _finish.call_deferred(job)
        return
    # The state hash always covers the full composed state, so full and delta checkpoints share one definition.
    var composed: Dictionary = {}
    for id in job.order:
        if (job.delta_ids as Array).has(id):
            composed[id] = (job.apply_fns[id] as Callable).call(job.prev_composed[id], payloads[id])
        else:
            composed[id] = payloads[id]
    var state_json: String = JSON.stringify(composed, "", true, true)
    var state_hash := _state_hash(composed)
    job["state_hash"] = state_hash
    job["composed"] = composed
    var request: Dictionary = job.request
    if request.source == "timer" and job.skip_hash == state_hash:
        job["skipped"] = true
        job["worker_usec"] = Time.get_ticks_usec() - started
        _finish.call_deferred(job)
        return
    var kind := "delta" if not (job.delta_ids as Array).is_empty() else "full"
    var header := {
        "format": FORMAT_VERSION, "id": job.id, "profile_id": request.profile_id, "slot": request.slot,
        "label": request.label, "source": request.source, "pinned": request.pinned,
        "created_unix": int(Time.get_unix_time_from_system()), "parent": job.parent,
        "kind": kind, "base": job.base, "delta_providers": job.delta_ids,
        "providers": job.order, "state_hash": state_hash,
    }
    var providers_json: String = state_json if kind == "full" else JSON.stringify(payloads, "", true, true)
    # "header" sorts before "providers", so concatenation keeps keys sorted without stringifying twice.
    var raw := ('{"header":' + JSON.stringify(header, "", true, true) + ',"providers":' + providers_json + '}').to_utf8_buffer()
    if raw.size() > _max_raw():
        job["error"] = "Snapshot exceeds the %d byte limit" % _max_raw()
        _finish.call_deferred(job)
        return
    var stored := raw.compress(FileAccess.COMPRESSION_GZIP)
    var write_err := GMFileUtil.write_atomic(job.path, stored)
    if write_err != OK:
        job["error"] = "Could not write checkpoint (error %d)" % write_err
        _finish.call_deferred(job)
        return
    job["entry"] = {
        "id": job.id, "slot": request.slot, "label": request.label, "source": request.source,
        "pinned": request.pinned, "created_unix": header.created_unix, "parent": job.parent,
        "kind": kind, "base": job.base, "delta_providers": job.delta_ids,
        "providers": job.order, "state_hash": state_hash, "file_sha256": GMFileUtil.sha256_hex(stored),
        "raw_bytes": raw.size(), "stored_bytes": stored.size(),
    }
    job["worker_usec"] = Time.get_ticks_usec() - started
    _finish.call_deferred(job)

func _finish(job: Dictionary) -> void:
    stats.worker_usec = int(job.get("worker_usec", 0))
    if job.has("error"):
        _fail_job(str(job.error))
        return
    if job.get("skipped", false):
        checkpoint_skipped.emit({"slot": job.request.slot, "state_hash": job.state_hash, "reason": "state unchanged"})
        _end_job()
        return
    var pid: String = job.request.profile_id
    var index := _read_index(pid)
    index.checkpoints.append(job.entry)
    index.next_id = maxi(int(index.next_id), int(str(job.id).substr(3)) + 1)
    _prune(index, pid, str(job.request.slot))
    if not _write_index(pid, index):
        DirAccess.remove_absolute(job.path)
        _fail_job("Could not update the checkpoint index")
        return
    if int(job.epoch) == _epoch:
        # Baselines advance only after the checkpoint is safely written, and only if the world was not
        # replaced (restore or load) while the worker ran.
        _chains[job.key] = {"last_id": job.id, "length": job.chain_length, "composed": job.composed}
        for id in job.tokens:
            if _providers.has(id):
                _providers[id].delta.commit.call(job.key, job.tokens[id])
    stats.raw_bytes = int(job.entry.raw_bytes)
    stats.stored_bytes = int(job.entry.stored_bytes)
    checkpoint_completed.emit((job.entry as Dictionary).duplicate(true))
    _end_job()

func _fail_job(reason: String) -> void:
    checkpoint_failed.emit(reason)
    _end_job()

func _end_job() -> void:
    _busy = false
    if _pending.is_empty():
        return
    var key: String = _pending.keys()[0]
    var next_request: Dictionary = _pending[key]
    _pending.erase(key)
    _busy = true
    _begin.call_deferred(next_request)

func _merge_requests(older: Dictionary, newer: Dictionary) -> Dictionary:
    var merged := newer.duplicate()
    merged.pinned = bool(older.pinned) or bool(newer.pinned)
    if int(SOURCE_PRIORITY[older.source]) > int(SOURCE_PRIORITY[newer.source]):
        merged.source = older.source
    if str(newer.label).is_empty():
        merged.label = older.label
    return merged

func _prune(index: Dictionary, pid: String, slot: String) -> void:
    ## Removes the oldest unpinned checkpoints beyond the limit, except any that a kept delta still needs.
    var unpinned: Array = []
    for entry in index.checkpoints:
        if entry.slot == slot and not bool(entry.pinned):
            unpinned.append(str(entry.id))
    var excess := unpinned.size() - maxi(1, max_unpinned)
    if excess <= 0:
        return
    var doomed: Dictionary = {}
    for i in excess:
        doomed[unpinned[i]] = true
    var by_id: Dictionary = {}
    for entry in index.checkpoints:
        by_id[str(entry.id)] = entry
    for entry in index.checkpoints:
        if doomed.has(str(entry.id)):
            continue
        var base := str(entry.get("base", ""))
        var guard := 0
        while not base.is_empty() and by_id.has(base) and guard < 256:
            doomed.erase(base)
            base = str(by_id[base].get("base", ""))
            guard += 1
    var kept: Array = []
    for entry in index.checkpoints:
        if doomed.has(str(entry.id)):
            DirAccess.remove_absolute(_checkpoint_path(pid, str(entry.slot), str(entry.id)))
        else:
            kept.append(entry)
    index.checkpoints = kept

# ---------------------------------------------------------------- canonical form

static func _canonicalize(value: Variant, errors: Array, hint: String) -> Variant:
    ## Normalises to JSON-safe plain data. Whole floats become ints, so a JSON round trip
    ## (which parses every number as a float) cannot change the hash.
    match typeof(value):
        TYPE_NIL, TYPE_BOOL, TYPE_STRING, TYPE_INT:
            return value
        TYPE_FLOAT:
            var number: float = value
            if is_nan(number) or is_inf(number):
                if errors.size() < 8:
                    errors.append("%s: non-finite number" % hint)
                return 0
            if number == floorf(number) and absf(number) < 9007199254740992.0:
                return int(number)
            return number
        TYPE_STRING_NAME:
            return str(value)
        TYPE_DICTIONARY:
            var out_dict := {}
            for key in value:
                out_dict[str(key)] = _canonicalize(value[key], errors, str(key))
            return out_dict
        TYPE_ARRAY, TYPE_PACKED_STRING_ARRAY, TYPE_PACKED_INT32_ARRAY, TYPE_PACKED_INT64_ARRAY, TYPE_PACKED_FLOAT32_ARRAY, TYPE_PACKED_FLOAT64_ARRAY:
            var out_array: Array = []
            for item in value:
                out_array.append(_canonicalize(item, errors, hint))
            return out_array
        _:
            if errors.size() < 8:
                errors.append("%s: unsupported type %s" % [hint, type_string(typeof(value))])
            return null

# ------------------------------------------------------------------------ index

func _resolve_profile(profile_id: String) -> String:
    var profiles := get_node_or_null("/root/GMProfiles") as GMProfileManager
    if profiles == null:
        return ""
    var pid := profile_id if not profile_id.is_empty() else profiles.get_active_id()
    return pid if not pid.is_empty() and profiles.has_profile(pid) else ""

func _profiles() -> GMProfileManager:
    return get_node("/root/GMProfiles") as GMProfileManager

func _index_path(pid: String) -> String:
    return _profiles().profile_path(pid, "checkpoints/index.json")

func _checkpoint_path(pid: String, slot: String, checkpoint_id: String) -> String:
    return _profiles().profile_path(pid, "checkpoints/%s/%s.gmcp" % [slot, checkpoint_id])

func _read_index(pid: String) -> Dictionary:
    for path in [_index_path(pid), _index_path(pid) + ".bak"]:
        var parsed: Variant = GMFileUtil.read_json(path)
        if parsed is Dictionary and parsed.get("checkpoints") is Array and parsed.has("next_id"):
            parsed["next_id"] = int(parsed.next_id)
            return parsed
    return {"format": FORMAT_VERSION, "next_id": 1, "checkpoints": []}

func _write_index(pid: String, index: Dictionary) -> bool:
    var path := _index_path(pid)
    if FileAccess.file_exists(path):
        DirAccess.copy_absolute(path, path + ".bak")
    return GMFileUtil.write_atomic(path, JSON.stringify(index, "  ", true, true).to_utf8_buffer()) == OK

func _configure_timer() -> void:
    if _timer == null:
        return
    if autosave_interval_sec > 0.0:
        _timer.start(autosave_interval_sec)
    else:
        _timer.stop()

# -------------------------------------------------------------- built-in providers

func _capture_entities() -> Dictionary:
    ## Entities are keyed by ID. JSON key sorting then gives a stable canonical order on the
    ## worker thread, with no sort on the main thread.
    var saves := get_node_or_null("/root/GMSaves") as GMSaveManager
    if saves == null:
        return {}
    var state := saves.capture_world_state()
    if state.is_empty():
        return {}
    var by_id := {}
    for record in state.entities:
        var id := str(record.id)
        if by_id.has(id):
            push_error("Checkpoint aborted: duplicate persistent ID '%s'" % id)
            return {}
        by_id[id] = record
    var destroyed: Array = state.destroyed_ids
    destroyed.sort()
    return {"scene": state.scene, "by_id": by_id, "destroyed_ids": destroyed}

var _entity_sigs: Dictionary = {}   # chain key -> {id: signature}

func _delta_capture_entities(key: String, want_delta: bool) -> Dictionary:
    var saves := get_node_or_null("/root/GMSaves") as GMSaveManager
    if saves == null:
        return {}
    var is_delta := want_delta and _entity_sigs.has(key)
    var result := saves.capture_world_delta(_entity_sigs[key] if is_delta else {})
    if result.is_empty():
        return {}
    var payload: Dictionary
    if is_delta:
        payload = {"scene": result.scene, "changed": result.changed, "removed": result.removed, "destroyed_ids": result.destroyed_ids}
    else:
        payload = {"scene": result.scene, "by_id": result.changed, "destroyed_ids": result.destroyed_ids}
    return {"payload": payload, "token": result.sigs, "is_delta": is_delta}

static func _apply_entities_delta(base: Dictionary, delta: Dictionary) -> Dictionary:
    ## Pure function. Shallow-copies the entity map and never mutates the base records.
    var by_id: Dictionary = (base.by_id as Dictionary).duplicate()
    for id in delta.get("removed", []):
        by_id.erase(str(id))
    var changed: Dictionary = delta.get("changed", {})
    for id in changed:
        by_id[str(id)] = changed[id]
    return {"scene": delta.get("scene", base.get("scene", "")), "by_id": by_id, "destroyed_ids": delta.get("destroyed_ids", [])}

func _delta_commit_entities(key: String, token: Variant) -> void:
    _entity_sigs[key] = token

func _delta_reset_entities(key: String) -> void:
    if key.is_empty():
        _entity_sigs.clear()
    else:
        _entity_sigs.erase(key)

func _validate_entities(data: Dictionary) -> bool:
    if not data.get("by_id") is Dictionary or not data.get("destroyed_ids") is Array:
        return false
    for id in data.by_id:
        if not data.by_id[id] is Dictionary or str(data.by_id[id].get("id", "")) != str(id):
            return false
    return get_tree().current_scene != null

func _restore_entities(data: Dictionary) -> bool:
    var saves := get_node_or_null("/root/GMSaves") as GMSaveManager
    if saves == null:
        return false
    return saves.apply_world_state({"scene": data.get("scene", ""), "entities": data.by_id.values(), "destroyed_ids": data.destroyed_ids})

func _capture_director() -> Dictionary:
    var director := get_node_or_null("/root/GMDirector") as GMWorldDirector
    if director == null:
        return {"absent": true}
    return {"enabled": director.enabled, "gm_override": director.gm_override,
            "profile": director.profile.duplicate(true), "permissions": director.permissions.duplicate(true),
            "observations": director.observations.duplicate(true),
            "announcements": director.announcements.duplicate(true)}

func _validate_director(data: Dictionary) -> bool:
    if data.get("absent", false):
        return true
    return data.get("profile") is Dictionary and data.get("permissions") is Dictionary \
        and data.get("observations") is Array and data.get("announcements") is Array

func _restore_director(data: Dictionary) -> bool:
    var director := get_node_or_null("/root/GMDirector") as GMWorldDirector
    if director == null:
        return bool(data.get("absent", false))
    if data.get("absent", false):
        return true
    director.enabled = bool(data.enabled)
    director.gm_override = bool(data.gm_override)
    director.profile = (data.profile as Dictionary).duplicate(true)
    director.permissions = (data.permissions as Dictionary).duplicate(true)
    director.observations.clear()
    for item in data.observations:
        director.observations.append((item as Dictionary).duplicate(true))
    director.announcements.clear()
    for item in data.announcements:
        director.announcements.append((item as Dictionary).duplicate(true))
    director.director_state_changed.emit(director.get_director_state())
    return true

# ---------------------------------------------------------- agent and memory files

func _list_files(dir_path: String, prefix: String = "") -> Array[String]:
    var out: Array[String] = []
    var dir := DirAccess.open(dir_path)
    if dir == null:
        return out
    var subs := Array(dir.get_directories())
    subs.sort()
    for sub in subs:
        out.append_array(_list_files(dir_path.path_join(str(sub)), "%s%s/" % [prefix, sub]))
    var files := Array(dir.get_files())
    files.sort()
    for file_name in files:
        if str(file_name).ends_with(".json"):
            out.append(prefix + str(file_name))
    return out

func _capture_files() -> Dictionary:
    var dirs := {}
    for dir_path in file_dirs:
        var files := {}
        for rel in _list_files(str(dir_path)):
            files[rel] = FileAccess.get_file_as_string(str(dir_path).path_join(rel))
        dirs[str(dir_path)] = files
    return {"dirs": dirs}

func _validate_files(data: Dictionary) -> bool:
    if not (data.get("dirs") is Dictionary):
        return false
    for dir_path in data.dirs:
        if not file_dirs.has(dir_path) or not ((data.dirs as Dictionary)[dir_path] is Dictionary):
            return false
        var files: Dictionary = (data.dirs as Dictionary)[dir_path]
        for rel in files:
            var name := str(rel)
            if name.is_absolute_path() or name.contains("..") or name.contains("\\") or not name.ends_with(".json"):
                return false
            if not (files[rel] is String) or JSON.new().parse(files[rel]) != OK:
                return false
    return true

func _restore_files(data: Dictionary) -> bool:
    ## Lock files tell Python writers to wait, so a write cannot land mid-rewrite and be lost.
    _set_restore_locks(true)
    var ok := true
    for dir_path in data.dirs:
        var snapshot: Dictionary = (data.dirs as Dictionary)[dir_path]
        for rel in _list_files(str(dir_path)):
            if not snapshot.has(rel):
                DirAccess.remove_absolute(str(dir_path).path_join(rel))
        for rel in snapshot:
            var bytes := (snapshot[rel] as String).to_utf8_buffer()
            if GMFileUtil.write_atomic(str(dir_path).path_join(str(rel)), bytes) != OK:
                ok = false
    _stamp_restore_epoch()
    _set_restore_locks(false)
    return ok

func _stamp_restore_epoch() -> void:
    ## Python writers that read before the restore see a new epoch and refuse to write stale state.
    var stamp := "%d-%d" % [Time.get_ticks_usec(), randi()]
    for dir_path in file_dirs:
        GMFileUtil.write_atomic(str(dir_path).path_join(RESTORE_EPOCH), stamp.to_utf8_buffer())

func _set_restore_locks(on: bool) -> void:
    for dir_path in file_dirs:
        var lock := str(dir_path).path_join(RESTORE_LOCK)
        if on:
            GMFileUtil.write_atomic(lock, "restoring".to_utf8_buffer())
        else:
            DirAccess.remove_absolute(lock)

static func default_file_dirs(editor: bool) -> Array:
    if editor:
        return ["res://content/agents", "res://content/director_memory"]
    return ["user://content/agents", "user://content/director_memory"]

# Delta capture. A signature is length plus modified time. Modified times have one-second
# resolution, so a file touched within RACY_SECONDS of the scan never matches a baseline and is
# always recaptured. That keeps a same-length edit inside one second from being missed.

func _scan_files() -> Dictionary:
    var now := Time.get_unix_time_from_system()
    var out := {}
    for dir_path in file_dirs:
        var sigs := {}
        for rel in _list_files(str(dir_path)):
            var path := str(dir_path).path_join(rel)
            var file := FileAccess.open(path, FileAccess.READ)
            if file == null:
                continue
            var length := file.get_length()
            file.close()
            var mtime := FileAccess.get_modified_time(path)
            sigs[rel] = "%d:%d%s" % [length, mtime, ":r" if now - float(mtime) < RACY_SECONDS else ""]
        out[str(dir_path)] = sigs
    return out

func _delta_capture_files(key: String, want_delta: bool) -> Dictionary:
    var sigs := _scan_files()
    if not (want_delta and _file_sigs.has(key)):
        return {"payload": _capture_files(), "token": sigs, "is_delta": false}
    var base: Dictionary = _file_sigs[key]
    var changed := {}
    var removed := {}
    for dir_path in sigs:
        var current: Dictionary = sigs[dir_path]
        var old: Dictionary = base.get(dir_path, {})
        var changed_here := {}
        for rel in current:
            if not old.has(rel) or old[rel] != current[rel] or str(current[rel]).ends_with(":r"):
                changed_here[rel] = FileAccess.get_file_as_string(str(dir_path).path_join(rel))
        var removed_here: Array = []
        for rel in old:
            if not current.has(rel):
                removed_here.append(rel)
        changed[dir_path] = changed_here
        removed[dir_path] = removed_here
    return {"payload": {"changed": changed, "removed": removed}, "token": sigs, "is_delta": true}

static func _apply_files_delta(base: Dictionary, delta: Dictionary) -> Dictionary:
    ## Pure function. Copies the touched directory maps and never mutates the base.
    var dirs := {}
    var base_dirs: Dictionary = base.get("dirs", {})
    for dir_path in base_dirs:
        dirs[dir_path] = (base_dirs[dir_path] as Dictionary).duplicate()
    var changed: Dictionary = delta.get("changed", {})
    for dir_path in changed:
        if not dirs.has(dir_path):
            dirs[dir_path] = {}
        for rel in changed[dir_path]:
            dirs[dir_path][rel] = changed[dir_path][rel]
    var removed: Dictionary = delta.get("removed", {})
    for dir_path in removed:
        if dirs.has(dir_path):
            for rel in removed[dir_path]:
                (dirs[dir_path] as Dictionary).erase(rel)
    return {"dirs": dirs}

func _delta_commit_files(key: String, token: Variant) -> void:
    _file_sigs[key] = token

func _delta_reset_files(key: String) -> void:
    if key.is_empty():
        _file_sigs.clear()
    else:
        _file_sigs.erase(key)
