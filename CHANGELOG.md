# Changelog

## v15 — World Director Foundation
- Added the World Director as a separate Godot autoload above agents and world simulation.
- Added configurable JSON Director profiles and least-privilege permission defaults.
- Added bounded world-event observation, profile-driven event announcements, permission-gated action requests, GM override, and state inspection.
- Added MCP tools to list, retrieve, create, and safely update Director profiles.
- Added tests for profile defaults, autoload registration, and runtime catalog exposure.
- Reasoning backend, agent orchestration, persistent Director memory, and audience/channel delivery remain future work.

## v16 — Community Content Package Foundation
- Added a platform-independent `.gmpackage` archive format with versioned manifests, dependency declarations, compatibility metadata, license/attribution fields, file sizes, and SHA-256 hashes.
- Added archive validation for path traversal, absolute paths, duplicate entries, symbolic links, undeclared/missing files, invalid hashes/JSON, and file/archive size limits.
- Added safe local installation through a staging directory. Packages remain inactive and untrusted; installation never executes scripts.
- Added local package listing/search, dependency inspection, and dependency-aware uninstall.
- Added MCP tools for package creation, validation, installation, search, listing, dependency inspection, and uninstall.
- Added package format/safety documentation and expanded the living GDD with Game Genesis Interview and Community Content Manager sections.
- Added focused package security/lifecycle tests.
- Steam Workshop, remote discovery, semantic version-range solving, activation/sandboxing, curated collections, and AI recommendations remain future work.

## v17 — Community Content Trust and Activation
- Added package inspection for metadata, licensing, compatibility, dependency status, file inventory, script/binary presence, and installed payload integrity.
- Added explicit GM trust actions: approve/activate, disable, and quarantine, with local action history and optional reasons.
- Activation now rechecks installed-file SHA-256 hashes and JSON validity and refuses packages with missing/incompatible declared dependencies.
- Installed package listings now reflect actual trust and activation state.
- Added MCP tools `workshop_inspect_package` and `workshop_set_package_trust_state`.
- Approval never executes scripts or binaries; executable community code remains unsupported pending a separate sandbox/capability design.
- Added regression tests for approval lifecycle, quarantine/re-approval, tamper detection, and dependency gating.

## v18 — Curated collections and dependency resolver
- Added versioned package-reference collection manifests with required/optional entries and semantic version constraints.
- Added recursive dependency resolution, deterministic compatible-version selection, and reporting for missing packages, version conflicts, transitive constraint conflicts, and cycles.
- Added trust/activation readiness checks and explicit plan-only behavior; resolution never downloads or activates content.
- Added collection revision diffing for added, removed, and changed package references; changes require GM approval and are not applied by comparison.
- Added MCP tools for collection create/list/get/resolve/update comparison and the Ashen Kingdom example manifest.

## v19 — Playable Raider Camp Vertical Slice
- Reworked the starter encounter presentation into a 1024×720 top-down camp with palisade walls, paths, tents, supply crates, watch post, and campfire.
- Replaced the placeholder player marker with a `CharacterBody2D` player actor, collision shape, directional visual, melee swing feedback, and damage flash feedback.
- Added a diegetic-feeling HUD with player vitality, inventory count, encounter status, objective progress, and a live guard health bar.
- Improved guard and loot visuals; the dropped item now has a subtle floating/bobbing pickup presentation.
- Kept the existing reusable entity components, guard AI, seeded loot, quest events, and save/load flow intact.
- Added regression tests for the playable character setup and presentation/feedback layer.

## v20 — Advisory Community Content Discovery
- Added deterministic, explainable recommendations over locally installed package manifests using Game Genesis Profile metadata and free-text intent.
- Added match explanations with matched tags/categories/terms, bounded scores, declared dependencies, trust/activation gates, and compatibility findings where profile data permits.
- Added optional filtering of untrusted packages and bounded result counts.
- Added MCP tools `workshop_recommend_content` and `workshop_explain_content_match`.
- Kept discovery advisory and local-only: no remote search, install, activation, script execution, or runtime import.
- Added focused tests and documented the current non-LLM metadata-ranking boundary.

## v21 — Game Genesis Intake
- Added persistent guided Game Genesis interview with 20 open-ended core questions, asked one at a time.
- Added AI-authored adaptive follow-up questions for clarifications and deeper design branches.
- Added confirmed-vs-assumed answer tracking, skip/unresolved handling, decision history, and versioned decision revisions.
- Added Prompt-to-Game intake using the exact same profile schema; only missing core topics are asked.
- Added profile review/finalization with explicit GM approval boundary; no game content is generated or overwritten.
- Added MCP tools for interview start, question retrieval, answer, skip, adaptive follow-up, revision, profile retrieval, finalization, and prompt intake.
- Added usage documentation, profile example, and automated tests.

## v22 — Multi-Model Creative Services Hooks
- Added a capability catalog for image generation/editing, textures, sprites, concept art, 3D models, music, sound effects, voice/audio, TTS, and transcription.
- Added provider registry with adapter IDs, model catalogs, supported capabilities, and environment-variable credential references; secret values are never persisted.
- Added a trusted local provider adapter contract and provider-neutral manual handoff adapter.
- Added persistent creative job creation, submission, inspection, listing, cancellation, and completion workflows.
- Added incoming artifact validation for path traversal, symlinks, capability-specific file extensions, and 250 MiB size limits.
- Added explicit GM approve/reject review; approved assets are copied into project asset folders with provenance sidecars.
- Documented provider integration boundaries, licensing review, and the no-auto-activation rule.
- Added focused lifecycle, validation, and provenance tests. Live vendor API clients and Godot editor job UI remain follow-up work.

## v23 — User-Controlled Model Registry and Local Setup Planning
- Added Bring-Your-Own-Model endpoint registry for local loopback and hosted OpenAI-compatible services, plus trusted custom-adapter declarations.
- Added independent capability routing for reasoning, World Director, agent dialogue, image, 3D, audio, TTS, and transcription workloads.
- Credentials remain environment-variable references; no secret values are persisted and endpoint registration performs no network calls.
- Added pinned local-model setup plans with immutable revision, HTTPS source/license URLs, SHA-256, declared size, runtime, and capability metadata.
- Added explicit license acceptance and install confirmation gates. No model weights are downloaded or model code executed in this release; a future trusted installer must perform checksum and hardware validation.
- Added MCP tools for endpoint registration/listing, capability route assignment/resolution, and local-model setup planning/review.
- Added tests for endpoint restrictions, capability routing, checksum requirements, and consent gates.

## v24 — On-Demand Skill System and ComfyUI Integration
- Added a manifest-driven skill library with bundled/installed package roots, on-demand instruction/reference loading, enable/disable state, and user-installed package removal.
- Added guarded local `.gmskill`/ZIP installation with path traversal, symlink, file-count, per-file, and total-size checks; external packages require explicit trust approval and install inactive.
- Skill installation and enablement never execute scripts. Skill instructions do not grant permissions; operations remain bounded by MCP tool contracts.
- Added the bundled ComfyUI Creative Studio skill, adapted from Hermes Agent's ComfyUI skill (upstream v5.1.0, MIT) with attribution and Game Master-specific tool routing/safety guidance.
- Added loopback-only ComfyUI status, node metadata, API-workflow submission, and prompt-history MCP tools. Workflow submission is restricted to API-format JSON under the project's `workflows/` directory.
- Added skill and ComfyUI adapter documentation and tests. Hosted Comfy Cloud, automatic setup/model/node downloads, WebSocket progress, and arbitrary script execution are not included.

## v25 — ComfyUI Production Workflow Expansion
- Expanded the Hermes-inspired ComfyUI skill with hardware assessment, platform-aware official installation guidance, workflow parameter/schema extraction, and live-server dependency checks.
- Added bounded batch generation (1–32 jobs), dotted node-input overrides, and incrementing seed support.
- Added optional WebSocket progress observation with a clear fallback to history polling when the optional client is unavailable.
- Added safe output retrieval from completed local ComfyUI history into Creative Services incoming artifacts, with hashes/provenance metadata and mandatory GM review before import.
- Added MCP tools for each workflow and updated the bundled skill guidance and reference documentation.
- Installation, custom-node installation, model downloads, and arbitrary scripts remain explicit-approval operations; setup guidance itself performs no installation.
- Added extended regression tests; full Python suite passes. Live ComfyUI and Godot runtime tests were not performed.

