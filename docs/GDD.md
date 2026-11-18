# Godot Game Master — Living Game Design Document

**Engine:** Godot 4.5+ · **Interface:** Python MCP server (stdio) + Godot editor plugin · **Storage:** canonical JSON + Godot Resources/scenes

## 1. Vision
Build a genre-agnostic framework for creating, populating, running, and preserving worlds inhabited by entities and independent AI agents, with a configurable AI World Director orchestrating the experience. The human GM retains ultimate authority.

## 2. Guiding principles
- Genre-agnostic, modular, data-driven, composable, persistent.
- JSON is canonical for definitions; `.tres` and `.tscn` provide native Godot integration.
- AI requests actions through validated capabilities; no unrestricted engine access.
- All major systems expose MCP operations and editor/runtime inspection where appropriate.

## 3. Entity and component model
Entities represent characters, NPCs, enemies, creatures, items, weapons, terrain, vehicles, effects, events, and custom types. Optional components provide health, movement, inventory, combat, interaction, dialogue, perception, navigation, player control, factions, hitboxes/hurtboxes, quests, and state machines. Components communicate through a unified event bus.

## 4. Hierarchical blueprints and resources
Blueprints are reusable compositions, not monolithic dungeons. They may contain entities, prefabs, nested blueprints, resource references, collections, loot tables, textures, models, audio, materials, and custom resource types. References support fixed, random, weighted, sequential, rule-based, and AI-selected modes with tags, parameters, and deterministic seeds. Definitions are separate from instances; manifests preserve source versions, selections, parameters, children, transforms, and seeds. Dependency graphs must be DAGs: reject cycles at edit/save time and guard recursion at generation time.

## 5. Runtime gameplay framework
- Unified event bus with event names, payloads, source metadata, and bounded history.
- Factions and configurable friendly/hostile/neutral relationships.
- Collision-driven 2D/3D hitboxes and hurtboxes.
- Event-driven quests with sequential, parallel, conditional, optional, and branching objectives.
- Data-driven AI state machines coordinating perception, navigation, combat, and interaction.

## 6. Independent Agent Framework
An agent is an independent intelligence that can inhabit an entity. An entity can exist without an agent; an agent can exist without an entity. Agents may inhabit player roleplay characters, friendly/neutral/hostile NPCs, animals, monsters, bosses, or custom entities. Agent profiles define identity, personality, background, motivations, goals, communication style, risk tolerance, reasoning configuration, and memory policy. Assignment records bind agent IDs to stable entity IDs and control modes: autonomous, GM-directed, player-controlled, or scripted. Agents act only through capabilities exposed by the inhabited entity's components (movement, combat, dialogue, interaction, inventory, abilities, social/quest actions). Memories distinguish immediate context, working memory, and persistent long-term experience; memories remain agent-owned when an agent is transferred. GM tools should create, assign, unassign, transfer, instruct, inspect, update, suspend, and resume agents.

### Implementation (v27)
`agent_framework.py` stores profiles, assignments, memory, inboxes, and action logs under `content/agents/`. A profile defines identity, personality, background, motivations, goals, communication style, risk tolerance, a reasoning capability route, and a memory policy. An assignment binds one agent to one stable entity ID with a control mode; an agent without an assignment remains valid. Capabilities derive from the components of the inhabited entity's definition (for example `combat` exposes `attack`). Control mode gates each request: autonomous accepts, gm_directed holds for GM approval, player_controlled and scripted reject. The module records decisions and never executes them. World Director instructions require the Director profile's `issue_agent_instruction` permission and arrive as advisory inbox items. Since v41, `agent_runtime.py` and the `GMAgents` autoload carry out accepted requests on the NPC, agents answer players in character, and the GM can take direct control when necessary (`docs/NPC_AGENTS.md`).

## 7. The World Director
The World Director is a persistent, configurable AI intelligence above individual agents and entities. It orchestrates the overall experience but does not replace the GM, agents, or world simulation.

