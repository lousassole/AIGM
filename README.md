# Godot Game Master MCP — Starter Foundation (v28)

A genre-agnostic, template-driven content pipeline for Godot 4.5+.

## Included

- Python MCP server using the official MCP Python SDK (`FastMCP`, stdio transport).
- Localhost TCP bridge between the MCP process and the Godot editor plugin.
- Godot 4 editor plugin and a generic `GameEntityResource` resource.
- JSON template inheritance, required-field checks, basic type/enum validation.
- JSON content storage plus optional `.tres` synchronization.
- Asset import and assignment helpers.
- Multi-model Creative Services hooks and user-controlled model registry with per-capability routing and pinned local-model setup plans.
- On-demand Skill System with bundled Hermes-inspired ComfyUI Creative Studio skill, safe skill package lifecycle, and expanded local ComfyUI MCP tools for hardware checks, setup guidance, workflow schema/dependency inspection, batch generation, WebSocket progress and safe Creative Services staging.
- Character profiles and verified checkpoints (see `docs/CHECKPOINTS.md`).
- Independent Agent Framework: profiles, entity assignments, control modes, capability-gated action requests, bounded memory, and Director instructions (see `mcp_server/AGENT_FRAMEWORK.md`).
- Declarative UI blueprints with role scoping and governed assets (see `docs/UI_BLUEPRINTS.md`).
- Steam Input first input layer with Godot fallback and a generated Steam manifest (see `docs/STEAM_INPUT.md`).
- Lore generator: a seeded history simulation with queryable facts, quest hooks, agent memories, and in-game books (see `docs/LORE.md`).
- Director memory palace with stemmed and optional semantic recall, per-wing readers, and checkpointed agent state (see `docs/DIRECTOR_MEMORY.md`). A DOX-style `AGENTS.md` tree guides coding agents.
- Director reasoning loop: Godot observations in, validated proposals out, memory recorded automatically (see `docs/DIRECTOR_BRAIN.md`).
- Retcons: GM-approved changes to the recorded past that witnesses, printed books, and the player's journal do not follow (see `docs/RETCONS.md`).
- NPCs cast from roles, driven by agents with moods, voices, and hearing; GM action queues; a player feedback channel to the GM (see `docs/NPC_AGENTS.md`, `docs/FEEDBACK.md`).
- Setup: `./setup.sh check` reports what a machine has; `./setup.sh` sets it up step by step with consent (see `docs/SETUP.md`).
- Appearance: a GM-curated pool of parts, colors, and proportions; looks for NPCs and the player; an in-game character creator whose looks players can offer to the pool (see `docs/APPEARANCE.md`).
- Characters: sheet systems with GM-chosen roll methods (4d6 drop lowest with a redistributable pool, arrays, point-buy), templates reviewed per campaign, an NPC pool, dice checks, effects, and living sheets agents play from and add to (see `docs/CHARACTERS.md`).
- World generation: seeded overworld chunks and dungeons with lockable doors and keys, navigation meshes across region seams, lore-placed settlements, ruins, and beast lairs, streamed around the player; regions freeze on first use (see `docs/WORLDGEN.md`, demo `scenes/open_world.tscn`).
- Rules modules: an effects library, Diablo-style items with affixes, tiers, identification, and durability, grid inventories with shapes from item art, spells with any-named resources, spellmaking, areas, saves, and concentration, d20 combat with armor class, advantage, proficiency, and conditions, skills learned by doing and resting, both switchable, alchemy, enchanting, and infusing with stackable effects and generated ingredients, tools with timed world actions, survival needs with food, cooking, and spoilage, and building on the grid (see `docs/RULES_MODULES.md`, `docs/ITEMS.md`, `docs/INVENTORY.md`, `docs/MAGIC.md`, `docs/COMBAT.md`, `docs/PROGRESSION.md`, `docs/CRAFTING.md`, `docs/TOOLS.md`, `docs/NEEDS.md`, `docs/BUILDING.md`). Every value is GM-configurable (see `docs/TUNING.md`).
- NPC movement: pathfinding around obstacles, agent steering, standing routines, and reusable autopilot macros (`content/macros/`).
- Example templates for items, weapons, characters, NPCs, enemies, terrain, vehicles, effects, and events.

## Architecture

```text
AI client -- MCP/stdio --> Python MCP server
                              |-- template engine + JSON content store
                              |-- asset importer
                              `-- localhost TCP --> Godot editor plugin
                                                    `-- .tres resources / editor operations
```

The Python server can create and validate content without the Godot editor running.
Godot-specific operations require the editor project to be open with the plugin enabled.

## Quick setup

Run `./setup.sh check` to see what the machine has, then `./setup.sh` to set it up. Every step shows its commands and asks first. See `docs/SETUP.md`. The manual steps below still work.

## Requirements

- Godot 4.5 or newer (4.x APIs are used; verify against your exact minor version).
- Python 3.10+.
- An MCP-compatible host.
- The `mcp` Python package.