## v26 — Curated Hermes Skill Ecosystem

- Added a curated catalog of 52 game-development and adjacent Hermes Agent optional skills.
- Added four recommended bundles: Game Art Studio, Worldbuilding Studio, Local AI Lab, and GM Development Toolkit.
- Added upstream preview and individual/bundle import tools, pinned to exact repository commits.
- Imports preserve upstream content and provenance, generate a Game Master adapter entrypoint, and remain disabled pending per-skill license and instruction-content review.
- Added separate license and content review gates before imported skills can be enabled.
- Scripts, installers, and custom nodes remain inert and require separate approval.
- Added `HERMES_SKILLS.md` documenting catalog scope, import lifecycle, and safety boundaries.

## v27 — Agent Framework and Headless Engine Verification
- Added the Independent Agent Framework (`agent_framework.py`): versioned agent profiles, one-agent-per-entity assignments, four control modes (autonomous, gm_directed, player_controlled, scripted), and assignment history.
- Agents act only through capabilities derived from the inhabited entity's component definitions. Control mode then gates each request: autonomous accepts, gm_directed holds for GM approval, player_controlled and scripted reject. Requests are recorded, never executed.
- Added bounded per-agent memory with policy modes (none, summary, full), an entry limit, and lowest-importance-first eviction.
- Connected the World Director's `issue_agent_instruction` permission to a real consumer: advisory instructions are permission-checked, queued in an agent inbox, and never rewrite identity, goals, or memory.
- Added 15 `agent_*` MCP tools and 9 tests. Added `mcp_server/AGENT_FRAMEWORK.md` (renamed from AGENTS.md in v31).
- Fixed: `GMInteractionComponent`, `GMDialogueComponent`, `GMTriggerComponent`, and `GMAIBehaviorComponent` lacked `class_name`. `gm_state_machine_component.gd` references `GMInteractionComponent`, so it failed to parse, and every script depending on it failed to compile.
- Fixed: `vertical_slice.gd` inferred a `Variant` type in `_read_json`, a parse error in Godot 4.5. The main scene could not load.
- Added `godot_project/tests/smoke_test.tscn`, a headless test with 15 checks: spawn, combat, loot, quest completion, save, rebuild, load, and destroyed-entity persistence. Verified on Godot 4.5-stable (Linux, headless). Rendering and input feel remain unreviewed.
- Added `run_tests.sh`, `requirements-dev.txt`, and a pytest wrapper for the standalone component schema script, which broke pytest collection.
- Corrected stale README, GDD, and community-content limitation text. Renumbered GDD sections.
- Still absent: engine-side agent runtime, Director reasoning backend, procedural generation and region streaming, Steam Workshop adapter, audio, authored animation.

## v28 — Character Profiles and Checkpoints
- Added `GMProfiles`: one isolated directory per character under `user://profiles/`, with validated IDs, a confirmed delete, and an atomic index with a backup copy.
- Added `GMCheckpoints`: verified snapshots started by the player, the GM, or a timer. Capture runs on the main thread. Canonicalisation, hashing, compression, and the atomic write run on a worker thread.
- Restore verifies the checksum and state hash, validates every provider, and only then applies, so a failed restore changes nothing. Checkpoints coalesce, prune by slot with pinning, and timer checkpoints skip when state is unchanged.
- Added a provider registry. The `entities` and `director` providers ship built in.
- Fixed: `GMWorld._find_persistent` walked the whole scene tree for every call, which made restore quadratic (120 s at 5,000 entities). It now uses an index, and restore takes 2.2 s at 5,000 entities.
- Changed: `GMSaves.capture_world_state` uses the native group query. Entity definitions, blueprint context, and references are no longer deep-copied per capture.
- Refactored `GMSaves` into `capture_world_state()` and `apply_world_state()`. Slot saves behave as before.
- Added `tests/checkpoint_test.tscn` (44 checks) and `tests/bench_checkpoint.tscn`. Added `docs/CHECKPOINTS.md` with measured figures.
- Limits: agent state on the Python side is not yet captured, and capture is not time-sliced.

## v29 — UI Blueprints and Asset Governance
- Added declarative UI: themes, widgets, and screens compile to manifests with every token resolved. The engine reads only manifests.
- Added role scoping. Art changes style and media. The GM changes layout, content, and logic. Coding agents change everything, and extend the closed primitive, provider, and action sets in reviewed code.
- Added compile checks for WCAG contrast, minimum font size, focus, placeholders, bindings, actions, widget cycles, and per-screen limits. Updates that break a compiled screen roll back.
- Added asset governance: register, GM review, hash-pinned approval, byte denylist, and re-verification at compile and at load. GIF, APNG, animated WebP, polyglot files, and unapproved media cannot reach a screen.
- Added 14 `ui_*` MCP tools (142 total) and the `GMUI` autoload with bindings, a screen stack, permission-gated actions, and `dump_layout`.
- Added 4 starter screens, 3 widgets, and a generated placeholder icon. Added `mcp_server/tools/build_ui_starter.py`.
- Added 74 Python tests and 55 headless Godot checks (`tests/ui_test.tscn`). Added `docs/UI_BLUEPRINTS.md`.
- Limits: exact-byte denylist only, caller-declared roles, no theme fonts, English strings only.

## v30 — Steam Input First
- Added `content/input/actions.json`, one definition of every action. It generates the Steam Input manifest (`steam_input/game_actions_480.vdf`) and the Godot fallback bindings.
- Added `GMInput` autoload. Steam Input is the primary backend. State is injected as `InputEventAction`, so existing `Input.*` calls and UI focus navigation work unchanged. Godot input is the fallback.
- Added action sets (`gameplay`, `menu`). Modal `GMUI` screens switch to the menu set and release held gameplay input.
- Added rumble, glyph paths, binding panel, and controller type reporting, including a Steam Controller (2026) check.
- Added 4 `input_*` MCP tools (146 total), a fake Steam for headless tests, and `tests/input_probe.tscn` for the real controller.
- Added `docs/STEAM_INPUT.md`.
- Not verified on hardware or against a real GodotSteam build. Stick Y direction is assumed positive-up. One controller only.

## v31 — Documentation Rename
- Renamed `mcp_server/AGENTS.md` to `mcp_server/AGENT_FRAMEWORK.md`. The `AGENTS.md` name is reserved for a DOX-style agent navigation tree.

## v32 — Delta Checkpoints
- Timer checkpoints now store only entities that changed since the previous checkpoint of the slot. Player, GM, and pinned checkpoints stay full.
- Added change detection: `GMSaves.capture_world_delta` compares per-entity signatures (transform, parent, `gm_item` hash, `gm_rev`). Added `GMRuntimeComponent.mark_changed()` and calls in every state mutator.
- Restore rebuilds state through the chain and verifies every file checksum and the composed state hash. Pruning keeps needed bases. Deleting a base with dependents is refused.
- Added the provider `delta` API and `verify_deltas` development mode, which fails any capture whose delta differs from a full capture.
- Measured at 1 percent change: main-thread capture 161 ms to 27 ms at 5,000 entities, 25 ms to 6 ms at 1,000. Worker cost 1,190 ms to 395 ms at 5,000.
- Added `tests/delta_test.tscn` (33 checks) and delta rows in the benchmark.
- Limits: the scan is linear. Direct property writes outside component methods are invisible to deltas. Restore time is unchanged.

