# World generation and region streaming

The world is a grid of square regions. `GMRegions` streams them around a focus node (usually the player): the 3x3 regions around it load, and regions more than two away unload. Each region is an overworld chunk, a dungeon, or sea. Dungeons and caves may lead down to levels below.

## Generation
`GMRegionGenerator` builds one region from the world seed, the region coordinates, and `content/worldgen/rules.json`. The same inputs always give the same region.

- **Biome:** coherent noise over region coordinates picks the biome, so neighbors tend to match. Each biome claims a noise range; the ranges must cover -1 to 1 without gaps. A biome marked `terrain_only` has no range; terrain picks it (see Terrain).
- **Kind:** `dungeon_chance` per biome. The start region is always overworld.
- **Overworld:** scatter obstacles (trees, rocks) with counts and spacing. A two-cell cross stays clear through the middle; it becomes a visible road only where a road or a street runs.
- **Dungeon:** rooms that never touch, chained by L-shaped corridors. Where a corridor enters a room there is a door.
- **Locks and keys:** `dungeon.locked_door_chance` locks doors, but never one that would cut the entrances apart. A dungeon with a locked door also holds one `key_blueprint` pickup, reachable without passing a locked door.
- **Lore:** with `lore.enabled` and an active lore world (`content/lore/worlds/<id>/worldmap.json`, written by the lore tools), the start region sits on the first standing civilization's capital, and each region covers `map_units_per_region` of the lore map. A living site makes a settlement: overworld, with `settlement_encounters` that carry the site's civilization as faction (`$civ`, `$civ_name`). A ruined site becomes a dungeon (`ruin_dungeon_chance`). A living beast's lair becomes a dungeon holding the beast (`beast_encounter`, with `$beast_name`, `$beast_kind`, and component `overrides`). The manifest keeps the lore it was made from, and `place_name` names the place.
- **Settlements:** see the next section.
- **Roads:** the lore map lists roads between standing sites (`lore_api.roads`: the shortest network that joins them). `GMRegions` traces each road across regions, east or west first, then north or south, and tells each region which edges its road leaves by. A region on a road shows the road and is never a dungeon.
- **Seams:** every region has four entrances at its edge midpoints, and they always connect. Neighbors therefore always join.
- **Placement:** encounter and loot entries `{blueprint, count: [min, max], where: open | room | near_wall, min_spacing}`. Spawns go only on cells reachable from the entrances, at least four cells from any entrance. A blueprint needs `metadata.runtime_scene`.
- **Retries:** an attempt that fails to connect is retried with a new stream, up to 8 times.

## Terrain
`rules.terrain` adds elevation, sea, coasts, and rivers. Without it, every region is dry land.

- **Elevation:** coherent noise over region coordinates (`scale`), in -1 to 1.
- **Sea:** a region below `sea_level` is sea: water from edge to edge, no entrances, nothing in it.
- **Land kept dry:** the start area (`keep_land` regions around the start), lore sites, beast lairs, and road regions are never sea.
- **Coasts:** a land region beside the sea has 3 cells of water and 2 cells of beach along that edge. It has no entrance there. Neighbors compute the same terrain, so coasts always face real sea.
- **Mountains:** at or above `mountain_level`, `mountain_biome` (`highlands` in the starter) replaces the noise biome.
- **Rivers:** a region above `river_source_level` is a source by `river_chance`. A river steps to the lowest neighboring region while that is lower, for at most `max_river` regions. It ends at the sea or in a pond. In a region it is a 2-cell band beside the road cross, from each river edge to the middle. Where the band meets the cross there is a bridge, so all entrances still connect. A region with a river is never a dungeon.
- Each region checks every source within `max_river` regions, so a river always continues across a seam.

## Landmarks
`rules.landmarks` places one landmark in some open-country regions (`chance`; never in settlements or the start region). Each kind has a `shape`, `names`, a `weight`, a wall `color`, an optional `floor_color`, and its own `encounters` and `loot`, placed near it.

| Shape | What it is |
| --- | --- |
| `ring` | Eight standing stones around a clearing. |
| `shrine` | An altar on a paved square. |
| `camp` | Three tents and a fire; the starter's camps hold raiders. |
| `cave` | A rock mound with stairs down in front, to `levels_below` levels. |