## 1. Install the Godot project

Open `godot_project/` in Godot 4.5+.
Go to **Project > Project Settings > Plugins** and enable **Game Master Bridge**.

The plugin listens only on `127.0.0.1:8765`. It is intended for local development, not network exposure.

## 2. Install the MCP server

From the `mcp_server/` directory:

```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate

pip install -r requirements.txt
python server.py
```

The server uses stdio. Your MCP host should launch `server.py` as a subprocess.

Set `GODOT_GAME_MASTER_PROJECT` to the absolute path of `godot_project` if the server is not located in the supplied folder structure.

## 3. MCP host configuration example

Adapt this example to your MCP client's configuration format:

```json
{
  "mcpServers": {
    "godot-game-master": {
      "command": "python",
      "args": ["/ABSOLUTE/PATH/godot_game_master_starter/mcp_server/server.py"],
      "env": {
        "GODOT_GAME_MASTER_PROJECT": "/ABSOLUTE/PATH/godot_game_master_starter/godot_project"
      }
    }
  }
}
```

Use the Python interpreter from the virtual environment if your host does not inherit the environment where `mcp` was installed.

## 4. First test

With Godot open and the plugin enabled, ask your MCP client to:

1. `godot_ping`
2. `list_templates`
3. `create_entity` using `weapon` and a small JSON object, for example:

```json
{
  "name": "Stormglass",
  "description": "A blade that hums when lightning is near.",
  "damage": 12,
  "damage_type": "electric",
  "attack_speed": 1.1,
  "range": 1,
  "rarity": "rare"
}
```

The entity is saved as JSON under `godot_project/content/`. Then call `sync_entity_resource` with its returned ID to create a generic `.tres` resource through Godot.

## Storage conventions

- Templates: `godot_project/templates/<category>/<template_id>.json`
- Content: `godot_project/content/<category>/<entity_id>.json`
- Assets: `godot_project/assets/<category>/`
- Godot resources: `godot_project/generated_resources/<category>/<entity_id>.tres`

JSON is the canonical portable definition. `.tres` files are generated Godot-side representations. Keep the JSON as the source of truth in this starter.

## Template format

Templates may extend another template with `extends`. Fields support:
- `string`, `number`, `integer`, `boolean`, `object`, `array`, `enum`, `asset`, and `any`
- `required`, `default`, `description`
- `items` for array item types
- `options` for enums

Unknown fields are permitted by default (`allow_extra_fields: true`) to preserve genre-agnostic extensibility.

## Important limitations / next steps

This is a foundation, not a finished game framework. It deliberately does not assume a genre, tile system, or physics model.

Not yet implemented:
1. Path-finding for agent and GM `move` actions (agents already drive NPCs; see `docs/NPC_AGENTS.md`).
2. World Director reasoning backend.
3. Procedural world generation and region streaming.
4. Steam Workshop adapter, remote content discovery, and an executable-content sandbox.
5. Audio, authored animation, and visual editor tools.
6. Live ComfyUI testing and a CI workflow.

## Security notes

The TCP bridge binds to loopback only and accepts a small allowlist of commands. Do not expose it to a LAN or the internet. The `import_asset` tool reads a local path supplied by the MCP caller; only use it with files you trust. Add a project-level import allowlist before using this in an untrusted multi-user environment.


## Scene generation tools

With Godot open and the bridge enabled, the MCP also exposes:

- `create_entity_scene`: create a standalone 2D, 3D, or generic Node scene from a saved entity.
- `create_world_scene`: create a world scene and populate it with multiple saved entities and optional positions.
- `place_entity_in_scene`: add an entity to an existing `.tscn` scene while preserving existing scene content.

Generated entity nodes store canonical entity data in metadata (`game_entity_data`) and identifiers in `game_entity_id` / `game_template_id`. 2D scenes can load a `sprite` or `icon` texture from entity assets; 3D scenes can instance a `model` PackedScene asset. This is a generic scene adapter, not a genre-specific controller or combat implementation.

## Modular tilesets and level blueprints

Environments are assembled from reusable tile scenes instead of being stored as one monolithic dungeon entity. A tileset is a catalog of modular `.tscn` pieces; a blueprint is a grid layout that references tile IDs; generation instances those scenes into a new level scene.

### Suggested content layout

- `content/tilesets/<tileset_id>.json` — tile catalog, dimension, and grid-unit size
- `content/blueprints/<blueprint_id>.json` — grid cells and their tile IDs
- `scenes/blueprints/<scene_name>.tscn` — generated Godot scene

Each tile entry contains a unique `tile_id` and a `scene_path` pointing to a reusable Godot `PackedScene` (`res://... .tscn`). Optional tags, connector metadata, and weights are retained in the tileset definition for future procedural assembly and constraint solving.

### MCP tools