## v33 — Lore generator
- Added a seeded history simulation (`lore_sim.py`): civilizations, rulers with succession, noble families, heroes and legends, settlements, wars with battles, conquest and peace, alliances, plague, famine, disasters, mythic beasts, civil war, secession, and collapse. One random stream per year makes a seed reproducible and lets `advance` extend a saved world.
- Added `validate_history`, run on every generation: references resolve, nobody acts after death, lineage and ownership stay consistent.
- Added template narration, books with a knowledge cutoff, and a grounding check that rejects model prose naming unknown entities or future years.
- Added quest hooks, a settlement export, agent memory seeding (witnessed versus heard, policy-aware), a Director brief, and a Game Genesis text-to-parameters mapping.
- Added 12 `lore_*` MCP tools (158 total).
- Added the `GMLore` autoload and `book_reader` and `library` screens.
- Limits: the grounding check cannot catch a plausible fact about a known entity that the simulation never recorded. The Director has no memory system, so it receives a brief file only.

## v34 — Director memory, checkpointed agent state, slice migration, AGENTS.md tree
- Added Director memory (`director_memory.py`): wings, rooms, and entries ranked by keyword and entity-id match, importance, and recency. Rooms fold their least important entries into a gist. Lore seeding is cursor-based and repeatable.
- Added 6 `director_memory_*` MCP tools (164 total).
- Added the `files` checkpoint provider. Agent state, assignments, profiles, and Director memory now roll back with the world, and the state hash covers them.
- Moved the vertical slice onto `GMInput` actions and the `GMUI` hud screen. The slice no longer registers keys or builds a health bar. Added `slice_test` as an integration test.
- Added a DOX-style `AGENTS.md` tree (root plus mcp_server, godot_project, runtime, content, docs) and a test that keeps it consistent with the repository.
- Limits: recall has no embeddings and no per-wing access control. The `files` provider has no delta mode. Nothing calls Director memory automatically yet.

## v35 — Memory limits lifted
- Recall stems words and weights rare words higher. Entity ids in a query are links, not keywords.
- Added optional semantic recall: `embeddings.py` calls a loopback OpenAI-compatible endpoint through the new `embeddings` model route. `director_memory_embed` stores vectors. Recall falls back to keywords and reports the mode.
- Added per-wing readers (`director_memory_restrict`). Outside callers cannot see, write, pin, or forget in a restricted wing. Caller ids are a convention, not authentication.
- The `files` checkpoint provider now captures deltas by file signature, with a racy-file rule so same-length edits within one second are never missed.
- Checkpoint restores hold `.restore.lock`. Python writers refuse to write while it exists, with a 60-second staleness limit.
- Exported builds default `file_dirs` to `user://content/...`.
- 166 MCP tools (added `director_memory_embed` and `director_memory_restrict`). `director_memory_recall` now returns `{mode, note, hits}`.
- Limits: embedding quality depends on the model, access limits bind only honest callers, a Python call spanning a restore can still write stale state, and nothing calls Director memory automatically yet.

## v36 — Stale-write guard and enforced wings
- Added a restore epoch. Godot stamps `.restore.epoch` after every restore. Python state writers raise `StaleState` when a restore finished after their read. This closes the window in which a call spanning a restore rolled stale state forward.
- Added enforced wings: `director_memory_restrict(enforce=true)` issues one secret token per reader, stored hashed. Omitting the caller no longer grants ownership on an enforced wing. Rotating tokens revokes old ones. `director_memory_*` tools accept `token`.
- Limits: enforcement binds tool and API callers, not anyone with file access. Embedding quality depends on the routed model. Nothing calls Director memory automatically yet.

## v37 — Director reasoning backend and remaining limits
- Added the Director reasoning backend (`director_brain.py`, `GMDirectorLink` autoload, `director_think`, `director_bridge_status`, `tools/director_loop.py`). Observations flow to memory automatically, decisions use recall plus the lore brief, and every proposal is validated in Python and again in Godot. Without a model route the Director observes only.
- Added an end-to-end test across Godot and Python with a fake model.
- Narration rewrites may name only the event's own entities, numbers, and year.
- Added `director_memory_eval`: recall@k and mean reciprocal rank on a built-in paraphrase set or on custom cases.
- The asset denylist now stores perceptual hashes. Near copies of refused images need an explicit GM override. Images must decode, and decoded size must match the header. Pillow is now a dependency.
- Added role tokens, issued by a human with `tools/role_tokens.py`. Once any token exists, UI edits take their role from the token, and asset review and revoke need a gm token.
- 169 MCP tools.
- Godot tests that restore checkpoints now use their own folders, and `run_tests.sh` fails if runtime files land in the project. v36 shipped two empty `.restore.epoch` stamps from test runs; they are harmless and removed here.
- Limits: tokens and enforced wings bind tool callers, not file access. Perceptual matching misses crops and rotations. Narration checks cannot catch a changed verb. Director actions need game-side handlers.

## v38 — Director actions do something
- `GMDirector` gained an action handler registry. Every accepted action reports `director_result.applied`, `.failed`, or `.unhandled` with its decision id, and the reasoning bridge feeds those results back as observations.
- The vertical slice handles `request_encounter` (raiders near the player, at most 3, saved), `propose_quest` (one saved bounty on the HUD), and `modify_world` (time of day only). The player now strikes the nearest foe.
- The default director profile stays least-privilege (encounters and world changes off) and now carries an `action_guide`. The prompt explains permitted actions only.
- Fixed: quest counts showed as `0.0/1.0` after loading a save.
- Refused images are also fingerprinted at four rotations and eight crops, and candidates at two center crops. Rotated, cropped, and framed copies are flagged, with no false positives across 40 unrelated test images.
- Narration rewrites that hand a battle, peace, conquest, beast fight, or murder to the wrong side are rejected.
- Added `GM_INTEGRITY_KEY`: role-token and Director memory files are signed with HMAC-SHA256, edits fail closed, and deleting the token file no longer disables enforcement. `tools/integrity.py` adopts and verifies files.
- Limits: integrity is not secrecy, the outcome check is a word-order heuristic, and Steam Controller support is still unverified on hardware.

## v39 — Retcons: an in-game Mandela effect
- Added the canon ledger (`retcon.py`) and 5 MCP tools (`retcon_propose`, `retcon_review`, `retcon_list`, `retcon_pause`, `canon_state`): 174 total.
- A retcon changes canon (renames, event details, event years, game texts) under a small-edit rule. Approval rewrites non-witness agent memories, keeps witness memories and printed books, records both versions in Director memory, and refuses when no residue would survive.
- Books keep earlier printings as editions after a retcon (replaced in v40 by permanent books).
- Added the `GMCanon` autoload: canonical game text, `canon_changed`, a reality-anchor option, and a player journal that is a checkpoint provider. Restoring a checkpoint brings back old journal notes while canon keeps the retcon. Added the `journal` screen.
- The slice takes its title texts from canon and writes journal notes.
- The Director may propose retcons with the new `propose_retcon` permission (off by default). Proposals stay pending for the GM.
- Retcons are capped per day, can be paused, and are signed under `GM_INTEGRITY_KEY`. Godot and Python round-trip tests cover the canon file.

## v40 — Permanent books, canon at save and load
- Printed books are never rewritten. Book ids carry the year written (`_y<year>`); printing again in the same year adds nothing, and a later year adds new books beside the old ones. The v39 edition copies are gone.
- `GMCanon` no longer polls. It reads canon at startup and on every save, load, checkpoint, and checkpoint restore, so the world shifts only across a save or load.

## v41 — Agents drive NPCs; GM direct control
- Added the engine-side agent runtime (roadmap item 7): `agent_runtime.py`, the `GMAgents` autoload, `agent_think`, `agent_bridge_status`, and `tools/agent_loop.py`.
- Agents receive per-NPC observations, remember them, and answer with spoken lines and actions. Actions are checked against the NPC's components and pass the existing control-mode gate. `gm_directed` approvals now reach Godot.
- Added GM direct control for when it is necessary: `npc_take_control`, `npc_command`, `npc_release` (gm role token once tokens exist) and the matching `GMAgents` API. Control pauses component AI, refuses agent commands, expires after a timeout, and tells the agent afterwards what its body did.
- Component AI (state machine) drives any NPC without an agent or model, and between agent actions. State machines gained a runtime `suspended` flag.
- The guard blueprint gained a dialogue component. In the slice, E near the guard greets it, and its agent's reply appears on screen.
- `agent_resolve_pending_action` now needs a gm role token once tokens exist.
- 179 MCP tools. Round-trip test: the player speaks in Godot, the agent answers through Python, and the guard speaks in Godot.

