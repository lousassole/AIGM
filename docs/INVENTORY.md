# Inventory

Characters and containers hold items on a grid, Diablo style, but at a finer grain: the bundled grid has four cells to the side of a classic inventory square. Each item's shape comes from its art, and items turn to any angle the rules allow. Carry weight is a separate, optional rule.

## The module
An `inventory` rules module (docs/RULES_MODULES.md), named by a sheet system's `modules.inventory`:

```json
{"module_id": "grid_inventory", "kind": "inventory", "format": 1, "name": "Grid inventory",
 "grid": {"width": 40, "height": 16, "cell_px": 8, "rotation": "free", "default_cells": [3, 3]},
 "weight": {"enabled": true, "capacity": "40 + STR*4", "slow": "1 - clamp((load - 0.5) * 1.2, 0, 0.6)", "stop_at": 1.0},
 "bags": {"enabled": true, "slot": "bag"},
 "containers": {"chest": [24, 12], "corpse": [32, 16]}}
```

| Part | Holds |
| --- | --- |
| `grid` | Pack size in cells; `cell_px`, the art pixels per cell (the grid's density); `rotation`: `free` (any whole degree), `right_angles`, or `none`; `default_cells`, the rectangle for items without art. |
| `weight` | `capacity`: a formula of the bearer's attributes, skills, and level. `slow`: the speed multiplier, a formula of `load` (carried weight over capacity). Past `stop_at` the bearer cannot move. With `enabled` false, weight does nothing. |
| `bags` | A worn bag (a base with `bag: [w, h]` in this slot) adds its own grid. |
| `containers` | Grid sizes for chests and corpses. |

`neon_street` uses `street_inventory`: a 36 by 14 pack, and BODY sets capacity.

## Shapes from art
Item art is an `item_art` asset: a PNG under the same governance as UI art (registered, approved by the GM, hash pinned, checked again at runtime). A base names it: `"art": "item.fantasy.longsword"`. The art's size sets the item's size: at 8 pixels per cell, a 24 by 104 longsword covers 3 by 13 cells.

The shape is the art's alpha channel. Every pixel with alpha of 128 or more marks the cells its corners fall in, after turning the art about its center and anchoring the turned art's bounding box on the grid. So the longsword's blade takes one column and only its crossguard takes three, and a ring fits under a pistol's barrel. Two items may share a bounding box; they may not share a cell.

| Where | What |
| --- | --- |
| `GMGrid` (Godot) | Shapes at any angle, cached per art, cell size, and angle; occupancy; fitting; first free spot. |
| `inventory.py` (Python) | The same shapes, unturned, for validation and the `item_shape` tool. `tests/fixtures/item_shapes.json` keeps the two in step. |
| `mcp_server/tools/make_item_art.py` | Draws the bundled art (original silhouettes) and runs it through registration and approval. |

Art that is missing, unapproved, or tampered with falls back to the `default_cells` rectangle, and GMUI reports `asset_refused`. Validation refuses art too big for a system's grid at every right angle.

## Placing
`GMInventoryComponent` in grid mode:
- `add_item` puts an item in the first place it fits: pack first, then worn bags; unturned first, then the right angles. Stacks merge. A full grid refuses the item.
- `place(uid, grid, x, y, angle)` moves an item; the module snaps the angle.
- Worn items leave the grid. Taking one off needs room for it; changing a worn item needs room for the old one.
- A bag with anything in it cannot come off.
- `item["grid"] = {in, x, y, a}` records the place; saves and checkpoints keep it.

An inventory follows its config `module`, else its sheet system's module, else the player's system's. Module `none`, or no module anywhere, keeps the plain list with `slot_capacity` and `weight_capacity` as hard limits.

## Carry weight
With weight on, capacity comes from the bearer's sheet. The effect `encumbrance` multiplies movement speed by the `slow` formula, and by 0 past `stop_at` ("Overloaded"). Space, not weight, refuses items.

## Containers
- **Chests.** The open world's loot caches are containers with a loot table, filled once, when first opened, at the item level of their region.
- **Corpses.** `GMItems.leave_corpse(dead, extra)` leaves the fallen's items, worn gear included, plus `extra` loot, in a corpse grid that grows until everything fits. A fallen raider in the open world leaves one. Corpses persist with their region.
- **Decay.** A corpse decays `inventory.corpse_decay_hours` game hours after the death, with what it still holds (0 keeps corpses). An emptied corpse goes `inventory.empty_corpse_minutes` game minutes later (0: at once). A removed corpse stays removed; one in an unloaded region is checked when the region loads.
- `GMItems.transfer(from, to, uid, place)` moves an item between any two inventories.

## On screen
| Screen | Shows |
| --- | --- |
| `inventory` (I) | Worn items, the pack grid and a worn bag's grid, the selected item, and Equip or remove, Identify, Repair, Use. |
| `container` (E beside a chest or corpse) | The pack beside the container. Drag either way, or Take all. |

The `item_grid` primitive draws a grid with items from their art at their angles.

| Control | Action |
| --- | --- |
| Mouse | Click picks an item up and selects it; click again drops it. The wheel turns it 15 degrees (1 with Shift); right click puts it back. |
| Keys and pad | Arrows move the cursor, accept picks up and drops, `rotate_item_left` and `rotate_item_right` turn, cancel puts it back. |

Green cells show where the held item fits, red where it does not. A drop on another grid view moves the item between inventories.

## Agents
Actions: `move_item` (`item`, `x`, `y`, `angle`, `in`), `take` (`from`, `item` or `all`), and `put` (`into`, `item`), with containers within 64 px. Their state shows each item's place, how full the grids are, the load and speed, and containers within reach.

## Who sets the numbers
Pack, bag, chest, and corpse sizes, rotation, and carry-weight formulas live in the inventory and items modules (`rules_module_save`). The rest is tuning (docs/TUNING.md): `inventory.*` (alpha threshold, auto-turn angles, reach), `items.corpse_*`, `ui.item_grid.*` (turn steps, colors), and `limits.*` (the sizes modules may ask for). One character's pack or one chest changes with `entity_configure` (`{"grid": [50, 20]}`), saved with it.

## Limits
- Shapes are cell-accurate, not pixel-accurate: two items' art may touch inside a shared cell edge.
- A shape turns about the art's center; free angles produce slightly larger shapes than the art.
- One bag slot in the bundled modules. A bag cannot go into another bag while it holds anything.