### Responsibilities
- Observe structured world events and maintain a bounded, inspectable world-awareness stream.
- Coordinate global events, dynamic challenges, encounter proposals, quest/objective proposals, progression, achievements, rewards, pacing, and scenario rules.
- Broadcast announcements to configurable audiences/channels with priorities and delivery methods.
- Coordinate agent groups and issue instructions without silently overriding agent identity, memory, goals, or autonomy.
- Monitor regions, important entities, factions, quests, player progression, and agent activity through structured state and event subscriptions—not conversational memory alone.

### Personality and presentation
Director profiles configure identity, tone, humor, demeanor, vocabulary, broadcast style, and attitude. Personality changes presentation, not authoritative game rules. Multiple profiles are supported. The Director may be theatrical, sarcastic, clinical, mysterious, or friendly, but must have an original identity and implementation.

### Authority and permissions
The human GM retains ultimate authority. Director capabilities are permission-gated. World-changing actions are requests/proposals routed through validated runtime interfaces. GM override can suspend Director actions; the GM can disable responsibilities, inspect decisions, change profiles, and replace or suspend the Director. Default permissions follow least privilege; destructive world modification is disabled unless explicitly authorized.

### Architectural placement
The Director is a separate subsystem integrated with MCP, the event bus, agent framework, quest/faction systems, world generation, progression, and persistence. Its initial implementation provides profile loading, event observation, template-driven broadcasts, permission-gated action requests, GM override, and state inspection. A language-model reasoning backend is a later integration, not assumed by the base runtime.

## 8. Procedural world generation
Support recursive blueprint instantiation, parameter inheritance, constraint-based placement, rooms/corridors/doors, terrain, encounter and loot placement, seeded generation, navigation-region generation/baking, and region streaming/unloading. Store manifests so generation can be reproduced without rerolling choices on load.

### Implementation (v45)
Godot generates seeded regions (overworld chunks and dungeon floors) and streams them around the player. Each manifest is frozen on first use and never regenerates. Python tools author and validate the rules, preview and discard unvisited regions, and pregenerate through headless Godot. v46 adds doors with locks and keys, per-region navigation meshes, path-following component AI, the interact action and nearby awareness for agents, and lore-placed sites and lairs. Nested blueprint placement inside rooms and lore-driven climate remain future work. See WORLDGEN.md.

## 9. Persistence
Save stable entity IDs, spawned/destroyed lifecycle, transforms, component state, blueprint provenance, references, factions, quests, inventory, agent assignments and memories, Director profile/state as configured, AI state, and generation manifests. Use versioned saves and migrations. Reconstruct dynamic entities, resolve references after load, and preserve unloaded regions.

## 10. Asset/resource management
Support 2D and 3D textures, sprites, models, scenes, materials, audio, animations, effects, fonts, and custom resources. Collections support tags, metadata, filters, weighted choices, and deterministic selection.

## 11. Godot editor and MCP integration
The editor plugin/bridge supports entity inspection, component and blueprint editing, resource browsing, agent and Director management, quest/world inspection, generation, and runtime state. MCP exposes corresponding authoring, validation, and management tools. Local bridge binds only to localhost.

## 12. Roadmap
1. Foundation: MCP server, plugin bridge, entities, schemas.
2. Components and runtime adapters.
3. Hierarchical blueprints, collections, DAG validation.
4. Gameplay framework: events, factions, combat, quests, state machines.
5. Persistence: entity lifecycle, references, migrations.
6. Playable vertical slice.
7. Agent framework: independent profiles, assignments, capabilities, memory, control modes. (v27: MCP-side. v41: engine-side runtime, agent dialogue, and GM direct control; see NPC_AGENTS.md.)
8. World Director: profiles, event awareness, broadcasts, permissions, GM override; then reasoning/backend integration.
9. Game Genesis Interview and versioned Game Genesis Profile.
10. Procedural generation and region streaming. (v45: seeded regions, frozen manifests, streaming with entity stash; see WORLDGEN.md.)
11. Community Content Manager: package format, validation, local registry, dependencies, import/export.
12. Curated collections, Steam Workshop adapter, publishing and remote discovery.
13. Visual editor tools, AI-assisted discovery, advanced simulation.