- `create_tileset(tileset_id, tiles, tile_size, dimension, description)` — register reusable 2D or 3D tile scenes.
- `get_tileset(tileset_id)` — retrieve a tileset definition.
- `create_blueprint(blueprint_id, tileset_id, cells, dimension, description, metadata)` — save a grid layout. Each cell has `x`, `y`, optional `z`, `tile_id`, and optional `rotation`, `flip_x`, `flip_y`, and `name`.
- `get_blueprint(blueprint_id)` — retrieve a blueprint.
- `generate_blueprint_scene(blueprint_id, scene_name)` — ask the running Godot editor bridge to instance the tiles and save a `.tscn`.

Example tile definition:

```json
{
  "tile_id": "stone_corridor",
  "scene_path": "res://scenes/tiles/stone_corridor.tscn",
  "tags": ["floor", "corridor"],
  "connectors": {"north": "open", "south": "open", "east": "wall", "west": "wall"},
  "weight": 1.0
}
```

Example blueprint cell:

```json
{"x": 2, "y": 1, "tile_id": "stone_corridor", "rotation": 90}
```

Coordinates are grid coordinates multiplied by the tileset's `tile_size`. The same blueprint model works for 2D and 3D. Connector metadata is stored but not yet automatically solved; procedural room/corridor generation and connector validation are a future layer. Generated blueprint scenes refuse to overwrite an existing scene path; choose a different `scene_name` to preserve prior work.

## Hierarchical prefab blueprints and circular-reference protection

The project now supports a second blueprint form intended for reusable prefabs and composed environments. It is distinct from the original grid/tile blueprint format.

New MCP tools:
- `create_prefab_blueprint(blueprint_id, definition)` — creates a reusable blueprint with `children`, typed `references`, `components`, `parameters`, and `metadata`.
- `update_prefab_blueprint(blueprint_id, updates)` — applies edits transactionally and increments the version only when validation succeeds.
- `validate_blueprint_graph(blueprint_id="")` — checks all blueprints or the reachable dependency subgraph for cycles and missing blueprint references.
- `get_blueprint_dependencies(blueprint_id)` — reports direct and transitive dependencies.

A prefab blueprint definition can look like:

```json
{
  "description": "A reusable goblin barracks",
  "children": [
    { "blueprint_id": "stone_room", "instance_name": "main_room", "transform": { "position": [0, 0, 0] } }
  ],
  "references": [
    { "resource_type": "loot_table", "target": "goblin_armory_loot", "selection": { "mode": "weighted_random" } },
    { "resource_type": "model_list", "target": "barracks_furniture" },
    { "resource_type": "texture_list", "target": "dungeon_stone" }
  ],
  "parameters": {
    "difficulty": { "type": "float", "default": 1.0, "min": 0.5, "max": 3.0 }
  },
  "components": [],
  "metadata": { "tags": ["dungeon", "goblin"] }
}
```

Blueprint inheritance (`extends`), child blueprint links, and typed references with `resource_type: "blueprint"` are all treated as dependency edges. The registry rejects direct and indirect cycles, reports the cycle path, and rejects missing blueprint dependencies. Shared dependencies are allowed. Updates are validated before writing, so a rejected update leaves the saved file unchanged. Runtime generation should still retain a visited-set/depth guard as defense against manually edited or corrupted files.

Non-blueprint references such as loot tables, texture/model/audio/material/entity lists are stored as typed references and are intentionally not traversed by the blueprint-cycle detector. If those resource types later gain their own dependency semantics, they should receive their own graph validation rules.

**Compatibility:** the existing `create_blueprint` / `generate_blueprint_scene` grid-and-tiles workflow remains available. Use `create_prefab_blueprint` for hierarchical prefab composition.

## Universal Resource Registry

The Resource Registry gives reusable project data a stable identity independent of its storage format. A registered resource can be a JSON definition, Godot `.tres` resource, `.tscn` scene, imported asset, collection, or custom resource type. Resource types are open-ended; the starter does not hard-code a fixed list of game genres or asset categories.

Registry records are stored at `godot_project/content/registry/resources/<resource_type>/<resource_id>.json`. IDs are globally unique across resource types. Each record includes `resource_id`, `resource_type`, `source_kind`, `path`, `version`, `description`, `metadata`, `tags`, and typed `references`. The record is a manifest; the actual asset or Godot resource remains at its `res://` path.

### Registry MCP tools

- `register_resource(resource_id, resource_type, source_kind, path, metadata, tags, description)` — register a reusable resource. `source_kind` is `json`, `godot_resource`, `scene`, `asset`, `collection`, or `custom`.
- `get_resource(resource_id, resource_type="")` — retrieve a resource manifest.
- `list_resources(resource_type="", tag="", query="")` — filter registered resources.
- `update_resource(resource_id, updates, resource_type="")` — update metadata/path/tags and increment the version. Resource identity and source kind are immutable.
- `resolve_resource_reference(resource_type, target)` — resolve an ID and enforce the expected type.
- `validate_resource_references(blueprint_id)` — check a prefab blueprint's non-blueprint typed references against the registry.