## v42 — Casting, inner life, voice, hearing, GM queues, player feedback
- Casting: roles (`content/roles/`, starting with `camp_guard`) become agents fitted to avatars. `npc_cast` can spawn the avatar from its blueprint; `npc_uncast` releases or despawns it. `npc_roles` lists roles.
- GM action queues: each controlled NPC runs its queue in order with the in-progress item on top. `mode="now"` interrupts; `npc_queue` skips or clears; `npc_status` reports. Control and queues survive checkpoints and slot saves (new `GMSaves.register_extra`). Control expires only after the queue sits idle.
- No fixed greeting: approaching an NPC carries no words; the agent decides. Agents keep an inner state (mood, intensity, pain, private thoughts) moved by damage and by their own choices, and answer with words, a vocalization, a gesture, a voice style, or silence. Without a model, mood-driven reflexes from the role answer instead.
- Voice: agents choose voice style, rate, pitch, and volume. The `voice.tts` route synthesizes speech that Godot plays from the NPC. Player speech can arrive by microphone (push to talk, V) and the `speech.transcribe` route.
- Hearing: players speak into the world by chat (T; `/w` whisper, `/s` shout) or voice. Each NPC hears by distance and volume, and its agent gets only the words it caught.
- Player feedback: `/bug`, `/issue`, `/ask`, `/request`, `/idea` reach the GM with context; `feedback_list`, `feedback_get`, `feedback_reply`, `feedback_update`. Replies appear in game. The Director sees feedback as events. Feedback lives outside checkpoints.
- UI: new `text_input` primitive and `chat` screen. Input: `open_chat` (T) and `talk` (V, pad button 3); Steam manifest regenerated.
- `run_tests.sh` now limits each headless suite to 300 seconds, so a script that fails to parse fails the run instead of hanging it.
- 188 MCP tools.

## v43 — Pathfinding, routines, autopilot macros
- Pathfinding: `GMPathfinder` (`AStarGrid2D` over obstacle rectangles), or Godot's `NavigationServer2D` when the scene has navigation regions. Moves re-path when blocked and fail with a reason when stuck or late. The slice registers its tents and crates.
- Direct agent control: `steer` (up to 2 seconds) and `stop`. Steering pauses a running move or macro, which then resumes.
- Routines: `follow`, `patrol`, `guard_area`, `wander`, `flee`, `none`. They run every frame without the agent.
- Macros: reusable, parameterized step lists in `content/macros/` (`investigate`, `greet_and_return`, `sentry`). Steps may hold a routine for a time or until an event. Agents start them with `run_macro`; the agent prompt lists them. MCP: `macro_list`, `macro_get`, `macro_validate`, `macro_save`.
- Routines, running macros, and agent moves survive checkpoints and slot saves.
- The `movement` component now grants `move`, `steer`, `stop`, `routine`, `run_macro`.
- Fixed: any checkpoint after the guard spotted the player failed, because perception, combat, and AI events carried a `NodePath`. Components now emit string paths, and the Director stores observations as plain data.
- 192 MCP tools.

## v44 — Nested macros
- A macro step may run another macro (`run_macro {macro_id, params}`) and continues when it finishes. `for_seconds`, `until_event`, or `timeout` on the step bounds the nested macro, so looping macros nest.
- Circular nesting is refused: `macro_save` and `macro_validate` check the stored macro graph, and Godot checks before a macro starts and again at each nested start. Loops stay allowed. Nesting goes 8 deep.
- Failures name the whole chain (`outer > inner: step 1 (...)`). Status reports and agent state show the chain.
- Checkpoints and slot saves keep the full chain with each macro's step, parameters, and origin.

## v45 — World generation and region streaming (phase 1)
- `GMRegionGenerator`: seeded regions from `content/worldgen/rules.json`. Coherent-noise biomes, overworld chunks with scatter and a road cross, dungeons with rooms, corridors, and doorways. Entrances at edge midpoints always connect, so neighbors join. Encounters and loot go only on reachable cells.
- `GMRegions` (new autoload, last): streams the 3x3 regions around a focus, builds ground and wall collision, registers walls with the NPC pathfinder, and spawns region entities. Unloading stashes entity state; reloading restores it. Destroyed entities stay destroyed.
- Manifests freeze on first use at `content/regions/<world_id>/` and never regenerate. Visiting marks them visited; only unvisited ones may be discarded.
- Persistence: checkpoint provider `regions` and a slot-save extra keep the loaded set and the stash.
- `region.loaded` events tell the Director where the player explores and whether it is a first visit.
- Demo: `scenes/open_world.tscn`.
- MCP: `worldgen_rules_get`, `worldgen_rules_validate`, `worldgen_rules_save`, `region_list`, `region_get`, `region_preview`, `region_discard`, `region_pregenerate` (`godot_project/tools/pregen_regions.gd`).
- New hooks: `GMWorld.release_entity`, `GMSaves.capture_entity` and `restore_entity`, `GMPathfinder.remove_obstacle`.
- `run_tests.sh` adds `regions_test` and treats files under `content/regions/` as stray.
- 200 MCP tools.

## v46 — NPCs in generated worlds; v45 fixes
- Doors: dungeon doorways are doors (generator 2). They open, close, lock, and unlock through `GMRegions.use_door`; locks need a key item. Some doors generate locked, never cutting the entrances apart, and such a dungeon holds a reachable key (`door_key` blueprint). Door state survives streaming, checkpoints, and saves. Older frozen manifests still load.
- Navigation: each loaded region bakes a navigation mesh; edges meet flush, so paths cross seams. `find_path` prefers it after the map syncs.
- NPCs open unlocked doors on their way: agent and GM moves, routines, macros, and component AI.
- Component AI (patrol, pursue, return) follows paths around walls through `GMAgents.ai_direction` instead of walking straight.
- Agents: new `interact` action (doors and interaction components; granted with movement). `observe` now reports surroundings, and agent state carries `nearby` (region, doors, entities).
- Lore: the lore tools write `worldmap.json`. With `rules.lore.enabled`, regions over living sites become settlements guarded by the site's civilization (at war with its lore enemies), ruins become dungeons, and living beasts' lairs hold the named beast. `region.loaded` carries the place name.
- Open world demo: keys, doors (E), place names.
- Fixed: a checkpoint could fail to restore ("contents do not match their state hash") when a value had 17 significant digits; hashing now uses Godot's default float precision.
- Fixed: loading a save flashed the player red as if hit. The flash now plays only when health drops.
- Changed: quick save and load moved from F5/F9 to K/L. In the editor's embedded game view, F-keys can reach editor shortcuts.
- Fixed: two shadowed-variable warnings in `vertical_slice.gd`.

