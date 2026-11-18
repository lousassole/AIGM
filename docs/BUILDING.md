# Building

A `construction` rules module, named in a sheet system's `modules.construction`, lists pieces built on the region grid. `heroic_fantasy` uses `survival_construction`. The GM edits it with `rules_module_save`; `enabled` switches it off. Building is 2D, like the rest of the world, but a piece is stored as data (region, center, facing, hit points). A later 3D view could draw the same records.

## Pieces
```json
"plank_wall": {"name": "Plank wall", "color": "#9a7448", "cells": [1, 1], "blocks": true, "hp": 200,
               "materials": [{"base": "plank", "count": 3}, {"base": "nails", "count": 4}], "tools": {"all": ["smith"]},
               "skill": "crafting", "seconds": "max(3, 8 - crafting)"}
```
| Part | Means |
| --- | --- |
| `cells` | [width, height] in grid cells (32 px). Facing east or west turns it. |
| `blocks` | Stops bodies; pathfinding and navigation route around it. |
| `layer` | `solid` (default) or `floor`. Floors lie under other pieces; pieces of one layer never overlap. |
| `hp` | Hit points. Damage darkens a piece; at 0 it falls (`piece_destroyed`). |
| `materials`, `tools`, `skill`, `seconds`, `check` | Building it, as a timed action (docs/TOOLS.md): the materials are consumed, tools wear, and the skill trains. |
| `door` | A door: it opens and closes, and takes locks, picks, and barricades like generated doors. |
| `container` | [columns, rows]: a crate that holds items. It is dismantled only when empty. |
| `tags` | Always-on tags actions and rest read: `bed` (`near_bed`), `workbench`. |
| `tags_lit`, `lit_color`, `uses` | A fire pit that lights and burns like a campfire. |
| `services` | Stations: `enchanting` makes an enchanting table an enchanter. |
| `salvage` | Percent of materials dismantling returns (module default 50), times the piece's remaining health. |

The 13 bundled pieces:
- **Walls:** log, plank, and stone walls; windows.
- **Openings:** plank doors, fences, and gates.
- **Furnishings:** floors, crates, beds (two cells), and workbenches (two cells).
- **Stations:** enchanting tables, which need a stylus and Arcane Dust, and stone fire pits.

## Placement
A piece snaps to the grid near the builder, within `build.reach`. It fits only where:
- the ground is open;
- no wall, water, door, object, or other piece of its layer stands;
- no one stands inside it, if it blocks.

The reason shows when it does not fit ("the ground is blocked", "something is built there", "too far").

## Actions on pieces
These are in the actions module, on target `piece`:
- **dismantle** (hammer, saw, or axe): returns salvage.
- **repair** (one of the piece's first material; 40 percent).
- **bash**: the basher's attack power, or `build.bash_damage`.

Light-fire and add-fuel actions target `object:campfire,fire_pit`; any action may name several object types. Forging a hatchet, pickaxe, or saw needs a fire and a workbench (`near: ["fire", "workbench"]`).

**Rest.** A bed within reach heals and rests better: the names `near_bed` in the rest module and in the fatigue need's `rest_rate`.

## Playing
| Default key | Does |
| --- | --- |
| G | The build list: each piece with its cost, greyed with what is missing. Place enters build mode. |
| X | Turn the piece in build mode. |
| Left button | Build where the ghost is green (a timed action; moving cancels it). |
| Right button, Escape | Leave build mode. |

F's work list shows dismantle, repair, and bash for pieces within reach.

**Agents.** Agents use action `build` {piece, x, y, facing}. Their state shows `build.can_build`. They dismantle, repair, and bash with `work` (target `piece:<id>`).

## Saves
Built pieces, their facing and hit points, and door states ride in checkpoints with the regions. Crates keep their contents like any container.

## Limits
- One floor: no upper stories or stairs yet.
- No roofs or indoors detection, so shelter does not change needs.
- NPC AI does not attack walls by itself; agents may bash.
- Windows block bodies; sight lines do not exist yet.