Example registration:

```json
{
  "resource_id": "dungeon_stone_textures",
  "resource_type": "texture_list",
  "source_kind": "collection",
  "path": "res://assets/environments/dungeon_stone/",
  "description": "Texture variations for underground stone environments",
  "tags": ["dungeon", "stone", "environment"],
  "metadata": { "selection": "weighted_random" }
}
```

A prefab blueprint can reference it with `{ "resource_type": "texture_list", "target": "dungeon_stone_textures" }`. References are checked by exact type as well as ID, preventing a texture-list reference from accidentally resolving to a model collection. Register resources before validating blueprints that use them. The registry currently tracks identity and metadata; it does not yet import/parse every resource format or automatically instantiate every registered resource type.


## Resource Collections and Selection Engine

Collections are reusable, typed lists of resources registered in the Universal Resource Registry. They can represent texture/model/audio lists, material palettes, enemy pools, loot pools, or any custom resource type. Collection entries carry an optional weight, tags, and entry-level metadata. Creating a collection validates every referenced resource before saving and registers the collection itself as a `resource_collection` resource.

### Collection MCP tools

- `create_resource_collection(collection_id, entries, description, tags, selection_defaults)` — create a collection. Each entry requires `resource_id` and `resource_type`; optional fields are `weight`, `tags`, and `metadata`.
- `get_resource_collection(collection_id)` — retrieve the collection definition.
- `update_resource_collection(collection_id, entries, selection_defaults, description, tags)` — validate all proposed references before saving and increment the collection version.
- `select_collection_resources(collection_id, mode, count, resource_type, required_tags, excluded_tags, metadata_equals, seed, fixed_ids)` — select eligible resources using selection rules.

Supported selection modes:

- `fixed`: select explicit `fixed_ids`.
- `random`: uniform random selection without replacement.
- `weighted_random`: weighted selection without replacement. A string `seed` makes the result reproducible.
- `sequential`: cycle through eligible entries, persisting a per-collection cursor.
- `rule_based`: return the highest-weight eligible entries, with ID as a stable tie-breaker.
- `ai_selected`: return the highest-weight eligible candidates for an AI caller to make the final contextual choice.

Filters combine entry and registered-resource tags. `required_tags` must all be present, `excluded_tags` must be absent, and `metadata_equals` compares against merged resource/entry metadata. The selector returns resource IDs, types, versions, and paths rather than copying resource payloads into the blueprint.

Example collection entries:

```json
[
  {"resource_id": "granite_wall_a", "resource_type": "texture", "weight": 5, "tags": ["stone", "dungeon"]},
  {"resource_id": "granite_wall_b", "resource_type": "texture", "weight": 2, "tags": ["stone", "dungeon", "damaged"]}
]
```

Example selection request: `select_collection_resources(collection_id="dungeon_walls", mode="weighted_random", count=3, resource_type="texture", required_tags=["stone", "dungeon"], excluded_tags=["damaged"], seed="crypt-level-01")`.

Selection is without replacement within a single call. Sequential mode advances its saved cursor only when it returns selected entries. Random modes should always be given an explicit seed when reproducibility matters (for saved worlds, multiplayer synchronization, or debugging). `ai_selected` does not invoke another model; it exposes eligible candidates to the connected AI Game Master.


## Runtime behavior components (v8)

The project now includes a data-driven component schema library under
`godot_project/component_schemas/`. Built-in schemas cover `health`, `movement`,
`inventory`, `combat`, `interaction`, `ai_behavior`, `dialogue`, and `trigger`.
Components are attached to entity JSON definitions and remain engine-neutral;
they describe gameplay capabilities without forcing a particular genre or
runtime implementation.

New MCP tools:
- `list_component_types`
- `register_component_type`
- `validate_component`
- `attach_entity_component`
- `detach_entity_component`
- `list_entity_components`
- `validate_entity_components`

Component values are schema-validated before attachment. Custom component types
can be registered without modifying server code. These are data definitions,
not yet executable Godot scripts: a later runtime-adapter milestone will map
component types to Godot Nodes/Resources and connect them to signals and physics.

## Godot Runtime Adapters (v9 milestone)

The runtime adapter layer turns engine-neutral entity component definitions into executable Godot nodes. The adapters live in `godot_project/addons/game_master/runtime/` and are loaded by `GMEntityRuntime`.

Built-in adapters:

- `health`: health state, armor mitigation, damage/healing, health-change and death signals.
- `movement`: movement helpers for `CharacterBody2D`, `CharacterBody3D`, `Node2D`, and `Node3D`, plus jumping for character bodies.
- `inventory`: slot/weight capacity, item add/remove, and inventory change signals.
- `combat`: attack range/cooldown checks and damage application to a target's `RuntimeComponents/health` adapter.
- `interaction`: range-checked interaction requests and interaction signals.
- `ai_behavior`: behavior state and target state with change signals. It is an integration point, not a full navigation/perception brain yet.
- `dialogue`: dialogue resource request signal and repeat policy. A dialogue graph/player must be supplied by the game.
- `trigger`: typed activation, once-only policy, and trigger signal. A scene Area node or caller must invoke `activate()`.