## v47 — Characters: sheets, templates, the NPC pool, living sheets
- Sheet systems (`content/characters/systems/`): `heroic_fantasy`, `gothic_nocturne`, `neon_street` (original genre systems). Attributes, skills, archetypes, trackers, derived formulas, a mapping to runtime component fields, and check rules.
- Generation methods chosen by the GM per system, template, or call: dice (default 4d6 drop lowest), array, point-buy, manual. Any method can redistribute: transfers, assignments, and a pool whose leftover goes to the first unassigned attribute up to a cap. Missing or NaN values count as 0.
- Dice and checks: `dice.py` and `GMDice` (drop/keep, exploding dice, seeded streams), total and pool checks, criticals, opposed checks, safe formulas. Agents roll with the new `attempt` action; the GM and Director with `dice_roll`, `character_check`, `character_opposed`.
- Templates and characters follow draft, submit, review (sample characters with briefs), and GM decision: approve per campaign, promote to the global pool, reject, quarantine. Approval is hash-pinned; edits need approval again. Agents and Directors may draft.
- Characters carry detail tables: 34 personality facets, 26 beliefs, likes, dislikes, fears, quirks, habits, needs, appearance, speech, voice, age, and history (upbringing, formative event, secret, regret, ambition).
- `npc_cast_from_pool`: agent profile from the character, a living sheet, `attempt` capability, and an avatar spawned with stats, `sheet`, and `effects` components.
- Living sheets, one folder per agent, split by who may write: `sheet.json` (the sheet, overrides, imposed facts, significant memories; agent read-only, GM and Director read-write), `body.json` (health, effects, current attributes, trackers as the game reports them), and three logs the agent can only append to: `journal.json` (memories, events, opinions, changes of heart, goals; 2 a turn, 6 per 20 turns), `monologue.json` (inner thoughts), `activity.json` (what it said and did). The GM and Director may amend or remove log entries, and every edit is logged. Checkpoints roll all of it back with the world. The agent plays from a rendered brief of every layer.
- Godot: `GMSheetComponent` (checks, trackers, attribute modifiers, replayable rolls), `GMEffectsComponent` (buffs, debuffs, statuses, durations, ticks), `GMDice`; spawn overrides for cast characters; agent state reports effects and current attributes. GM effects via `npc_effect`.
- Role tokens can now be issued for `director` and `agent` (drafting only).
- 224 MCP tools.

## v48 — Setup script, appearance pool, character creator
- `setup.sh`: one script that checks the machine (`./setup.sh check`, changes nothing) and sets it up with consent. It creates the virtual environment, installs or reuses a loopback model server (Ollama by default, sized to GPU memory; an existing vLLM, llama.cpp, or LM Studio server is used as found), downloads a model, sets the model routes, and creates the opt-in bridge folders. Linux first; WSL and macOS get manual instructions for the model server.
- Appearance pool (`content/appearance/catalog.json`): slots, 46 shape-drawn parts, palettes, proportion morphs that also name 3D blend shapes, and presets. Parts may place approved image assets for pre-drawn art.
- Part review: any authoring role proposes a part; the GM approves, rejects, or removes it. Only approved parts are drawn or offered.
- Looks: validated, described in words, saved, and approved per campaign like templates and NPCs. Generated NPCs get a look matching their described traits; `npc_generate` accepts `look_id`; the description joins the character's brief.
- In the game: `GMAppearance` (new autoload), `GMAvatar`, the `appearance` component, and a restyle command for the GM and Director (`character_appearance`).
- Character creator screen (key C): presets, parts, colors, proportions, randomize, name. Confirm stores the player's character in the active profile and redresses the player. Players can offer a look to the pool; `appearance_collect` files valid offers for GM review.
- New UI primitive `avatar`; new input action `open_character`.
- 233 MCP tools.

## v49 — Part tags and campaign filters
- Parts carry `tags` from a tag list in the catalog (`fantasy`, `gothic`, `street` shipped; the GM adds tags with `appearance_tag`). An untagged part fits every setting. Sixteen shipped parts are tagged.
- Tag filters `{"allow", "block"}`: a part passes with no blocked tag and either no tags or one allowed tag.
- Templates take `appearance_tags`; their generated characters wear only parts that pass. The three shipped templates are set.
- Campaign filters (`appearance_campaign_tags`, GM only) narrow the character creator, player offers, look approval for the campaign, looks applied with `npc_generate` or `character_appearance`, and templates without their own filter.
- A look outside the filter is refused like a look with an unapproved part. Filters with unknown tags, or ones that empty a required slot, are refused.
- `appearance_pool` and `appearance_look_check` accept a `campaign`; the pool lists each part's tags.
- Fixed: reopening the character creator reported "Lambda capture was freed" errors, because the avatar preview stayed connected to `GMAppearance` signals after its screen closed.
- 235 MCP tools.

## v50 — Settlements, residents, roads
- Generator 3. Settlements stand on living lore sites, on the start region (`start_settlement`), and as rare hamlets (`wild_chance`).
- Settlements have streets and buildings from weighted kinds (house, tavern, shop, watch house). A building is a walled room with one door facing its street.
- Resident slots: one per person, each naming a character template and a role (resident, innkeeper, patron, shopkeeper, guard). Each slot gets a look, frozen with the region, from the parts that fit its template's tags.
- `region_populate` (GM only) fills the slots of unvisited regions with generated characters. They join the campaign pool and spawn with their name, sheet, and look. `npc_cast_from_pool` on a slot id casts an agent into a resident.
- Roads: the lore map lists roads joining standing sites (shortest network). Regions on a road draw it to the edges it uses and are never dungeons.
- New content: `fantasy_townsfolk` template (submitted for review), `townsperson` blueprint, `settlement` rules.
- Agents see the building they stand in and each person's role. `GMRegions.building_at(point)`.
- `region_list` and `region_preview` show settlements, roads, buildings, and residents.
- Lore `settlement_encounters` is empty in the bundled rules; resident guards replace it.
- 236 MCP tools.

## v51 — Terrain, landmarks, levels below, world map
- Generator 4. Terrain: elevation noise makes sea regions, coasts (water and beach, no entrance on the sea side), rivers with bridges, and a `highlands` biome above `mountain_level`. The start area, lore sites, lairs, and roads stay dry.
- Rivers rise in high regions and flow downhill to the sea or a pond. Neighbors trace the same rivers, so they continue across seams.
- Landmarks in open country: stone rings, shrines, camps (with raiders), and caves. Agents see the landmark they stand by.
- Levels below: dungeons (`dungeon.levels_below`) and caves have stairs down to closed floors keyed `r_<x>_<y>_d<depth>`. Deeper levels add `deep_encounters`; the lowest adds `bottom_loot`. `GMRegions.use_stairs`, `stairs_near`, `key_at`, `level_depth`. Checkpoints and saves keep the level.
- World map screen (M, action `open_map`, primitive `world_map`): visited regions with towns, roads, rivers, coasts, landmarks, and stairs.
- `region_list`, `region_get`, and `region_preview` show terrain, landmarks, stairs, and levels. Rule validation covers `terrain`, `landmarks`, and the new dungeon keys.
- The demo uses E for stairs as well as doors.

## v52 — Game time, resident schedules, quests
- `GMClock`: game time (1 game minute per real second by default), hour and day events, phases, saved by checkpoints and saves. `clock_set` tool.
- `GMSchedules`: suggested daily routines per resident role (`content/schedules/routines.json`). Residents walk to home, work, the tavern, or a patrol as the day passes, with no model involved. Resident slots now name a home and a workplace.
- Agents may change their NPC's day as needed; a routine is a suggestion. `schedule follow` hands the NPC back to it.
- Mandatory events (morning muster, market day, town meeting): the NPC heads there itself, the agent makes a best effort or gives an excuse (`schedule excuse`), and attendance is recorded as attended, excused, or missed.
- `GMQuests`: residents offer quests built from nearby camps, dungeon levels, other towns, shrines, and lore beasts (`content/quests/templates.json`). Objectives: destroy, collect, reach the bottom, talk; report back to the giver. Rewards, deadlines, decline, abandon. Saved by checkpoints and saves.
- Screens: `quest_offer` and `quests` (key J); the world map rings quest targets. Talk to residents with E in the open world demo.
- Agents: `offer_quest` action; state now carries `schedule`, `time`, `quests_given`, and `player_quests_about_you`.
- The Director's `propose_quest` and `request_encounter` actions now have handlers.
- Tools: `quest_templates_get`, `quest_templates_save`, `quest_list`, `quest_offer`, `schedule_routines_get`, `schedule_routines_save`, `clock_set`. 243 MCP tools.