## 13. Game Genesis Interview
The Game Genesis Interview is the guided starting point for a new project. It uses an adaptive, conversational sequence (approximately 20 questions, one at a time) to establish the game's concept, genre/setting, art direction, camera/presentation, gameplay loops, combat/conflict, progression, world simulation, narrative freedom, and AI configuration. It records confirmed decisions, assumptions, contradictions, and unresolved questions; users may revise, skip, or enter advanced configuration.

The interview produces a versioned Game Genesis Profile. A Prompt-to-Game path parses a large initial prompt into the same profile and asks only about material gaps or ambiguities. Both paths feed the same downstream project-generation pipeline. The profile can guide initial templates, components, resource collections, blueprint libraries, procedural rules, agent profiles, quests, World Director settings, and asset requirements. It is a specification for GM review—not permission to generate or overwrite an entire game. Profiles remain editable and versioned; existing world content is never silently replaced. Art direction can later be reviewed through generated mood boards before asset production. Gameplay loops are represented as reusable structured sequences that can coexist and interact.

### Intake implementation (v21)
The first implementation provides a 20-question, open-ended guided interview asked one question per turn, with AI-authored adaptive follow-ups inserted when an answer needs clarification or deeper exploration. It covers premise, player role, genre, setting, tone, art direction, visual complexity, palette/atmosphere, camera, presentation mode, primary and secondary gameplay loops, conflict, challenge/failure, progression, world simulation, factions/relationships, narrative structure, player freedom, and agent/Director behavior. Answers are stored as confirmed decisions or explicitly marked assumptions; skipped questions remain unresolved. The profile includes a decision log, unresolved-question list, source/mode metadata, and profile version. Decisions can be revised with history preserved.

Prompt-to-Game uses the same profile schema: the calling AI supplies a structured interpretation of the initial prompt, and the intake system asks only unanswered core questions. Natural-language parsing is intentionally the responsibility of the AI orchestrator, not a falsely deterministic local parser. Profiles can be finalized for GM review with unresolved gaps visible. Finalization never authorizes generation, imports, or changes to existing game content. MCP tools cover start/get/answer/skip/revise/finalize for both intake paths.