### Runtime setup

Attach `GMEntityRuntime` as a child of an entity node and call:

```gdscript
var errors := $RuntimeComponents.configure_from_entity(entity_json)
if not errors.is_empty():
    push_error("Runtime component setup failed: %s" % errors)
```

The runtime manager creates one adapter node per component definition, initializes it with the entity as its owner, and forwards adapter events through `component_event(component_id, event_name, payload)`. Components can be retrieved with `get_component(component_id)` or `get_component_by_type(component_type)`. Call `clear_components()` when rebuilding an entity's runtime configuration.

The MCP tool `get_runtime_adapter_catalog` lists installed adapters. `build_entity_runtime_manifest(entity_id, category="", strict=true)` validates an entity's components and writes a portable manifest under `content/runtime_manifests/`. Strict mode rejects custom component types until a runtime adapter is registered for them.

### Extension contract

Custom adapters should extend `gm_runtime_component.gd`, implement `initialize(owner_entity, values)`, and optionally override `shutdown()`. Emit gameplay events through `emit_event(event_name, payload)` rather than depending directly on another component's script. This keeps adapters loosely coupled and lets a game-specific system subscribe to the entity runtime's event stream.

The runtime adapters are initial gameplay primitives, not a complete game framework. AI navigation/perception, dialogue graph execution, animation integration, collision-driven triggers, multiplayer authority/replication, and editor-side scene wiring remain game-specific follow-on work.

### Validation

Run the portable checks with:

```bash
python -m unittest discover -s mcp_server/tests -v
python -m py_compile mcp_server/server.py
```

The Python checks verify schema-to-adapter coverage and adapter catalog integrity. Actual GDScript parsing and runtime behavior must still be smoke-tested in Godot 4.5+.

## Runtime gameplay integration (v10)

The runtime adapter layer now includes three additional adapters:

- `navigation`: drives `NavigationAgent2D` or `NavigationAgent3D` when present. Add the matching agent node as a child of the entity and place it within a baked `NavigationRegion2D` or `NavigationRegion3D`.
- `perception`: periodically scans nodes in a configured scene-tree group, filters by range, and optionally performs a physics ray query for line of sight. Add eligible targets to the configured group (default: `actors`). Physics bodies/colliders should be configured on collision layers that the ray query can detect.
- `player_controller`: reads configurable InputMap actions and delegates movement/jump requests to the entity's `movement` component. Default actions are `move_left`, `move_right`, `move_up`, `move_down`, and `jump`; define these in Project Settings > Input Map. The adapter safely ignores missing actions.

The interaction adapter now honors its `requires_line_of_sight` setting with a 2D or 3D physics ray query. The movement adapter uses XY input for 2D entities and XZ input for 3D entities.

### Runtime setup notes

1. Add a `RuntimeComponents` child to an entity and attach `GMEntityRuntime` as its script.
2. Call `configure_from_entity(entity_definition)` after the entity is in the scene tree.
3. For navigation, add the appropriate NavigationAgent node and ensure a navigation map is active and baked.
4. For perception, add target entities to the configured group and ensure the physics world is configured for ray queries.
5. For player control, define the requested InputMap actions and attach both `movement` and `player_controller` components.

These adapters provide the integration layer, not a complete game controller or navigation bake pipeline. Project-specific input bindings, collision masks, navigation meshes, animation, and movement tuning remain game configuration.


## v11: Event-driven gameplay framework

The runtime now includes a shared event bus and reusable gameplay adapters for factions, collision combat, quests, and AI state machines. The event bus is registered as the `GMEvents` autoload in `project.godot`. Components publish events through `GMRuntimeComponent.emit_event`; payloads are copied and enriched with `entity_path` and `component`. Consumers can connect to `GMEvents.event_published`. A bounded in-memory event history is available for debugging (not persistence or replay).

### Factions and relationships

Add a `faction` component with `faction_id` and a `relationships` map, for example `{ "raiders": "hostile", "townsfolk": "friendly" }`. `relation_to(other_entity)` returns `friendly`, `hostile`, `neutral`, or `unknown`. Unspecified factions are neutral; equal faction IDs are friendly. This component is used by hitboxes when `faction_filter` is enabled.

### Hitboxes and hurtboxes

Add `hitbox` and/or `hurtbox` components to entity definitions. The entity scene must contain an `Area2D` or `Area3D` child at the configured `area_path` (defaults: `HitboxArea` / `HurtboxArea`), with collision shapes and appropriate collision layer/mask settings. Hitboxes listen for area/body overlap and apply damage once per target until `reset_hits()` is called. When a target has a hurtbox component, its `receive_damage` method is used; otherwise the health component is called directly. The `combat` adapter also uses hurtboxes and, when the attacker has a faction component, enforces its `targeting` relation (`hostile` by default; use `any` to bypass relation filtering). Hurtbox `invulnerable` blocks damage. The adapters do not create collision shapes or choose project-specific layers/masks for you.

