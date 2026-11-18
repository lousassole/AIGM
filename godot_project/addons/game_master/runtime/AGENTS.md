# runtime

Autoload managers and entity components.

## Components
- A component extends `gm_runtime_component.gd`. Call `mark_changed()` whenever it changes state outside `restore_state`. Delta checkpoints skip entities that never call it.
- Never write component fields from outside the component. A direct write is invisible to delta checkpoints.
- Implement `capture_state` and `restore_state` as plain data round trips.

## Checkpoints (`gm_checkpoint_manager.gd`)
- A provider supplies `capture() -> Dictionary` (non-empty), `restore(data) -> bool`, and optional `validate(data) -> bool`. Capture detached copies only.
- The `files` provider snapshots `file_dirs` (agent state and Director memory) with delta capture. Restore only touches listed directories and holds `.restore.lock` meanwhile. Python writers honor that lock.
- `verify_deltas = true` fails any delta that differs from a full capture. Run it after changing capture code.

## UI and input
- Every `_build_<name>` in `gm_ui_manager.gd` must match one entry in `content/ui/primitives.json`.
- Register a provider or action in `gm_ui_manager.gd` or `gm_lore_manager.gd`, and declare it in `content/ui/catalog.json`. A Python test enforces both.
- `GMInput` tries camelCase then snake_case for GodotSteam methods. Steam state enters as `InputEventAction`.

## Director link
`GMDirectorLink` writes observation batches only while its inbox folder exists, and applies outbox decisions through `GMDirector`. Never call game systems directly from a decision. Keep `ACTION_TYPES` in step with `director_brain.ACTION_TYPES`. Games implement actions with `GMDirector.register_action_handler` and must unregister on exit. A handler returns `{ok, detail}` and must never bypass the permission check by calling itself.

## Canon
`GMCanon` reads `content/canon/state.json` and never writes canon. Show game text that a retcon may change through `GMCanon.text`, and refresh it on `canon_changed`. The journal is a checkpoint provider; canon is not, on purpose.

## NPC agents
`GMAgents` decides who drives an NPC: GM control, then the assigned agent, then component AI. Pause component AI only through `GMAgents` (it sets `state_machine.suspended`). Add game actions with `register_executor`; an executor returns `{ok, detail}`. GM commands go through the queue (`command`, `skip`, `clear_queue`); never run actions for a controlled NPC directly. Player speech enters through `chat`, `player_speaks`, or `player_voice` so hearing applies. Movement priority: steer, direct agent move, macro, routine, component AI; recompute the pause only through `_update_ai`. Every move goes through `_goto` so pathing, re-pathing, and deadlines apply. Keep `ROUTINES` in step with `macros.ROUTINE_KINDS`.

## Schedules
`GMSchedules` gives any entity a schedule: an assignment, its resident slot, or its blueprint's `metadata.schedule`, in that order. It steers component AI only through `GMStateMachineComponent.set_patrol`, and moves an entity without component AI only through `GMAgents.schedule_move`. A scheduled move never outranks anything else: agent actions and GM control drop it. Keep the spec check in step with `mcp_server/quests.py` (`validate_schedule`).

## Regions
`GMRegions` streams regions; `GMRegionGenerator` is pure and seeded. Never read the global RNG in the generator; derive streams from `stream_seed`. Never overwrite an existing manifest except to mark it visited. Region entities spawn under the container with `region` in their blueprint context, and unload through `GMWorld.release_entity`, never `despawn_entity`. Bump `GENERATOR` when output changes; frozen manifests keep the old output, so `doors_of` must keep reading old door formats. Doors change only through `use_door`. NPC movement code calls `_open_doors_ahead`; component AI moves only through `ai_direction`. Region walls and door bodies sit on `GMMovementComponent.WORLD_LAYER`; a Node2D body stops only at that layer. Unloading stashes entities by where they stand (`_entities_at`), never by their home region; keep `_stash_at` in step with `_stash`.

## Appearance
`GMAppearance` owns the pool in the game, the player's character (stored in the active profile), and the creator screen. `GMAvatar` draws a look; `GMAppearanceComponent` puts one on an entity and sets its `gm_avatar_active` meta, which scene visuals must honor by not drawing their own body. Draw or offer approved parts only. Art parts load through GMUI's asset checks. The creator's Randomize button uses unseeded randomness on purpose: it is the player's choice, not simulation. Keep `validate` and `normalize` in step with `mcp_server/appearance.py`.

## Sheets and effects
`GMSheetComponent` rolls only through its own seeded stream (`_rng`) so restores replay rolls. Advancement changes other components only through the effects component's `advancement` effect. Keep `GMAdvancement` in step with `mcp_server/advancement.py`; regenerate `tests/fixtures/advancement_vectors.json` after a rule change. `GMEffectsComponent` is the only writer of fields it modifies; it keeps their pre-effect values in `_base`. Keep `GMDice` in step with `mcp_server/dice.py`.

## Feedback
`GMFeedback` is the player's out-of-character channel. It writes outside checkpoints and must never be restored by one.

## Tuning
Every gameplay value comes from `GMTuning` (docs/TUNING.md): never write a distance, timing, chance, size, limit, or color into code. Add the key to `content/tuning/defaults.json` and read it where you use it, so the GM's changes apply while the game runs. A manager that keeps a value in a variable reads it at start, or again from `GMTuning.connect_changed`. Component fallbacks come from `setting(field)` (the schema default). `test_tuning` fails on unknown keys, unused keys, and new numeric literals.

## Lore
`GMLore` reads `content/lore/active.json` and the book files. It never writes.