The manifest's `landmark` holds `{id, kind, name, rect}`. Agents see it in `nearby` (`region.landmark`).

## Levels below
- A dungeon region has `dungeon.levels_below` levels under it (a random count in the range). Its stairs down stand in the room farthest from the way in. A cave has its kind's `levels_below`.
- A level is a closed dungeon floor under the same region, with the key `r_<x>_<y>_d<depth>`. `GMRegionGenerator.generate_level` builds it; it is frozen like any region.
- Each level has stairs up in its first room, and stairs down in its farthest room unless it is the lowest. Levels use the dungeon tables plus `deep_encounters`; the lowest adds `bottom_loot`. Doors lock as on the surface, with a key on the same level.
- `GMRegions.use_stairs(id, actor)`: only the player (the streaming focus) takes stairs, within `door_reach`. Going down unloads the surface (its entities are stashed) and loads only the level. Going up streams the surface again. The player arrives on an open cell beside the stairs.
- `GMRegions.level_depth` and `level_coord` say where the player is; `key_at(point)` gives the key of the region or level holding a point. Checkpoints and slot saves keep the level.
- Event `region.stairs` carries `region`, `from_depth`, and `depth`. Agents see `stairs` in `nearby`.

## World map
Screen `world_map` (key **M**, action `open_map`) draws the visited surface regions within 6 regions of the player: ground colors, sea, coasts, rivers, roads, named settlements, landmarks, dungeons, and stairs. Unvisited regions stay dark. `GMRegions.map_data(radius)` returns the same data; `map_legend()` names the place and counts explored regions. The map reads earlier sessions' visited manifests once per world.

## Settlements
`rules.settlement` defines towns. A settlement stands on a living lore site, on the start region when `start_settlement` is true, and on other regions by `wild_chance` (a hamlet named from `names`).