### Quests and objectives

A `quest` component accepts an `objectives` array. Each objective has `id`, `event`, optional `target` (default 1), and optional exact-match `filter` dictionary. Matching global events increment progress; objective and quest completion emit component events and signals. Quest progress is runtime-only in this milestone; save/load persistence is a future layer.

### AI state machines

A `state_machine` component defines `initial_state`, a `states` object, and `transitions`. Each transition uses `from`, `event`, `to`, and optional exact-match `filter`. State actions currently support `navigate_to_target`, `stop_navigation`, `attack_target`, and `interact_target`. Target defaults to the first currently perceived target (`target_path: "perceived"`); an absolute scene-tree path may also be supplied. Configure perception, navigation, combat, and interaction components on the same entity as needed. The state machine is deliberately event-driven and data-defined, not a built-in tactical planner.

### Example component definitions

```json
{
  "components": [
    {"type": "faction", "values": {"faction_id": "guards", "relationships": {"bandits": "hostile"}}},
    {"type": "health", "values": {"max_health": 100}},
    {"type": "hurtbox", "values": {"area_path": "HurtboxArea"}},
    {"type": "quest", "values": {"objectives": [{"id": "defeat_bandits", "event": "died", "target": 3, "filter": {"component": "health"}}]}},
    {"type": "state_machine", "values": {
      "initial_state": "patrol",
      "states": {"patrol": {"action": {"type": "stop_navigation"}}, "chase": {"action": {"type": "navigate_to_target"}}, "attack": {"action": {"type": "attack_target"}}},
      "transitions": [{"from": "patrol", "event": "target_detected", "to": "chase"}, {"from": "chase", "event": "destination_reached", "to": "attack"}]
    }}
  ]
}
```

Events are broadcast globally within the running game. Quest objectives intentionally observe the global stream and should use filters to distinguish event sources; AI state machines automatically ignore events emitted by other entities. Event history, quest progress, and state are not yet serialized. Collision-driven combat requires actual scene-level physics configuration and should be tested in both 2D and 3D in the Godot editor.


## v12 — persistence and playable integration scene

The project now includes a small end-to-end 2D gameplay scene at `res://scenes/gameplay_test.tscn`, configured as the project startup scene. Run the Godot project to try it: move with WASD or arrow keys, attack with Space when close to the raider, save with K, and reload with L. The scene creates its demo entities and configures their runtime components in code; it is intended as an integration smoke test, not a finished game level.

### Save/load service

`GMSaves` is registered as an autoload and exposes `save_game(slot := "quick")` and `load_game(slot := "quick")`. Save files are written under `user://saves/<slot>.json`. Nodes are persisted only when they are in the `gm_persistent` group and have a unique `gm_save_id` metadata value. Current snapshots include Node2D/Node3D transforms and runtime state for health, inventory, quest objectives, faction identity, and AI state-machine state. Components can extend `GMRuntimeComponent.capture_state()` and `restore_state()` for custom persistence.

Load restores matching persistent nodes already present in the active scene. It does not yet recreate deleted/spawned entities, serialize arbitrary Resources or external files, or migrate older save formats. Keep save IDs stable and unique within a scene. The demo uses `demo_player` and `demo_raider`.

The save manager emits `save_completed`, `load_completed`, `save_failed`, and `load_failed` signals. The service validates the JSON and format version before applying a snapshot. For production games, add a migration strategy and consider atomic temp-file replacement, platform-specific backup policy, and validation of user-editable save contents.

### v12 validation notes

Python-side tests cover persistence hooks, save-manager registration, and the demo scene wiring. Godot is not installed in the build environment, so open the project in Godot 4.5+ and run the main scene to validate GDScript parsing and actual input/save/load behavior.

## Persistent world lifecycle (v13)

`GMWorld` is an autoload service for runtime entity lifecycle. Use it to instance saved entity scenes, assign stable persistent IDs, retain entity definitions and blueprint provenance, and track entity-to-entity references:

```gdscript
var guard := GMWorld.spawn_entity(
    "res://scenes/guard.tscn",
    $Actors,
    "guard_north_gate",
    guard_entity_definition,
    {"blueprint_id": "north_gate_guard_post", "instance_id": "north_gate_01", "seed": 412},
    {"home_anchor": "north_gate_anchor", "quest": "quest_clear_the_gate"}
)

# Later, mark it as destroyed so that it stays absent after loading:
GMWorld.despawn_entity("guard_north_gate")
```