## v53 — Schedules for every agent-controllable entity
- Any entity an agent can control can follow a schedule, not only settlement residents. Sources, in order: an assignment, a resident slot, a blueprint's `metadata.schedule`.
- `schedule_assign` (gm or director role): give any entity a routine, or its own time blocks and places (points, areas, point lists, buildings); or clear it. `npc_cast` and `npc_cast_from_pool` take a `schedule`.
- Entities without component AI walk their schedule through scheduled moves, which any agent action or GM control replaces at once.
- An assigned routine is also the entity's role for events, so mandatory events apply to it.
- Assignments are saved (checkpoint provider `schedules`, slot saves).
- Fixed: the scheduler wrote the state machine's patrol fields from outside the component; it now uses `set_patrol`, which marks the change for delta checkpoints.
- 244 MCP tools.

## v54 — Character advancement
- Each sheet system has an `advancement` block: a levels model (thresholds grant skill and attribute points) or a spend model (experience is the currency), raise costs, awards, skill choice, and approval.
- Bundled rules: heroic fantasy levels 1-10; gothic nocturne spends experience per dot; neon street spends on skills only.
- Experience from successful checks, defeated foes (the defeating blow), finished quests (`reward.experience` scales it), and the GM (`sheet_award`).
- Levels and raises recompute derived health, speed, attack, and perception through a permanent `advancement` effect.
- The player's character sheet screen (key P): ratings with raise prices, a Raise button. Starting sheet: `content/characters/player.json`.
- Agents: `advance` action; their state, living sheet, and brief carry level, skills, and progress. With approval `gm`, raises wait for `sheet_advance_decide`.
- `GMAdvancement` mirrors `mcp_server/advancement.py`; shared cases in `tests/fixtures/advancement_vectors.json` keep them in step.
- 246 MCP tools.

## v55 — Character sheets for agent-played NPCs; physics gaps
- Every NPC an agent plays has a character sheet. `npc_cast` generates one from the role's new `template_id` (the bundled camp guard uses the new `fantasy_raider` template) and keeps it for that agent. Casting onto an avatar already in the world attaches the sheet, effects, and look (`gm_sheet`). `agent_assign` refuses agents without a sheet. Godot lists any agent-played NPC still missing one.
- NPC bodies collide: Node2D movement shape-casts against walls, water, and closed doors, and slides along them (`collision_radius`, default 10 px).
- Keys open their own doors: a locked door names its region's key, and the key pickup carries it. Generator 5. Older frozen doors still open to any key.
- Entities unload with the region they stand in, not their home region; visitors come back with the region they reached, without duplicates. Strays outside every loaded region wait in the stash of the region they reached.

## v56 — Appearance: free colors and GM restyling
- New UI primitive `color_picker` (`changed` event carries `#rrggbb`). The character creator shows it for clothing colors; a picked color becomes the channel's free color and appears as the chosen "Custom" option.
- GM restyling in the game: with GM tools on (debug builds), R opens the creator on the nearest NPC. Confirm changes the NPC's look, publishes `appearance.restyled`, and leaves the player's character alone. The name stays the character sheet's.
- Agents see their look (`appearance` spec and text) in their state; living sheets and briefs pick up a restyle from the game.
- The blueprint compiler accepts `changed` events for actions that take a selection.

## v57 — A day for every playable character
- New routines `raider`, `courtier`, and `fixer`. The `guard_patrol` blueprint follows `raider`, so wild raiders, including one possessed as an avatar, keep a day.
- Character templates carry a default `schedule`, validated with the template. `npc_cast` and casting from a role use it when no schedule is given.
- A schedule assigned to a settlement resident keeps the resident's home and work unless its places name others.
- Restoring a checkpoint no longer resets a scheduled entity's AI state (a chase, say) when its plan is unchanged.
- Autosaves keep writing while the clock runs (unchanged behavior, now documented).

## v58 — Rules modules and items
- Rules modules (`content/rules/<kind>/<id>.json`): pieces of rules the GM writes and sheet systems pick through `modules`. Kinds `effects` (the magic effect library) and `items`. Tools `rules_modules_list`, `rules_module_get`, `rules_module_validate`, `rules_module_save` (gm or coding). Each feature has an `enabled` switch.
- Items from the `items` module: tiers set by the theme (fantasy: Common, Well-made, High quality, Mastercrafted, Magic, Legendary, Unique; street: Stock, Tuned, Custom, Military, Prototype, Black market), bases, prefixes and suffixes with level tiers and exclusive groups, uniques, and generated rare names. Godot (`GMItems`) and Python (`items.py`) generate the same item from the same seed; `tests/fixtures/item_vectors.json` checks it.
- Equipment: the inventory component wears items in slots. Worn items become `item:<uid>` effects; on-hit affixes deal their damage after each blow.
- Identification: hidden tiers arrive unidentified, with affixes inactive. Characters identify by knowledge (sheets remember identified properties), by a skill check (one try per skill rank), or by magic (scrolls).
- Durability: blows wear weapons and the target's armor; skills lower the chance; broken items do nothing. Repair by kit and check, or by magic; the unbreakable affix stops wear.
- Loot tables can generate items; open-world loot caches give items at the item level of their region (farther and deeper is better). The raider loot table drops gear and supplies.
- Inventory screen (I) for the player; agent actions `equip`, `unequip`, `identify`, `repair`, `use_item`, and `gear` in agent state; GM tools `item_give` and `item_generate`. 252 MCP tools.
- Item lists in UI blueprints take an optional `color` per entry and keep their selection across refreshes.
- Fixed: the schedule planner reported errors for entities freed before its deferred call (regions unloading).

## v59 — Grid inventory
- Inventory rules modules (`content/rules/inventory/`): `grid_inventory` (fantasy, 40 by 16 cells at four cells per classic square) and `street_inventory`. Sheet systems name them in `modules.inventory`.
- Item shapes come from item art: each base names an `item_art` asset (new asset kind, governed like UI art), and its alpha channel is the item's mask. Items turn to any whole degree (`rotation: free`; also `right_angles` and `none`) as long as their art does not share a cell. `GMGrid` shapes items at any angle; `inventory.py` matches it unturned (`tests/fixtures/item_shapes.json`). 31 original item pictures drawn by `mcp_server/tools/make_item_art.py`, registered and approved through the asset pipeline.
- The inventory component's grid mode: first-fit placement, `place` with angles, worn items off the grid, bags that add a grid, plain-list mode kept for module `none`.
- Optional carry weight: capacity from the bearer's sheet; the `encumbrance` effect slows with load and stops movement past capacity.
- Containers: open-world loot caches are chests filled on first opening; fallen raiders leave corpses holding their gear and loot. `GMItems.transfer`, `fill_container`, `leave_corpse`.
- Screens: `inventory` rebuilt around grids, and a new `container` screen. New UI primitive `item_grid` (mouse, keys, and pad; drag between grids). Input actions `rotate_item_left` and `rotate_item_right`.
- Agents: `move_item`, `take`, `put`; their gear state shows places, fullness, load, speed, and containers within reach. MCP tool `item_shape`. 253 MCP tools.
- Pickup scenes carry a component host, so pickups and corpses can hold components.

