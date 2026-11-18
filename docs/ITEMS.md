# Items

Items come from an `items` rules module (docs/RULES_MODULES.md): tiers, base items, prefixes and suffixes, uniques, identification, and durability. Godot's `GMItems` and Python's `items.py` generate the same item from the same seed.

## An item
A plain dictionary, kept in inventories, on pickups, and in saves:

```json
{"uid": "itm_c53b6ddb", "id": "war_axe", "module": "fantasy_items", "base": "war_axe", "name": "Ember Song",
 "kind": "weapon", "slot": "main_hand", "tier": "legendary", "item_level": 10, "weight": 4.0, "value": 175, "count": 1,
 "modifiers": {"combat.attack_power": {"add": 8.8}},
 "affixes": [{"id": "searing", "type": "prefix", "effect": "fire_damage", "trigger": "on_hit", "value": 3}],
 "identified": false, "durability": {"current": 49, "max": 49}}
```

Stackable items (`stack: true`) merge by module and base, and weigh per piece. Items without a `module` (keys, tokens, older loot) are plain inventory entries; the item rules leave them alone.

## The module
| Part | Holds |
| --- | --- |
| `item_level` | Formula of `distance` (regions from the origin, the larger of x and y) and `depth` (dungeon level). Clamped 1 to 99. |
| `slots` | Equipment slots for unlayered gear: weapons, shields, jewelry, bags. |
| `body` | The body map for worn gear: regions, layers, side names, pairs, and hit locations (Worn gear, below). |
| `tiers` | `{id, name, color, quality, rarity, min_level, affixes?: [min, max], prefixes?, suffixes?, unique?, fallback?, name_format, value?}` |
| `bases` | `{id, name, kind, slot, level, weight, value, rarity, art?, durability?, modifiers?, tiers?, stack?, use?, bag?}`; a worn piece has `layer`, `covers`, `armor`, `sided?`, and `pair?` instead of `slot`. `art` is an approved `item_art` asset; its alpha channel is the item's shape (docs/INVENTORY.md). `bag: [w, h]` makes a worn bag add a grid. |
| `affixes` | `{id, type: prefix or suffix, name, effect, trigger, level, value: [low, high], kinds, slots?, group, rarity}` |
| `uniques` | `{id, name, base, level, rarity, affixes: [{effect, trigger?, value}]}` |
| `rare_names` | `{first: [...], second: {kind: [...]}}` for tiers whose `name_format` uses `{rare}` |
| `identification` | `{enabled, tiers, knowledge, check: {skill, dc or difficulty}, name_format}` |
| `durability` | `{enabled, kinds, wear_chance, loss, repair: {kit?, check?, amount}}` |

Tier names, counts, and colors belong to the theme. The bundled fantasy tiers: Common, Well-made, High quality, Mastercrafted (better bases, no affixes), Magic (one prefix and one suffix at most), Legendary (3 to 5 affixes, a generated name), Unique (authored). The street tiers: Stock, Tuned, Custom, Military, Prototype, Black market.

## Generation
1. Pick a base: level at most the item level; one named base, or the allowed kinds (default: all but consumables).
2. Pick a tier among the base's allowed tiers whose `min_level` the item level reaches.
3. A unique tier picks a unique of that base; with none, the tier's `fallback` applies.
4. `quality` scales the base's modifiers and durability.
5. Affixes: the tier's count, each from the pool that fits the base kind and slot, the item level, the free prefix or suffix slots, and an unused `group` (one per group, so no item rolls two strength bonuses).
6. The name: the tier's `name_format` with `{base}`, `{tier}`, `{prefix}`, `{suffix}`, `{rare}`, or `{unique}`.

Every choice weighs by `rarity` (default 100). The stream is xorshift32 seeded by the FNV-1a hash of a seed string. `tests/fixtures/item_vectors.json` holds shared cases; `items.vectors` regenerates it.

## Equipment
`GMInventoryComponent.equip(uid)` wears an item in its slot and takes off what was there; `unequip(slot or uid)` takes it off. A worn item becomes one permanent effect `item:<uid>` in the effects component: the base modifiers plus the identified `equipped` affixes. An `on_hit` affix deals its damage after each blow of the worn `main_hand` weapon. A broken item does nothing until repaired.

## Worn gear
Clothing and armor go on in layers, piece by piece, as in life. Each piece is its own item: a boot is one boot, a gauntlet one gauntlet. A goblin may run around in one boot, one glove, and a loincloth.

```json
"body": {"regions": [{"id": "torso", "name": "Torso", "hit": 26}, {"id": "foot", "name": "Foot", "hit": 2, "sided": true}],
         "layers": [{"id": "under"}, {"id": "clothing"}, {"id": "padding"}, {"id": "mail"}, {"id": "armor"}, {"id": "over"}],
         "sides": {"l": "left", "r": "right"}, "pairs": {"single_percent": 15},
         "hits": {"enabled": true, "types": ["physical"], "min_damage": 1}}
```