Runtime-spawned entities are automatically added to `gm_persistent` and store `gm_save_id`, `gm_scene_path`, `gm_entity_definition`, `gm_blueprint_context`, and `gm_entity_refs` metadata. Existing scene-authored entities can participate by joining `gm_persistent` and assigning a unique `gm_save_id` metadata value. Duplicate IDs are rejected by the spawn service.

Save format v2 records runtime-spawned entities, parent paths, 2D/3D transforms, component state, blueprint provenance, stable references, and destroyed-ID tombstones. Loading removes runtime-spawned entities that are absent from the save, removes tombstoned entities, reconstructs missing runtime instances from their saved `PackedScene` paths, and restores their component/transform state. Entity references are checked after reconstruction; unresolved targets emit `GMWorld.world_restore_warning` rather than silently being rewritten.

Version 1 saves are migrated in memory when loaded. They remain compatible as static-scene snapshots; they cannot reconstruct runtime entities that were never recorded in the old format. Keep scene paths stable or provide your own migration layer when moving/renaming entity scenes. Parent-path fallbacks restore under the scene root and emit a warning.

The save system expects the target scene and any required static parent containers to exist before loading. Blueprint context is retained as provenance and parameters; blueprint expansion itself is still performed by the project's blueprint assembly/generation workflow, not implicitly re-run by save loading. This avoids unexpectedly rerolling random/weighted blueprint selections during restoration.

## Playable vertical slice (v14)

The default main scene is the title screen (`res://scenes/main_menu.tscn`, v73; docs/MENUS.md), which starts the open world or this sample. Escape pauses; controls are rebindable. To open the sample directly, run `res://scenes/vertical_slice.tscn` (F6 in the editor).

