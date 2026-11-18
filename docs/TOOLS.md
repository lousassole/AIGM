# Tools and world actions

Tools are items with a `tool` block. World objects (trees, rocks, campfires) stand in every new region. Actions are timed jobs on objects, doors, corpses, the ground, or nothing (item recipes). They need tool functions, consume materials, wear tools, yield items, change their target, and train skills. Two places hold the data: the items module (tools, materials) and an `actions` rules module, which a sheet system names in `modules.actions`. `heroic_fantasy` uses `fantasy_items` and `survival_actions`. The GM edits both with `rules_module_save`.

## Tools
```json
{"id": "hatchet", "name": "Hatchet", "kind": "tool", "slot": "main_hand", "damage_dice": "1d6", "style": "melee", "proficiency": "simple",
 "durability": 40, "tool": {"functions": ["chop", "camp"], "bonus": {"survival": 1}}}
```
| Part | Means |
| --- | --- |
| `functions` | What the tool does (chop, mine, dig, saw, smith, repair, light, camp, brew, enchant, pick_lock, skin, cut, forage, grind...). Actions name functions, not items, so any tool with the function serves. |
| `bonus` | Added to checks with these skills while the tool is usable. The best bonus counts; bonuses do not add up. |
| `slot` | `main_hand` tools are also weapons (their dice). `""` tools work from the pack. |
| `durability` | Actions wear it (`wear`). At 0 the tool is broken and does nothing until repaired. |

The items module's `tools` block holds three settings:
- `enabled` turns tools on or off.
- `carried` decides where a tool works: anywhere in the pack (true), or only in the main hand (false).
- `min_uses` sets how many uses a tool needs (2): striking, a skill bonus, or a function that an action, a formula, or `durability.repair.tool` reads. Saves refuse a tool below that, the same as dead-end ingredients and materials.

**Formula names.** `tool_<function>` is 1 while a usable tool offers the function. Any formula reads it:
- Rest heals more with `tool_camp` and `near_fire` (a lit fire within reach).
- Alchemy succeeds more often with `tool_brew`.
- Enchantments grow with `tool_enchant`.
- Repairs mend more with `tool_repair`.
- With `durability.repair.tool` (`repair`), a smith's hammer or whetstone replaces the repair kit.

The 15 bundled tools are hatchet, pickaxe, shovel, saw, smith's hammer, skinning knife, sickle, mortar and pestle, enchanter's stylus, lockpicks, tinderbox, torch, bedroll, rope, and whetstone. The materials are log, branch, plank, stone, iron ore, nails, and Arcane Dust. Every material has two or more uses.

## World objects
`objects` in the actions module:

| Part | Means |
| --- | --- |
| `name`, `color`, `size` | How it looks (a square of `size` px). |
| `uses` | Actions it takes before it is spent. |
| `becomes` | What it turns into when spent (a tree becomes a stump). Otherwise it waits `regrow_hours` and refills, or goes. |
| `regrow_hours`, `regrows_as` | Game hours until it refills, or turns into `regrows_as` (a stump becomes a tree). |
| `biomes` | {biome: [min, max]} placed in each new region of that biome (`dungeon` for dungeon levels). |
| `lit_color`, `tags_lit` | A burning object's color and tags (`fire`) while lit. |

Objects are placed once, when a region's manifest is first generated, on open ground away from roads, buildings, walls, spawns, and entrances. Regions frozen before v70 have none. Changes (uses, regrowth, fires, removed and built objects) ride in checkpoints with the regions. Regrowth follows the game clock, so it happens while nobody watches.

## Actions
```json
{"id": "chop_tree", "name": "Chop down", "target": "object:tree", "tools": {"any": ["chop"]}, "skill": "athletics", "seconds": "max(2, 9 - athletics)",
 "yields": [{"base": "log", "count": "1 + floor(athletics/3)"}, {"base": "branch", "count": "1 + floor(survival/2)"}], "wear": 1, "object": "deplete"}
```
| Part | Means |
| --- | --- |
| `target` | `object:<type>`, `door`, `corpse`, `ground`, or `""` (a recipe: no target). |
| `tools` | `all`: every function needed. `any`: one of them. |
| `consume` | `{base, count}` or `{ingredient: {sources}, count}` (any carried ingredient of those sources). |
| `near` | Tags of a lit object within reach (`fire`). |
| `seconds` | The time it takes. Names: attributes, skills, `level`, `tool_<function>`, `uses`. `work.time_scale` multiplies every duration. |
| `check` | `{skill, dc}`. A failure keeps the cost and gives nothing. |
| `yields` | `{base, count, chance?}` or `{ingredient: {sources, biome}, count}`: an ingredient of those sources, from this biome when `biome` is true. |
| `wear` | Durability each tool used loses. |
| `skill` | The skill the work trains (`gain.work` in the progression module, name `seconds`). |
| `object` | `deplete`, `remove`, `create:<type>` (on the ground), or `light:<hours>` (adds burn time). |
| `door`, `when` | `unlock`, `barricade`, `unbarricade`; on doors that are `locked`, `closed`, or `barricaded`. A barricaded door neither opens nor unlocks with a key. |
| `unless` | `lit`: not on a burning object. |

**Timing.** Moving more than `work.cancel_distance` or taking damage cancels the work. Starting another action replaces it.

**Events.** `work_started`, `work_cancelled`, `work_done` {action, target, ok, yields, tools}, `item_broken`, and `object.changed`.

The 20 bundled actions:
- **Objects:** chop trees, uproot stumps, gather branches, forage herbs (sickle helps), break rocks, and mine ore.
- **Corpses:** skin and butcher a corpse for creature parts.
- **Fire:** build a campfire, light it, and add logs.
- **Doors:** pick locks, barricade doors with planks and nails, and pry barricades off.
- **Recipes:** saw planks, forge nails and lockpicks by a fire, assemble repair kits, shape whetstones, grind minerals to Arcane Dust, and make torches.

## Playing
| Default key | Does |
| --- | --- |
| F | Work. The list holds every action within reach and every recipe, with its time. Greyed rows say what is missing ("needs a tool to chop", "needs 2 Plank", "needs a fire nearby"). Do it starts the selected row; Stop ends it; the status shows progress. |

**Agents.** Agents use action `work` {action, target}. Their state shows `work.can`, the doable actions here, and `work.working`. Results arrive as `work_done`.

## Limits
- Objects do not block movement.
- Building: docs/BUILDING.md. Needs, food, and cooking: docs/NEEDS.md.
- Regions frozen before v70 hold no objects.
- Forage yields follow ingredient `biomes`. Generated ingredients use the worldgen biome names (grassland, highlands, badlands, dungeon).