| Part | Means |
| --- | --- |
| `regions` | Body regions with a `hit` weight, the share of blows that land there. A `sided` region becomes two: `foot_l` and `foot_r`. |
| `layers` | From the skin out. Two pieces may cover one region on different layers (a shirt under mail under a cuirass under a cloak), never on the same one. |
| `sides` | What l and r are called. |
| `pairs.single_percent` | The chance a paired piece drops alone. |
| `hits` | Hit locations. With `enabled`, a blow of one of `types` strikes a region by weight: every intact piece covering it adds its `armor`, the outermost piece takes the wear, and at least `min_damage` gets through. Off, each worn piece's armor adds to the wearer's armor everywhere. |

A worn piece names its `layer`, the regions it `covers`, and its `armor` (scaled by the tier's quality). A `sided` piece covers plain region names (`hand`, `foot`) and gets a side when made; `pair: true` makes it drop as a matched pair: the same item for each side, one uid each. Each piece then wears, breaks, and goes on or off alone. Putting a piece on takes off whatever shares its layer and a region. Affix `slots` may name regions (`foot`), so boots of haste roll on boots.

Bundled fantasy pieces: loincloth, linen shirt, trousers, leather glove and boot, gambeson, chain mail, vambrace, gauntlet, pauldron, greave, sabaton, leather cap, iron helm, leather armor, plate cuirass, cloak. Street gear keeps slots.

| Where | What |
| --- | --- |
| `items.drop` (Python), `GMItems.drop` (Godot) | What a drop yields, pairs included; chests split paired loot the same way. `item_vectors.json` holds shared drops. |
| `GMInventoryComponent.worn_on(region)` | The pieces covering a region, outermost first. |
| `GMItems.absorb` | Hit locations; publishes `hit_location` {region, armor, absorbed, piece}. |

### Outfits
An inventory's `outfit` dresses a character on first appearance: `[{base, side?, chance?, tier?}]` from its system's items module. A sided piece without a side rolls each side on its own. Character templates carry an `outfit` too; the bundled raider wears whatever scraps it rolls.

## Identification
Items of the module's hidden tiers arrive unidentified: the name shows the base, and affixes do nothing. A character identifies one by:
- **Knowledge.** A sheet remembers the affixes and uniques it has identified (`known_items`). An item whose every property is known is identified on sight.
- **Skill.** A check of `identification.check`. A failed try waits until the character's rank in that skill rises.
- **Magic.** An item with the `identify` use effect (a scroll), used on the item. Always works.

With `identification.enabled` false, nothing is hidden.

## Durability
Weapons and armor of the module's `kinds` wear. Each blow is one chance (`wear_chance`, a formula of the wearer's attributes, skills, and level) to wear the weapon, and one for a worn armor piece of the target. At 0 the item is broken. Ways around it:
- **Skill.** Skills in `wear_chance` lower the chance; the bundled formula drops it 2 points per crafting rank.
- **Repair.** `repair.kit` is used up per try, then `repair.check`; success restores `repair.amount`.
- **Magic.** A `repair` use effect (a scroll) restores its value with no check. The `unbreakable` affix stops wear.

With `durability.enabled` false, nothing wears.

## Using items
`GMItems.use(node, uid, target)`: `heal` restores health, `modifier` and `tick` add a timed effect (`use.duration`, default 30 s), and `identify` and `repair` act on the target item. One of a stack is used up.

## Loot
A loot table entry may generate: `{"id": "gear", "weight": 0.35, "generate": {"kinds": ["weapon", "armor", "jewelry"]}}`. `GMLootTable.roll(entries, seed, rolls, {module, item_level, seed_text})` makes those items; plain `item` entries still work. In the open world, a loot cache is a chest: its table rolls once, when it is first opened, at the item level of its region. A fallen raider leaves a corpse holding its gear and a roll of its loot table (docs/INVENTORY.md).

## Who acts
| Who | How |
| --- | --- |
| Player | Inventory screen (I): the grids, worn items, equip or remove, identify, repair, use. A scroll asks for its target. Containers open beside the pack (E). |
| Agents | `equip`, `unequip`, `identify`, `repair`, `use_item`, `move_item`, `take`, `put` actions; `gear` in their state. |
| GM or Director | `item_give` (a given item, or one the game generates; or `take_uid`). `item_generate` previews. |

## Limits
- One `main_hand` slot drives on-hit effects; off-hand weapons do not strike.
- Left and right pieces share their art; the art is not mirrored.
- Hit locations do not yet aim: a blow lands by weight, not where the attacker struck.
- On-hit affixes strike with damage, lasting effects, and conditions (infusions; docs/CRAFTING.md).
- No vendors, prices in use, sockets, sets, or item comparison yet. `value` is stored for a future economy.
- Loot dropped in the vertical slice is still one pickup with one item.
- No migration: a changed module does not rewrite items already made.
