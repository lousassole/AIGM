# Profiles and Checkpoints

Added in v28. Profiles separate saves by character. Checkpoints are fast, verified snapshots of game state stored inside a profile.

## Profiles (`GMProfiles`)
- One directory per character: `user://profiles/<profile_id>/`. IDs are lowercase letters, digits, `_` and `-` (max 48 characters), which rules out path traversal.
- `create_profile`, `set_active`, `list_profiles`, `get_profile`, and `delete_profile(id, true)`. Deletion requires explicit confirmation and removes every checkpoint in the profile.
- The profile index writes atomically and keeps a `.bak` copy.
- Agent documents and memory will live in the same directory, so one character owns all of its state.

## Checkpoints (`GMCheckpoints`)
- `request_checkpoint(source, label, pinned, slot, profile_id)`. Sources: `pc`, `gm`, `timer`. The default slot is `manual`, or `auto` for the timer.
- `restore_checkpoint(id)`, `list_checkpoints`, `latest`, `set_pinned`, `delete_checkpoint(id, true)`.
- `autosave_interval_sec > 0` starts the timer source. A timer checkpoint is skipped when the state hash matches the previous checkpoint in its slot. While the game clock runs, time itself changes the state, so timer checkpoints are skipped only while the clock is stopped (paused tree or `GMClock.running = false`).
- Requests during a capture coalesce into one follow-up per profile and slot. The merged request keeps any pin and the highest-priority source (`gm` over `pc` over `timer`).
- Each slot keeps `max_unpinned` unpinned checkpoints (default 10). Pinned checkpoints are never pruned.

### Pipeline
1. **Main thread, next idle frame:** every provider returns plain data detached from live state.
2. **Worker thread:** canonical JSON (sorted keys, whole floats as ints, full precision), SHA-256 state hash, gzip, temporary file, atomic rename. The index updates only after the file lands.
3. **Restore:** verify the file checksum, decompress, verify the state hash, check that every needed provider is registered, run every provider's `validate`, and only then apply. A failed check changes nothing.

### Providers
`register_provider(id, capture, restore, validate)`. Built in: `entities` (persistent entities and destroyed IDs) and `director` (profile, permissions, observations, announcements). Each manifest lists its providers. Restore refuses when a needed provider is missing.

A capture must return data detached from live state. Entity definitions, blueprint context, and references are shared by reference and must not be mutated after spawn.

## Delta checkpoints
Timer checkpoints store only the entities that changed since the previous checkpoint of the same slot. Player and GM checkpoints, pinned checkpoints, and the first checkpoint after a restore, a load, or a delete are always full. A full checkpoint starts every chain, and `delta_max_chain` (default 9) bounds it.

- **Change detection.** `GMSaves.capture_world_delta` scans persistent entities and compares a signature: transform, parent, a hash of `gm_item`, and `gm_rev`. Components bump `gm_rev` through `mark_changed()`.
- **Component rule.** Every method that changes state returned by `capture_state()` must call `mark_changed()`. All built-in components do. A missed call makes deltas miss that change.
- **State hash.** The hash always covers the full composed state, so full and delta checkpoints share one definition. A restore rebuilds the state from the chain, verifies every file checksum, and checks the composed hash.
- **Baselines.** They advance only after the file is written. A failed write leaves them alone, so the next delta resends the changes.
- **Pruning.** A base that a kept delta needs is never removed. `delete_checkpoint` refuses to delete a base with dependents.
- **Provider API.** `register_provider(..., delta)` accepts `capture`, `apply`, `commit`, and `reset` callables. Only `entities` uses it.
- **Verify mode.** `GMCheckpoints.verify_deltas = true` captures every delta a second way and fails on any difference. The tests run with it on. Turn it on while developing new components.

## Measured performance
Godot 4.5-stable editor binary (debug GDScript), headless, one sandbox CPU. Run `res://tests/bench_checkpoint.tscn` to reproduce. Entities are guards with seven components.