## v60 — Every value is configurable
- Tuning registry (`content/tuning/defaults.json`): 290 gameplay values with type, limits, unit, and meaning, plus every component schema default as `components.<type>.<field>`. The GM overrides any of them per campaign (`content/tuning/campaigns/<campaign>.json`); the game reloads the file while it runs.
- `GMTuning` (static values, loaded on first use, so tools run with `--script` read them too) and the Python `tuning` module read the same files. The `GMTuningService` autoload polls the campaign file and serves the GM screen. The runtime's hard-coded distances, timings, chances, limits, and colors moved into the registry: agents, schedules, quests, clock, checkpoints, regions, worldgen layout, UI defaults, world map and item grid colors, items, inventory, appearance, pathfinding, feedback, canon, the Director, sheets, dice, input. Component fallbacks come from their schemas. The MCP server's own limits read the project's campaign values.
- Worldgen: road and river widths, coasts, building and landmark placement, room tries, and stair spacing are `worldgen.*` keys a world may override in its rules' `layout` block. Landmark shapes are now row layouts in `landmarks.shapes`.
- Tools: `tuning_list`, `tuning_set`, `tuning_reset`, and `entity_configure` (one live entity's component values, kept in its saved definition). 257 MCP tools.
- GM tuning screen (F10, debug builds): filter, read, set, and reset values in the running game.
- Tests: `test_tuning` keeps code and registry in step and fails on new magic numbers in runtime scripts (`tests/fixtures/literal_baseline.json`); `tuning_test` covers live overrides, refusals, component defaults, entity reconfiguration, and the screen.
- Fixed: campaign tuning changes made within the same second are no longer missed (the file is compared by content, not modification time).
- The tuning listener is a bound method, so an NPC-control test no longer reports an object leaked at exit.

## v61 — Server values are configurable
- The MCP server's hard-coded values moved into the tuning registry: 366 new keys, 656 in all.
  - `lore.*`: every rate, chance, size, and limit in the history simulation (births, deaths, marriages, growth, plague, famine, war, battles, peace, beasts, heroes, civil wars), plus quest-hook weights, lore memories, the Director's lore brief, and the world interview's tone presets. The bundled values reproduce the old worlds seed for seed.
  - `characters.*`: NPC generation (likes, fears, needs, age, voice), personality reading, brief sizes, and journal text lengths.
  - `agents.*`: event importance, inner life (calm, hurt, pain), model temperature, token limits, timeouts, voice limits, recall, and observation sizes.
  - `director.*`, `memory.*`: the Director's model call, observations, decisions, and memory recall weights.
  - `limits.*`: authoring limits for sheet systems, templates, quests, schedules, worldgen rules, creative services, skills, and ComfyUI.
  - `assets.*`: size limits per asset kind and content-match scoring.
- `lore_generate` and `npc_take_control` parameters left out take the campaign's values.
- `test_tuning` now counts numeric literals in server modules too (`literal_baseline.json`, keys `mcp_server/<module>.py`), and finds keys read with either quote.
- Removed the unused `characters.NOTE_LIMITS`; the history simulation's `SITE_CAP` and `DEFAULTS` became `site_cap()` and `defaults()`, read from tuning.
- The agent prompt states the limits it is held to (say length, voice range, notes per turn, opinion step) from tuning instead of fixed text.
- Fixed: the NPC-control test stops its voice clip before exit, so a clip still playing no longer reports a leaked playback.

## v62 — Corpse decay, the slice player's sheet, the last server values
- Corpses decay `inventory.corpse_decay_hours` game hours after the death, with their contents; emptied corpses go after `inventory.empty_corpse_minutes`. Removed corpses stay removed across region reloads and saves. Each corpse records its time of death (`died_at`, game minutes).
- The vertical slice player has a character sheet (`content/characters/player.json`) and an effects component, so its pack is the system's grid inventory and carry weight slows it. I opens the inventory and P the character sheet in the slice too; the status line shows how full the pack is.
- More values are configurable (685 keys): `sheets.*` holds the fallbacks for sheet systems that leave out pool sides, success threshold, check difficulty, skill rank cap, or attribute cap (Godot and Python read the same keys); `tools.*` holds MCP tool page sizes and caps used when the caller names none.

## v63 — Magic
- A `magic` rules module kind (docs/MAGIC.md). The resource takes any id and name (`mana`, "Mana", in the fantasy module) and is optional; its maximum and recovery are formulas. Schools tie effects to skills. Spell parameters are free: the GM names them, adds any number, and ties one each to value, duration, and area. Deliveries (self, touch, target bolt) and shapes (sphere, cone, line); saves with half or negate; concentration that damage can break; material components; spell levels and free tags. Cost, chance, failure cost, cooldown, and price are formulas; a failed cast still costs.
- Spellmaking: characters combine effects of spells they know at a spellmaker (an entity whose blueprint context lists the `spellmaking` service; settlement shopkeepers offer it) within the module's limits; the GM writes spells into a module (`spell_save`) and teaches or removes them (`spell_grant`).
- New effect kinds for spells: `change` (add to a tracker or a component field at once) and `event` (the game publishes `magic.effect`, and the GM or the Director decides what happens).
- `fantasy_magic`: Mana, four schools (destruction, alteration, restoration, mysticism, now skills of heroic_fantasy), 14 spells. Sages, priests, rangers, and rogues start with spells; so does the player (Firebolt, Mend Wounds).
- Playing: B opens the spellbook (cost, chance, Ready), Q or the right mouse button casts the ready spell toward the mouse, E near a spellmaker opens the spellmaker screen.
- Agents: actions `cast` and `make_spell`; their state shows the resource, spells with cost and chance, known effects, and spellmakers in reach.
- Tools: `spell_validate`, `spell_save`, `spell_preview`, `spell_grant` (261 tools).
- `magic.py` and `GMMagic` compute alike; `tests/fixtures/magic_vectors.json` keeps them in step. New suites: `test_magic.py` and `magic_test`.

## v64 — Layered gear
- Items modules gain a body map (docs/ITEMS.md, Worn gear): regions with hit weights, sided regions split left and right, layers from the skin out (under, clothing, padding, mail, armor, over in the fantasy module), side names, pairs, and hit locations.
- Worn pieces cover regions on a layer. Every piece is its own item: one boot, one gauntlet. Pieces on different layers stack over a region; a piece on the same layer replaces what was there.
- Paired pieces drop as matched pairs (same tier and properties, one uid each); `body.pairs.single_percent` of drops yield one side. Each piece wears, breaks, and equips alone.
- Hit locations: a physical blow strikes a region by weight; the armor of every intact piece there counts, and the outermost piece wears. With hit locations off, piece armor adds to the wearer's armor everywhere.
- Outfits: an inventory's `outfit` (and a template's) dresses a character on first appearance, piece by piece and side by side. The raider template wears random scraps: one boot, a glove, a loincloth.
- Fantasy bases: loincloth, linen shirt, trousers, leather glove and boot, gambeson, vambrace, gauntlet, pauldron, greave, sabaton, cloak, with new art. The helmets, leather armor, chain mail, and plate cuirass became layered pieces. `gloves` and `boots` are gone.
- `unequip` takes a uid as well as a slot; agents see each piece's layer, side, and regions.
- New suite: `gear_test`. `item_vectors.json` holds shared drops.

## v65 — d20 combat
- A `combat` rules module kind (docs/COMBAT.md); `heroic_fantasy` uses `d20_combat`. Each blow rolls 1d20 plus the attack formula of the weapon's style against armor class; natural 20 always hits, critically (dice doubled); natural 1 always misses. A hit then lands on a body region, where worn armor reduces it.
- Advantage and disadvantage: two rolls, the better or worse; any of each cancel. Every check takes `edge`.
- Proficiency: a bonus by level; archetypes list proficient saves, weapon categories, and armor categories. Untrained weapons add no proficiency; untrained armor gives disadvantage on attacks. Saves (`save: true`) add proficiency; spell saves and concentration are saves.
- Conditions: prone, frightened, poisoned, blinded, invisible, restrained, stunned, paralyzed. An effect naming a condition grants edges, stops actions, fails saves, makes melee hits critical, and takes the condition's modifiers. New `condition` effects and spells: Hold Person, Cause Fear, Thunderwave, Invisibility.
- Fantasy weapons have damage dice, styles, and categories; armor has armor class bonuses, Dexterity caps, and categories; new Shortbow (ranged). Creatures without sheets use the module's unsheeted armor class and attack bonus.
- Agents see their armor class, bonuses, saves, and conditions. Tool `combat_preview` (262 tools).
- `combat.py` and `GMCombatRules` compute alike (`combat_vectors.json`). New suites: `test_combat.py` and `combat_test`.

## v66 — Learning by doing and resting
- A `progression` rules module kind (docs/PROGRESSION.md), switchable: checks with a skill, blows (by weapon style), and cast spells (by school) add practice; enough practice raises the skill's rank, up to the system's maximum, with an experience award. `heroic_fantasy` uses `learn_by_doing`.
- A `rest` rules module kind, switchable: resting passes game hours one at a time and restores health and trackers (the magic resource included) by formula; a hostile within range prevents it; an interruption chance can cut it short; a long rest restores everything listed and clears lingering conditions. `heroic_fantasy` uses `fantasy_rest`.
- Z opens the rest screen (1, 4, or 8 hours, or until recovered). Agents: action `rest`; state `practice` and `rest`.
- Practice persists on the sheet (`exercise`). New suites: `test_progression.py` and `progression_test`.

