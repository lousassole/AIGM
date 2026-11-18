# Rules modules

A rules module is one piece of game rules, kept apart from the sheet system that uses it. The GM writes modules; a sheet system picks them by name. Two campaigns on the same system can differ by swapping one module.

## Files
`content/rules/<kind>/<module_id>.json`:

```json
{"module_id": "fantasy_items", "kind": "items", "format": 1, "name": "Fantasy items", "description": "...", ...}
```

A sheet system names the modules it uses:

```json
"modules": {"effects": "fantasy_effects", "items": "fantasy_items", "inventory": "grid_inventory", "magic": "fantasy_magic", "combat": "d20_combat", "progression": "learn_by_doing", "rest": "fantasy_rest", "crafting": "fantasy_crafting", "actions": "survival_actions", "needs": "survival_needs", "construction": "survival_construction"}
```

## Kinds
| Kind | Holds | Doc |
| --- | --- | --- |
| `effects` | The library of magic effects: what each does, to what, and its base cost. Items and spells draw on it; potions and enchanting will too. | below |
| `items` | Tiers, base items and their art, affixes, uniques, rare names, identification, durability, item level. | docs/ITEMS.md |
| `inventory` | The grid items sit on, how items turn, carry weight, bags, container sizes. | docs/INVENTORY.md |
| `magic` | The casting resource (any name), schools, spell parameters, deliveries and shapes, cost and chance formulas, concentration, spellmaking, and spells. | docs/MAGIC.md |
| `combat` | d20-style attack rolls against armor class, damage dice, criticals, advantage, proficiency, saves, and conditions. | docs/COMBAT.md |
| `progression` | Skills that rise with use (switchable). | docs/PROGRESSION.md |
| `rest` | Resting and what it restores (switchable). | docs/PROGRESSION.md |
| `crafting` | Alchemy, enchanting, infusing, and stacking (each switchable); generated ingredients and affixes. | docs/CRAFTING.md |
| `actions` | World objects and timed actions with tools: chop, mine, forage, skin, fires, doors, recipes (switchable). | docs/TOOLS.md |
| `needs` | Hunger, thirst, fatigue: rates, levels, effects, damage; food items (switchable). | docs/NEEDS.md |
| `construction` | Pieces built on the region grid: walls, doors, floors, crates, beds, stations, fire pits (switchable). | docs/BUILDING.md |

## Effects
Each effect: `{id, name, apply, target?, op?, damage_type?, describe, harmful, base_cost, school?, sign?}`.

| `apply` | Does | Fields |
| --- | --- | --- |
| `modifier` | Changes a value while it lasts | `target`: `attr.<attribute>` (the sheet) or `<component>.<field>`; `op`: `add` or `percent` |
| `tick` | Heals (or, with `sign: -1`, harms) every second | target `health` |
| `heal` | Restores health at once | target `health` |
| `damage` | Deals damage of `damage_type` at once | used by on-hit affixes and spells |
| `change` | Adds the value at once to `target`: `<component>.<field>` or `tracker.<id>` (a sheet tracker or a magic resource) | spells: drain or restore Mana |
| `event` | Nothing built in: the game publishes `magic.effect` for the GM, the Director, or a script | spells: charm, light, anything improvised |
| `condition` | Puts a `condition` of the combat module on the target for the duration (docs/COMBAT.md) | spells: hold person, cause fear |
| `special` | Code-defined: `identify`, `repair`, `unbreakable` | |

`describe` is the text a player reads; `{v}` becomes the value. Effect names are generic on purpose: no names from published games.

## Switches
Each feature of a module has its own `enabled` switch (`identification.enabled`, `durability.enabled`). A campaign turns a feature off without deleting its rules.

## Authoring
| Tool | Does |
| --- | --- |
| `rules_modules_list` | Lists modules, optionally of one kind. |
| `rules_module_get` | One module, and the systems that use it. |
| `rules_module_validate` | Checks a module without saving. |
| `rules_module_save` | Saves (gm or coding role). |

Validation checks ids, effect references, formulas, item art (approved, intact, and small enough for each system's grid), and fit with every system that uses the module: attribute targets must exist in each system, and skill names in checks and formulas must be skills of each system. `sheet_system_save` checks a system's `modules` the same way, and refuses an items module that draws on a different effects module than the system's own.

The game reads modules once at start. Restart it after saving one.

## Bundled
| Module | Used by |
| --- | --- |
| `fantasy_effects`, `fantasy_items`, `grid_inventory` | `heroic_fantasy` |
| `street_effects`, `street_items`, `street_inventory` | `neon_street` |

`gothic_nocturne` has no modules yet; its characters carry plain items.

## Limits
- Formulas follow the advancement formula rules: no `//`, `**`, or `round`.
- Special effects are fixed in code. A new special needs code in `GMItems`.
- No migration: a module change applies to items made after it. Items already made keep their stored values.