## 6a. Characters (v47)
Sheet systems define attributes, generation, skills, archetypes, trackers, derived formulas, the mapping to runtime components, and check rules. Templates are drafted by any authoring role (agents included) and approved by the GM per campaign with hash-pinned approval; generated characters enter a campaign's pool the same way. Each character carries Dwarf Fortress-level detail. Cast characters play from living sheets split into files by writer: the sheet with overrides, facts, and significant memories (GM and Director), the body as the game reports it, and append-only logs for the agent's notes, thoughts, and activity. Dice checks resolve in Godot (agents' `attempt`, game code) and in Python (GM, Director). See CHARACTERS.md.

## 6b. Appearance (v48)
The GM curates a pool of parts, palettes, and proportion morphs. Looks built from approved parts dress generated NPCs, cast characters, and the player. An in-game character creator stores the player's character and can offer looks to the pool for GM review. Pre-drawn art enters as approved image assets; morphs name blend shapes for 3D games. See APPEARANCE.md.

## 14. Community Content Manager and Workshop Publishing
Community content is an optional, platform-independent subsystem. Steam Workshop is the first planned provider, accessed through a dedicated adapter; the core package format and local registry must work without Steam. Shareable content includes 2D/3D assets, audio, animations, entities, components, hierarchical blueprints, loot tables, encounters, quests, agent profiles, World Director profiles, and themed packs.

### Package format and local lifecycle
A standardized, versioned package contains a unique ID/version, title, description, author/attribution, categories/tags, assets and structured definitions, dependencies/version constraints, Godot/framework compatibility, required components/resources, previews/documentation/changelog, and license/permission metadata. Packages are portable and must not assume local paths or Steam identity.

The local lifecycle supports validation, installation, indexing, inspection, update, and uninstall. Installed content is discoverable by resource collections and blueprint references. GM approval, activation, disablement, and removal are independent of download/subscription state. Updates must preserve user modifications and report dependents and changes before approval; no silent overwrite or deletion.

### Discovery and curated collections
AI-assisted discovery may recommend packages based on the Game Genesis Profile, genre, setting, art direction, tags, and technical constraints; explain compatibility and mismatches; identify dependencies; and suggest alternatives or collections. Recommendations are advisory and require GM approval. Curated collections reference packages rather than duplicate them, support compatible version constraints, resolve dependencies, and report conflicts and update changes.

### Trust and safety
All user-generated content is untrusted until validated. Validation covers manifests, schemas, file types/sizes/paths, compatibility, references, dependency graphs, and archive integrity. Reject path traversal, unsafe archives, malformed definitions, invalid references, blueprint cycles, and recursion hazards. Scripts and scenes must not execute merely because a package is installed; activation requires explicit review and a constrained capability model. Preserve provenance and attribution, and provide quarantine, disable, and uninstall controls. Publishing must show the exact contents, previews, license, and visibility before explicit confirmation. Private saves, player data, secrets, and unrelated assets are excluded by default.

### Publishing providers and MCP surface
A provider adapter isolates platform-specific search, item retrieval, subscribe/install, update, publish, and unsubscribe operations. Steam Workshop is the first provider; future providers may be added without changing package semantics. Planned MCP operations include search/get item, subscribe/install/uninstall, list installed, validate/create package, publish/update item, dependency inspection, and collection management. Account access, external publication, and other irreversible operations require explicit user approval.

### Trust review and activation lifecycle
Installation never implies trust or activation. Every installed package begins `untrusted` and inactive. The GM can inspect its metadata, license, compatibility declarations, dependencies, file inventory, script/binary presence, and integrity status before making a decision. Explicit approval can mark a package `approved` and activate its content only after installed-file hashes/JSON are rechecked and all declared dependencies are satisfied. A package can be disabled without losing approval, or quarantined to force it inactive and mark it `quarantined`. Re-activation after quarantine requires another explicit approval action. Trust changes are recorded in a local history with an optional GM reason. The current activation flag is package-manager lifecycle metadata; it does not yet auto-import assets into a running world or execute package content.

Approval is not code execution: scripts and binaries remain inert. This lifecycle governs content eligibility/visibility only; a future sandbox and capability model is required before any executable community code can run. The MCP surface exposes `workshop_inspect_package` and `workshop_set_package_trust_state` with `approve_activate`, `disable`, and `quarantine` actions.

### Initial implementation boundary
The local-only package milestone now includes standardized `.gmpackage` archives, manifest and SHA-256 validation, safe path/size checks, JSON validation, staging-based installation, local search, dependency inspection, dependency-aware uninstall, explicit trust review, activation gating, disablement, and quarantine. Steam integration, remote discovery, semantic version solving, conflict resolution, executable-content sandboxing, curated collections, and AI recommendations follow later.

## 15. Guiding architectural rule
**Everything should be modular, composable, persistent, and accessible to the Game Master.** Entities define what exists; components define what they can do; blueprints define how content is assembled; resources define what is available; agents define who makes local decisions; the World Director orchestrates the experience; community packages make content portable; and the GM remains the ultimate authority.

## 16. Curated Community Collections and Dependency Resolution
Curated collections are versioned manifests that reference community package IDs and compatible version constraints; they never duplicate package payloads. Entries may be required or optional and may carry a semantic role such as environment, blueprint, creature, agent, quest, loot, Director profile, or audio. The collection manifest preserves author, description, tags, and collection-level attribution notes while every package retains its own license and provenance.

The local resolver computes dependency closure from installed package manifests, supports semantic `X.Y.Z` versions and `*`, exact, caret (`^`), tilde (`~`), and comma-separated comparison constraints, and reports missing dependencies, incompatible installed versions, conflicting transitive constraints, and dependency cycles. It selects a deterministic highest installed compatible version where possible. Trust and activation are separate gates: a technically resolved collection is not ready for GM review if any required package is untrusted, quarantined, or inactive.

Resolution is advisory and produces a plan only. It does not download packages, activate them, overwrite content, or load content into a running world. Collection revision comparison reports added, removed, and changed package references and always requires GM approval before a revision is saved/applied. The initial MCP surface provides create/list/get, resolve, and compare-update operations. Remote discovery, download orchestration, one-click activation, and runtime import remain later integrations.

## 17. Playable Raider Camp Vertical Slice (v19)
The starter encounter is now presented as a playable top-down game scene rather than a debug diagram. The player is a `CharacterBody2D` with a collision shape and a presentation child; movement and combat still route through reusable runtime components. The scene includes a hand-drawn camp environment, player vitality and inventory HUD, quest objective progress, guard health feedback, melee swing and damage feedback, and a bobbing loot pickup. The encounter continues to use the existing guard perception/state machine, seeded loot table, quest event bus, world lifecycle, and save manager. This is a focused 2D gameplay slice, not yet a content-complete game: art is procedural placeholder drawing, audio and authored animation assets are still future work, and a headless smoke test (v27) verifies spawn, combat, loot, quest completion, and save/load on Godot 4.5. Rendering and input feel still need in-editor review.


## 18. AI-Assisted Community Content Discovery (v20)
The first discovery milestone provides explainable, deterministic recommendations over the locally installed community-package catalog. It compares package titles, descriptions, tags, and categories against free-text intent and a Game Genesis Profile, including genre, setting, art direction, gameplay loops, and other structured profile values. Results expose matched terms, recommendation scores, declared dependencies, trust/activation state, and compatibility checks where the profile supplies Godot/framework versions and supported components.

Discovery is advisory: it does not install, activate, execute, or import content. Untrusted and inactive packages are explicitly flagged and can be excluded from results. The initial implementation is metadata ranking, not semantic model reasoning, and searches only locally installed packages; remote providers, embedding/vector search, and model-generated explanations remain future work. Curated collections are also ranked as cohesive bundles using their own metadata and any installed member-package metadata. MCP tools are `workshop_recommend_content` and `workshop_explain_content_match`. The GM remains responsible for inspecting and approving every package.


## 19. Game Genesis Intake Implementation (v21)
The `game_genesis` module implements a persistent interview session and versioned profile store under `content/game_genesis/`. Guided intake asks one open-ended question at a time across 20 core decisions. Prompt-to-Game seeds the same schema from a structured interpretation supplied by the calling AI and asks only missing questions. Answers are classified as confirmed or assumed; skipped items remain unresolved. Decision revisions increment profile versions and append a history entry. Finalization creates a GM-review-ready specification while explicitly reporting that generation is not authorized and existing content is untouched. The system is an intake/specification layer only; it does not generate scenes, assets, mechanics, or overwrite project content.


## 20. Multi-Model Creative Services
The Game Master integrates with external creative models through a provider-agnostic, capability-based orchestration layer. Capabilities include image generation/editing, textures, sprites, concept art, 3D models, music, sound effects, voice/audio performances, text-to-speech, and speech transcription. Providers are registered with capability/model metadata and a trusted local adapter. API secrets are never stored in project JSON; integrations obtain credentials from environment variables or an external secret manager.

Generation requests are persistent asynchronous jobs with explicit lifecycle states, provider job references, progress/history, cancellation, and artifact records. Provider adapters are trusted local code and are never loaded from untrusted community packages. A provider-neutral manual handoff adapter is available when no live integration exists. Returned artifacts enter a constrained incoming directory, are checked for path traversal, symlinks, media-type mismatch, and size limits, then await explicit GM review. Approval imports the asset and writes provenance metadata; it does not automatically attach the asset to entities or activate it in a running world. Provenance includes prompts, model/provider, settings, and an unverified-by-default license status. The GM must verify usage and redistribution rights.

### User-Controlled Model Ecosystem
- The GM can bring local or hosted models and assign them independently to reasoning, World Director, agent dialogue, image, 3D, audio, TTS, and transcription capabilities.
- Provider endpoints are registered separately from capability routes. Local endpoints are restricted to loopback addresses; hosted endpoints must use HTTPS.
- Credentials are supplied through environment variables and are never written to project configuration.
- Recommended local model setup is manifest-driven and must pin a revision, HTTPS source, SHA-256 digest, license, declared size, runtime, and capabilities.
- Model downloads and runtime installation require explicit GM approval and license acceptance. A future trusted installer must validate checksums, hardware requirements, runtime compatibility, and license details before fetching weights.
- The project does not require a single vendor or a single moderation policy. Model choice remains user-controlled within applicable law, licenses, and service terms.
- No model weights are downloaded and no model code is executed by the v23 setup-plan implementation.

## 21. Extensible Skill System (v24)
The Game Master uses an on-demand Skill System to package specialized procedural knowledge, references, workflow templates, and optional helper assets independently of models and tools. A skill declares capabilities, MCP tool dependencies, external dependencies, version, compatibility, provenance, and license metadata. Its `SKILL.md` is loaded only when relevant; references are retrieved selectively. Skills can be bundled or installed from community packages, enabled/disabled independently, updated, and removed when user-installed.

Skills compose rather than hard-code providers. A character-creation skill may invoke a concept-art skill, which invokes a ComfyUI workflow and a selected image model. The orchestrator checks skill availability, dependencies, model routing, and tool permissions. Agents and the World Director may use skills only within their assigned capabilities and GM-configured permissions.

Installation is not execution. External skill packages are untrusted by default and undergo archive/path/symlink/size/manifest validation. Scripts, custom nodes, subprocesses, filesystem access, and network access require separate explicit permissions and, eventually, sandboxing. Skill instructions cannot grant themselves permissions or bypass MCP tool validation. Upstream source, authors, version, and license are preserved for adapted skills.

### ComfyUI Creative Studio
The first bundled skill adapts the operational structure and workflow guidance of the Hermes Agent ComfyUI skill (upstream version 5.1.0, MIT; author attribution and source path are included in the skill package). It is a Game Master-specific adaptation, not a bundled copy of upstream executable scripts. It provides local ComfyUI health checks, node metadata inspection, API-format workflow submission, and history retrieval through bounded MCP tools. The initial adapter permits loopback HTTP only and restricts workflows to the project's `workflows/` directory. It does not install ComfyUI, custom nodes, or model weights. Hosted Comfy Cloud, setup automation, hardware diagnostics, model/node dependency resolution, batch execution, and WebSocket progress are future work.

### Initial Skill Manager implementation
The first implementation supports listing bundled/installed skills, on-demand instruction/reference retrieval, enable/disable, local archive installation, and uninstall of user-installed skills. External archive installation requires explicit approval, validates archive safety and package structure, and leaves the skill disabled. Enabling a skill only makes its instructions available to the orchestrator; scripts remain inert. MCP tools are documented in `mcp_server/SKILLS.md`.


### ComfyUI Skill Production Workflows (v25)

The bundled Hermes-inspired ComfyUI skill includes: (1) host hardware inspection and non-executing platform setup guidance; (2) API-format workflow schema and editable-parameter extraction; (3) live-server node/model-choice dependency checks; (4) bounded batch variation generation with explicit input overrides and seed sweeps; (5) optional WebSocket progress observation; and (6) safe output staging into Creative Services incoming artifacts. Staged results require the existing Creative Services lifecycle and explicit GM approval before import. Hardware checks report the MCP host and may not describe a remote user's desktop. Custom-node installs, model downloads, shell commands and setup changes remain separate explicit-approval operations.

## 22. Hermes Skill Ecosystem Integration (v26)

The Skill Manager exposes a curated 52-skill catalog based on Hermes Agent's official optional-skills catalog. It prioritizes game art, creative production, worldbuilding, local inference, RAG/vision, MCP development, research, and software engineering. Four recommended bundles group common workflows. Skills are previewed before import; imports are pinned to an exact upstream commit, preserve source files under `upstream/`, and receive a Game Master adapter entrypoint. Each import remains disabled until the GM reviews and accepts its license and separately approves its instructions. Scripts and external operations remain inert and require independent permissions. See `mcp_server/HERMES_SKILLS.md`.