## v67 — Alchemy, enchanting, infusing, and stacking
- A `crafting` rules module kind (docs/CRAFTING.md) with switchable alchemy, enchanting, and stacking. `heroic_fantasy` uses `fantasy_crafting` and gains the skills Alchemy and Enchanting.
- Generated content, frozen and editable: `crafting_generate` makes ingredients (names, effects, potencies, biomes; every effect brewable) and enchantment affix ladders, and appends them to the items module. The fantasy items carry 24 generated ingredients, a Potion base, and Arcane Dust.
- Alchemy: 2-3 ingredients that share effects brew potions or poisons by formula; GM recipes fix exact results. Characters learn ingredients by skill, eating, and brewing. Potions of one make stack; poisons coat weapons.
- Enchanting at an enchanter: bind a known effect to gear for reagents; disenchant magic items to learn effects and gain dust.
- Infusing: a potion's effects bind to gear. One item carries enchantments and infusions together.
- Stacking: the same crafted effect grows in layers up to a limit; fusing moves one item's crafted effects onto another.
- On-hit affixes now also carry lasting effects (poison, conditions) for `crafting.on_hit_duration`.
- H opens alchemy; N opens enchanting and infusing. Agents: `brew`, `coat`, `enchant`, `infuse`, `disenchant`, `fuse`, and a `crafting` state block. GM tools: `crafting_generate`, `brew_preview`, `enchant_preview`, `crafting_teach`.
- Inventory stacks merge by `stack_key` too. Item kinds `ingredient` and `material` need no slot.
- New suites: `test_crafting.py` and `crafting_test`, with `crafting_vectors.json` shared by both.

## v68 — No dead-end crafting inputs
- A crafting module's `min_uses` (2 in `fantasy_crafting`): every ingredient and the enchanting reagent needs that many uses (effects it brews, recipes, reagent duty). Saving a crafting or items module refuses a dead end and names it; generation rules must keep to it.
- Arcane Dust is now also an ingredient (Mana, Intellect) as well as the enchanting reagent.
- GM tool `crafting_audit`: each input's uses and any dead ends.

## v69 — Two recipes per ingredient
- A crafting module's `min_recipes` (2 in `fantasy_crafting`; 0 turns it off): every ingredient appears in at least that many recipes. Saves refuse a shortfall and name the ingredient.
- Recipe generation (`alchemy.recipe_generate`: size, reference skill and level, magnitude, duration, and value formulas, name words). `crafting_generate` what=recipes fills shortfalls; generated ingredients bring their own recipes, saved with them.
- `fantasy_crafting` gains 21 generated recipes (Witch's Bane, Pilgrim's Cordial...): each ingredient is now in 2 or 3. Recipes give 1.5 times the plain brew, so finding one pays.
- `crafting_audit` reports recipe counts and shortfalls.

## v70 — Tools and world actions
- Tools (docs/TOOLS.md): items with `functions` and skill `bonus`es; main-hand tools strike too. Formula names `tool_<function>`. A smith's hammer or whetstone repairs without a kit. 15 tools: hatchet, pickaxe, shovel, saw, smith's hammer, skinning knife, sickle, mortar and pestle, enchanter's stylus, lockpicks, tinderbox, torch, bedroll, rope, whetstone. Materials: log, branch, plank, stone, iron ore, nails.
- An `actions` rules module kind (`survival_actions`): world objects placed by biome in new regions (trees, stumps, deadfall, herb patches, rocks, ore veins, campfires) with uses, transformation, and regrowth on the game clock; 20 timed actions on objects, doors, corpses, the ground, and recipes, with tool functions, materials, fire, checks, yields, wear, and practice.
- Doors can be barricaded (and pried open) and picked; barricades block keys and paths.
- F opens the work screen: every action here, greyed with what is missing, and progress. Moving or getting hurt cancels work. Agents: action `work`, state `work`.
- Rest heals more by a fire and with camping gear; alchemy, enchanting, and repairs read tools.
- Every tool needs `tools.min_uses` uses (2); materials join the dead-end rule. `crafting_audit` lists tools too.
- Ingredient biomes now use the worldgen biome names, so foraging finds the right herbs.
- Doc fixes: on-hit effects, skills by use, tool count.

## v71 — Survival needs
- A `needs` rules module kind (docs/NEEDS.md), switchable: hunger, thirst, and fatigue rise with game time (faster while working) and pass levels that weaken (attribute modifiers, the new `exhausted` condition) and hurt. Resting lowers fatigue by formula (bedroll, fire). Player only by default; `applies_to: all` for everyone.
- Food items (`food` block): need amounts, spoilage on the game clock (fresh and old food stack apart), and sickness from raw or spoiled food. Raw and cooked meat and fish, jerky, berries (also an ingredient, with two generated recipes), dirty and clean water, herbal tea; waterskin and fishing rod tools.
- New actions: pick berries, fill water, fish, and at a fire cook, smoke jerky, boil water, and brew tea. Butchering also yields raw meat.
- The HUD shows needs. Agents see `needs`. The player starts with a kit from `player.json` (`kit`).

## v72 — Building
- A `construction` rules module kind (docs/BUILDING.md), switchable: 13 pieces built on the region grid (log, plank, and stone walls, windows, plank doors, fences, gates, floors, crates, beds, workbenches, enchanting tables, fire pits) with footprints, facing, hit points, materials, tools, skill, and time.
- Placement snaps to the grid with reasons when a piece does not fit. Blocking pieces stop bodies and paths, and navigation rebakes around them. Built doors are real doors (open, lock, pick, barricade). Crates are containers. Beds help rest (`near_bed`). Fire pits burn like campfires. Workbenches enable forging hatchets, pickaxes, and saws. Enchanting tables are enchanters.
- Actions on pieces: dismantle (salvage), repair, bash. Object targets may list several types.
- G opens the build list; build mode shows a green or red ghost; X turns it. Agents: action `build`, state `build`.
- Pieces ride in checkpoints with the regions. Materials consumed by pieces count toward the dead-end rule.

## v73 — Menus and rebindable controls
- A title screen (`scenes/main_menu.tscn`, now the main scene): Continue, the games in `content/ui/menu.json`, Load, Profiles, Settings, Controls, Quit (docs/MENUS.md).
- Escape pauses a game (the tree pauses; UI and input keep running) and backs out of menus. The pause menu: Resume, Save, Load, Settings, Controls, Quit to title, Quit. Load opens the scene each checkpoint was taken in.
- Settings from menu.json, saved in `user://settings.json`: volume per audio bus, fullscreen, vertical sync, interface size, needs on the HUD.
- Fully rebindable controls: every action (Godot's ui_* too), two keyboard-and-mouse slots and a controller slot, capture with conflict moves, clear, reset one or all; saved in `user://input_bindings.json` and applied at once. Steam Input keeps controller bindings in Steam's panel. `GMInput.key_text` gives prompts the current keys.

## v74 — Key combinations, per-profile controls, and current help text
- Key bindings may carry modifiers (`key:Ctrl+S`, `key:Shift+Alt+F5`): captured by holding modifiers on the controls screen; a modifier alone binds itself. A combination wins over the same key alone. actions.json accepts combinations too.
- Bindings and settings belong to the active profile (`user://profiles/<id>/`); switching profiles loads them. Settings with `"scope": "machine"` (fullscreen, vertical sync) stay with the computer.
- On-screen hints follow the current bindings: the scenario's controls line, the open world's status line, loot and spellbook prompts (`GMInput.hints`, `GMInput.key_text`).
- `docs/CONTROLS.md` lists every default binding, generated from actions.json (kept current by a test and by the input action tool). Docs name defaults as such and point to it.