Default controls (all rebindable; the full list is docs/CONTROLS.md, and on-screen hints follow the player's own keys):
- **WASD / Arrow keys** — move
- **Space** — attack the hostile guard
- **E** — collect the guard's loot after defeating it
- **K** — save to `user://saves/vertical_slice.json`
- **L** — restore that save

The sample assembles a player from runtime components, reads the hierarchical `content/blueprints/raider_camp.json` composition to place the guard, and spawns that guard from `content/blueprints/guard_patrol.json`. The guard patrols two waypoints, detects the player, pursues, attacks, and returns to its home position when the player escapes. The guard uses faction relationships, group/range perception, a state machine, movement, combat, and health. The player has health, movement, inventory, faction, combat, and a two-step quest. Guard loot is selected from `content/loot_tables/raider_guard_loot.json` using the deterministic `GMLootTable` helper. Spawned guard and loot nodes are managed by `GMWorld`; the save manager persists their scene paths, stable IDs, blueprint provenance, transforms, destruction tombstones, component state, and pickup item metadata.

The sample is deliberately a compact 2D integration proof, not a finished game. It uses direct Node2D movement for the guard rather than a baked NavigationRegion, and it demonstrates a single guard encounter rather than a full multi-region world. The reusable navigation component remains available for projects with configured NavigationAgent2D/3D and baked navigation maps.

### Verification status

Python tests validate MCP-side structure and definitions. Two headless Godot tests cover the engine side: `tests/checkpoint_test.tscn` (profiles and checkpoints) and `tests/smoke_test.tscn`. The smoke test drives the vertical slice through spawn, combat, loot, quest completion, save, rebuild, and load. It passes on Godot 4.5-stable. It does not render frames or judge input feel, so still play the slice in the editor.

### Running the tests

```bash
./run_tests.sh                      # Python suite
GODOT=/path/to/godot ./run_tests.sh # Python suite plus headless Godot smoke test
```

Install dev dependencies with `pip install -r mcp_server/requirements.txt -r mcp_server/requirements-dev.txt`. Keep `mcp` below 2.0; version 2 removed `FastMCP`.

## World Director (v15 foundation)

The World Director is a separate autoload (`GMDirector`) above the event bus, agents, and world simulation. It observes `GMEvents`, keeps a bounded observation history, can produce template-driven announcements, exposes permission-gated action requests, and supports a GM override switch. The default profile is `godot_project/content/director_profiles/default_director.json`.

The initial runtime is deliberately deterministic: it does **not** pretend to contain an LLM or autonomous reasoning backend. Personality currently configures profile metadata and presentation; model-backed reasoning, audience/channel delivery, agent orchestration, and persistent Director memory are later milestones. World-changing permissions default off.

MCP profile tools: `list_director_profiles`, `get_director_profile`, and `create_director_profile`. Profile IDs are safe path segments; permission keys are validated and values must be booleans.

For Godot use, access the autoload as `GMDirector`. Subscribe to `announcement_created`, `director_action_requested`, and `director_action_rejected`. Route any accepted action into the appropriate validated runtime service; do not treat a Director request as permission to mutate the scene tree directly.

See `docs/GDD.md` for the living design specification and the World Director authority model.

## Community content packages (v16 foundation)

The project includes a platform-independent local package workflow. It does not require Steam:

- Create portable `.gmpackage` archives from project-relative files.
- Validate manifest metadata, declared file lists, hashes, JSON, archive paths, and size limits.
- Install packages locally as inactive/untrusted content.
- Search/list installed packages and inspect dependency status.
- Uninstall packages only when no other installed package depends on that version.

See `mcp_server/COMMUNITY_CONTENT.md` for the package format and safety model. Packages are written to `exports/community_packages/` and install under `godot_project/content/community_packages/` when using the default project root. The MCP tools are `workshop_create_package`, `workshop_validate_package`, `workshop_install`, `workshop_list_installed`, `workshop_search`, `workshop_get_dependencies`, and `workshop_uninstall`.

**Important:** installation does not activate content or execute scripts. Steam Workshop publishing, remote discovery, package activation/sandboxing, and full semantic version resolution are not implemented in this milestone.


## Community content trust workflow

Community packages install inactive and untrusted. Use `workshop_inspect_package` to review metadata, license, dependencies, files, and integrity. Then use `workshop_set_package_trust_state` with `approve_activate`, `disable`, or `quarantine`. Approval rechecks file hashes and JSON and requires dependencies to be satisfied. It never executes bundled scripts or binaries; activation is currently package-manager metadata and does not auto-import content into a running world.

### Curated community collections (v18)
Community package collections live in `godot_project/content/community_collections/` and reference package IDs/version ranges without copying assets. See `examples/ashen_kingdom.collection.json`. The resolver checks installed dependency closure, version compatibility, cycles, and trust/activation readiness, then returns a GM review plan. It does not download, activate, execute, or import content. See `mcp_server/COMMUNITY_CONTENT.md` for the supported version syntax and MCP tools.

## Playing the Raider Camp
Open `godot_project/project.godot` in Godot 4.5+ and run the project. The default scene is the Raider Camp vertical slice.

- **WASD / Arrow keys:** move
- **Space:** melee attack when close to the raider
- **E:** collect dropped loot when nearby
- **K:** save the encounter
- **L:** load the saved encounter

The scene uses the shared runtime component system for movement, combat, health, inventory, factions, quests, guard perception/state behavior, seeded loot, and persistence. Its current art is drawn in GDScript as a lightweight placeholder presentation layer.


### AI-assisted community content discovery (v20)
Use `workshop_recommend_content` with a Game Genesis Profile and optional query to rank locally installed packages with explainable matches and compatibility/trust warnings. Use `workshop_explain_content_match` to inspect why a specific package matches. This initial engine is deterministic metadata ranking over the local package catalog and curated collections—not model-backed semantic reasoning—and never installs or activates recommendations.


## Game Genesis Intake (v21)
Start a new project with `genesis_start_interview`, then call `genesis_get_next_question` and `genesis_answer_question` one turn at a time. Use `genesis_add_follow_up_question` to insert an adaptive clarification after a parent question, and `genesis_skip_question` to leave a topic unresolved, `genesis_revise_decision` to change an earlier choice with history preserved, and `genesis_finalize_profile` to prepare a reviewable profile. For Prompt-to-Game, call `genesis_start_from_prompt` with the original prompt and the AI-orchestrator's structured profile interpretation; the same schema is used and only missing core questions are asked. `genesis_get_profile` retrieves the full profile.

The interview is approximately 20 questions and intentionally conversational. Answers may be confirmed or marked as assumptions. Finalization is not approval to generate or overwrite game content.


## Multi-model creative services

See [`mcp_server/CREATIVE_SERVICES.md`](mcp_server/CREATIVE_SERVICES.md) for provider setup, supported capabilities, MCP tools, adapter integration, job lifecycle, artifact review, and provenance. The included manual handoff adapter prepares requests for external services; live vendor API clients are added as trusted local adapters.

## User-controlled models

See `mcp_server/MODEL_CONFIGURATION.md` for configuring local/hosted models, assigning capability-specific routes, and preparing an explicitly approved local-model setup plan. The MCP tools store endpoint metadata and setup plans only. `./setup.sh` is the one place that can install a model server or download a model, and only after showing each command and getting a yes.


## Skill System (v24)

See [`mcp_server/SKILLS.md`](mcp_server/SKILLS.md). Use `skills_list` to discover skills, `skills_get` to load instructions on demand, and `skills_set_enabled` to enable/disable them. The bundled ComfyUI skill uses `comfyui_status`, `comfyui_get_node_info`, `comfyui_submit_workflow`, and `comfyui_get_history`. Workflows must be API-format JSON under `godot_project/workflows/`; this first adapter connects to local loopback ComfyUI only. Installing a skill never executes its scripts.


### Hermes Skill Ecosystem (v26)

A curated catalog of 52 Hermes Agent skills can be previewed and imported individually or through four recommended bundles: Game Art Studio, Worldbuilding Studio, Local AI Lab, and GM Development Toolkit. Imports are pinned to upstream commits, remain disabled pending per-skill license and instruction review, and never execute scripts. See `mcp_server/HERMES_SKILLS.md`.