- **Streets:** the full road cross, drawn to all four edges.
- **Buildings:** `buildings: [min, max]` of the weighted `kinds` (house, tavern, shop, watch house in the starter). Each kind has a `size` in cells (walls included), a `weight`, an optional `max` per settlement, and a `name` (`$site_name` works). A building is a wall ring around a floor with one door on the side that faces its street. A clear cell separates buildings from each other and from the street.
- **Residents:** each kind lists its people as `{role, template, count}`; `street` lists people outside. The manifest holds one slot per person: `{id, role, template, building, home, work, position, blueprint, scene, name, appearance, npc}`. `home` and `work` are building ids for daily routines (docs/TIME_AND_SCHEDULES.md). People inside a building stand on its floor and walk between two floor points.
- **Looks:** when a region is generated, `GMRegions` gives each slot a random look from the parts that fit its template's `appearance_tags` (else the campaign's filter). The look is frozen with the manifest.
- **Characters:** `region_populate` (GM only) fills the slots of unvisited regions with characters generated from the slot templates. Each character gets a sheet and joins the campaign pool, approved. The slot then spawns as that character: its name, its sheet component, and its look. The template must be approved for the campaign; other slots stay empty and are reported. An empty slot spawns the fallback blueprint (`townsperson`, or the template's own blueprint) wearing the slot look.
- **Agents:** `npc_cast_from_pool` with the slot id as `entity_id` puts an agent in a resident.
- **What agents see:** `nearby` reports the building an entity stands in (`region.building`) and each person's `role`. `GMRegions.building_at(point)` answers the same question in code.

Workflow: generate lore, pregenerate the regions around the start, approve the resident templates, run `region_populate`, then play.

## Frozen manifests
The first time a region is needed, its manifest is written to `content/regions/<world_id>/<key>.json` (key `r_<x>_<y>`). From then on the manifest is the region. Changing the rules or the generator never changes a region that exists. Visiting marks a manifest `visited`.

- `region_discard` deletes an unvisited manifest so the region regenerates under the current rules. Visited regions are refused: what players saw stays, the same rule as the lore books. Change visited places through retcons.
- `region_pregenerate` freezes regions ahead of play through headless Godot (`GODOT` must point at the binary).
- Checkpoints never snapshot manifests.

## Doors
- Closed doors block bodies. Locked doors also block path planning (grid and navigation mesh).
- A locked door names its key: `key_<x>_<y>` (or `key_<x>_<y>_d<depth>` on a level). The region's key spawn carries the same `key_id`; picking it up gives an item whose `opens` is that key. Only that key locks or unlocks the region's doors. Doors frozen by generator 4 or earlier name no key and open to any key.
- `GMRegions.use_door(id, verb, actor)`: `open`, `close`, `toggle`, `lock`, `unlock`. The actor must stand within `door_reach` (56 px). Locks need a key: an inventory item whose `id` or `kind` is `key`. A door will not close on someone standing in it.
- NPCs plan through closed, unlocked doors and open them on the way: agent and GM moves, routines, macros, and component AI alike.
- Events: `door.opened`, `door.closed`, `door.locked`, `door.unlocked` with `door`, `region`, and `actor`.
- Door changes ride in checkpoints and slot saves with the region data.

## Navigation
Each loaded region bakes a `NavigationRegion2D` from its walls, its neighbors' walls near the seam, and locked doors. The bake rectangle is the region grown by the agent radius (12 px), so edges meet flush and paths cross seams. `GMAgents.find_path` prefers this mesh once the navigation map has synced, and falls back to the grid pathfinder. Unlocking or locking a door rebakes its region.

## Streaming and entity state
- Loading a region builds its ground, wall collision, and doorways, registers its walls with `GMAgents.pathfinder`, and spawns its entities. Pathfinder bounds follow the loaded regions.
- Spawned entities carry `region` (their home) in their blueprint context. A state machine's home and patrol points are set to the spawn point.
- Unloading stashes the entities standing in the region, wherever they came from: region entities and avatars spawned into the world. Each record (transform and component state) waits in the stash of the region where it stood. Loading a region spawns its own entities, except those stashed elsewhere, and brings back its visitors. Nothing is duplicated.
- Once a second, any entity that walked out of every loaded region goes to the stash of the region it reached.
- A destroyed entity (`GMWorld.despawn_entity`) stays destroyed: killed raiders and taken loot do not come back.
- The checkpoint provider `regions` (last in order, after `entities`) and the slot-save extra keep the loaded set and the stash.
- `region.loaded` events carry `region`, `biome`, `kind`, and `first_visit`, so the Director sees exploration.

## Demo
`scenes/open_world.tscn` streams world `open_world` with seed 4242. Walk, attack raiders, walk over loot and keys, use doors and stairs with E, open the map with M, save with K, and load with L.

## MCP tools
`worldgen_rules_get`, `worldgen_rules_validate`, `worldgen_rules_save` (gm or coding role), `region_list` (with settlement, building, road, and resident counts), `region_get`, `region_preview` (text map: `~` water, `=` road, `D` door, `>` and `<` stairs, `R` resident, then the buildings, landmark, stairs, and people), `region_discard` (gm role, unvisited only), `region_pregenerate` (up to 400 regions per run), `region_populate` (gm role).

## Limits
- 2D top-down only. Regions are square grids; walls are rectangles.
- NPC bodies are plain `Node2D`. The movement component shape-casts a circle (`collision_radius`, default 10 px) against the world layer (layer 16: region walls, water, closed doors) and slides along what it hits. NPCs do not collide with each other or with the player.
- Terrain works per region: a coast is a straight edge, a river a straight band, and there is no climate or moisture. Lore does not place itself by terrain; terrain bends around lore instead.
- Roads are straight segments along region edges, not curves. A settlement always has four streets.
- Buildings have one room and one floor. Doors of buildings never lock.
- Only the player takes stairs. NPCs and agents stay on their floor, and a lair's beast stays on the surface.
- The world map shows the surface only, not levels.
- Residents are generated people without schedules: they stay near their spot. A populated resident is not cast until the GM casts an agent.
- Manifests live under `res://content`, like the other runtime folders. An exported build needs `region_root` pointed at `user://`.

## Layout values
Road and river widths, coast and beach depths, building spacing and margins, landmark and room tries, corridor widths, stair spacing, and noise octaves are `worldgen.*` tuning keys (docs/TUNING.md). A world's `rules.json` may override any of them in its `layout` block. Landmark shapes are rows in `landmarks.shapes`: `#` wall, `S` stairs down, anything else open; a kind names its shape.