| Entities | Main-thread capture | Worker (off-thread) | Stored size | Restore |
| --- | --- | --- | --- | --- |
| 100 | 2.7 ms | 31 ms | 2 KB | 35 ms |
| 1,000 | 24 to 36 ms | 222 ms | 11 KB | 364 ms |
| 5,000 | 153 ms | 1,149 ms | 49 KB | 2,172 ms |

Delta checkpoints, with 1 percent of entities changed between checkpoints (same machine, 5 runs, median):

| Entities | Full capture | Delta capture | Worker, delta | Delta size | Restore through a 5-link chain |
| --- | --- | --- | --- | --- | --- |
| 100 | 2.9 ms | 0.8 ms | 9.5 ms | 3 KB raw | 51 ms |
| 1,000 | 25 ms | 5.9 ms | 73 ms | 22 KB raw | 438 ms |
| 5,000 | 161 ms | 26.6 ms | 395 ms | 102 KB raw | 1,981 ms |

The remaining delta cost is the signature scan, about 5 µs per entity. Restore is not faster, because it still applies the full world.

Full capture costs about 30 µs per entity on the main thread. A world of 100 persistent entities fits inside a frame. A world of 1,000 hitches by one to two frames per checkpoint. Restore is synchronous and linear.

Not measured: an exported release build, which should run GDScript faster than these figures.

## Known limits
- Agent state in `content/agents/` (Python side) is not a provider yet, so checkpoints do not capture it.
- The delta scan is linear in entity count. An O(changes) design needs engine transform notifications, which defer and coalesce in ways that risk missed changes.
- Delta accuracy depends on `mark_changed()`. State changed by direct property writes outside component methods is invisible to deltas until something else changes that entity. Full checkpoints never have this gap.
- Full capture is not time-sliced.
- Restore is synchronous.
- `GMWorld._find_persistent` now uses an index. Nodes added to the scene by means other than `spawn_entity` after the index was built are found only after `GMWorld.refresh_index()`.
- Only plain data is supported: no `Vector2`, `Color`, or other engine types. An unsupported value fails the checkpoint with the offending key named.
- Float comparison relies on a JSON round trip being exact at full precision. The round-trip test passes at present.

## Agent and Director memory files
The `files` provider (third in the manifest) snapshots every `.json` file under `GMCheckpoints.file_dirs`. Restore rewrites those files and deletes any file the snapshot lacks, so agent memories and Director memory roll back with the world. The state hash covers them.

**Delta mode.** Timer checkpoints store only files that changed. A signature is file length plus modified time, so a scan reads no file contents. Modified times have one-second resolution, so a file touched within 2 seconds of a scan never matches a baseline and is always recaptured. This avoids missing a same-length edit inside one second. `verify_deltas` checks every delta against a full capture.

**Restore lock.** While a restore rewrites a directory, Godot writes `.restore.lock` there. Python writers (`agent_framework`, `director_memory`) refuse to write and raise `RestoreInProgress`. The caller retries.

**Restore epoch.** After each restore Godot writes a fresh `.restore.epoch` stamp into every state directory. Python records the stamp when it reads state. A write whose read predates the latest stamp raises `StaleState`, so stale state cannot overwrite restored state. The next read refreshes the stamp and the retry succeeds. A lock older than 60 seconds is ignored, so a crash cannot block writes.

**Exported builds.** `res://` is read-only in an export, so `file_dirs` defaults to `user://content/agents` and `user://content/director_memory` there. Set `GODOT_GAME_MASTER_PROJECT` to the game's user data directory so the server writes the same files.

Limits:
- A scan lists and stats every file on every timer checkpoint. This is cheap for hundreds of files. Measure before adding a large store.
- A process that wrote to a file earlier and writes again after a restore without reading it gets one `StaleState` refusal, then succeeds on retry.
- Checkpoints made before v35 lack this provider's delta form. Restoring one leaves memory files untouched.
