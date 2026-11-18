# Tuning

Every gameplay value is data the GM can change. No distance, timing, chance, size, limit, or color lives in code.

## Where values live
| Kind of value | Where | How the GM changes it |
| --- | --- | --- |
| Engine-wide values: reach, hearing, timings, limits, UI colors, worldgen layout | `content/tuning/defaults.json` (the registry), overridden per campaign in `content/tuning/campaigns/<campaign>.json` | `tuning_set`, `tuning_reset`, or the GM screen (F10, debug builds) |
| Component defaults (movement speed, health, attack) | `component_schemas/<type>.json`; overridden per campaign as `components.<type>.<field>` | `tuning_set` |
| One entity's own values (this chest's grid, this guard's speed) | the entity's definition, saved with it | `entity_configure` |
| Rules: item tiers, affixes, bag sizes, pack and chest grids, carry-weight formulas, routines, quests | rules modules and content (docs/RULES_MODULES.md, docs/ITEMS.md, docs/INVENTORY.md) | `rules_module_save` and the other content tools |
| One world's generator layout | `content/worldgen/rules.json` `layout` block, over the `worldgen.*` keys | `worldgen_rules_save` |
| Landmark shapes | `content/worldgen/rules.json` `landmarks.shapes`: rows of `#` (wall), `S` (stairs down), `.` (open) | `worldgen_rules_save` |

The campaign is the active lore world, else `default`.

## The registry
Each key: `{value, type, description, unit?, min?, max?}`. Types: `int`, `float`, `bool`, `string`, `color` (`#rrggbb` or `#rrggbbaa`), `int_pair`, `float_pair`, `int_list`, `string_list`. An override outside its type or limits is refused by the tools and ignored, with a warning, by the game.

Groups: `lore.` (206 keys: the history simulation, quest hooks, lore memories, world interviews), `agents.` (100), `ui.` (60), `limits.` (authoring limits, 58), `characters.` (42), `director.` (29), `worldgen.` (24), `assets.` (21), `regions.` (18), `memory.` (15), `appearance.` (14), `schedules.` (11), `canon.`, `items.` (9 each), `inventory.` (10), `clock.` (7), `dice.`, `feedback.` (6 each), `sheets.` (8: fallbacks for sheet systems that leave a value out), `tools.` (19: MCP tool page sizes and caps when the caller names none), `magic.` (10), `quests.` (4), `combat.` (1), `crafting.` (2), `work.` (5), `needs.` (1), `build.` (3), `menu.` (1), and a few more; 714 in all. `tuning_list` with a prefix shows each with its meaning.

## While the game runs
`GMTuning` holds the values in static state, so any script reads them, including tools run with `--script`. The autoload `GMTuningService` checks the campaign file every `tuning.poll_seconds` and reloads it when its contents change, then calls listeners registered with `GMTuning.connect_changed`. Code reads most values when it uses them, so a change applies at once. Managers that hold a value in a variable read it again on `changed` (GMAgents) or at start:

| Applies at the next start | Keys |
| --- | --- |
| Manager settings read at start | `checkpoints.*`, `regions.load_radius`, `regions.unload_radius`, `regions.nav_agent_radius`, `regions.door_reach`, `director.flush_seconds`, `director.poll_seconds`, `director.observation_limit`, `feedback.poll_seconds`, `canon.journal_limit`, `ui.poll_seconds`, `ui.announcement_seconds`, `input.*`, `clock.start_hour`, `clock.default_rate`, `pathfinder.cell`, `pathfinder.clearance` |
| Component defaults | `components.*`: entities made after the change |
| Generated content | `worldgen.*`: regions generated after the change; visited regions never change |

The MCP server reads its values through `tuning.current` (or `t["key"]` in the history simulation), from the project's active campaign: authoring limits, the history simulation, NPC generation, briefs, agent and Director model calls, inner life, memory recall, and asset sizes. A change applies to the next call. Tool parameters left out take their campaign defaults (`lore_generate` takes `lore.default_*`; `npc_take_control` takes `agents.gm_control_timeout`; page sizes take `tools.*`).

With the bundled values, the history simulation produces the same worlds as before, seed for seed. Changing a `lore.` key changes the worlds generated or advanced after the change; saved history never changes.

## The GM screen
F10 in a debug build. Type a key prefix and press Enter to filter; pick a value to read its meaning, default, type, and limits; type a new value and press Enter. `*` marks overrides; Reset returns the default. Values are JSON: `12`, `0.5`, `true`, `[40, 16]`, `"#ff8080"` (quotes optional for colors and text).

## Adding a value
1. Add the key to `content/tuning/defaults.json` with a description, type, and limits.
2. Read it with `GMTuning.number("group.key")` (or `integer`, `flag`, `text`, `color`, `pair`, `ints`, `strings`) in Godot, or `tuning.current("group.key")` in Python.
3. Run the tests. `test_tuning` fails when code reads an unknown key, when the registry has a key nothing reads, and when a Godot runtime script or an MCP server module gains numeric literals. After moving literals out, lower `godot_project/tests/fixtures/literal_baseline.json` by regenerating it:
   `python -c "import sys,json; sys.path[:0]=['mcp_server','mcp_server/tests']; import test_tuning as t; t.BASELINE.write_text(json.dumps(t.literal_counts(), indent=1, sort_keys=True) + '\n')"`

## Not tunable
Numbers that are not gameplay values stay in code:
- File and protocol format versions, hash and random-stream constants, bit masks, and physics layers.
- Unit conversions (1000 ms in a second, 60 minutes in an hour, 1440 in a day) and integer-math identities (halves, indices).
- Correctness guards: loop bounds against corrupt saves, filesystem timestamp granularity, WAV header sizes.
- The geometry inside procedural pictures: avatar parts, the corpse cairn, the bundled item art, and world-map symbol proportions. Their colors and sizes are tunable; the drawings themselves are art.
- Validation messages in Python authoring code that restate a limit read from tuning.
- Scales that other values are measured on: relations (-100 to 100), stability and facets (0 to 100), importance (1 to 5), event importance levels in the history simulation. Changing a scale would change the meaning of every key measured on it.
- The editor bridge port (8765), file signatures and parsers (PNG, WebP, JPEG, WAV, ZIP), the WCAG contrast formula, and the test vectors that pin Python to Godot (`advancement.vectors`, `items.vectors`).
