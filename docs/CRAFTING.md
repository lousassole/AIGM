# Alchemy, enchanting, infusing, and stacking

A `crafting` rules module, named in a sheet system's `modules.crafting`, has three switchable parts: `alchemy`, `enchanting`, and `stacking`. `heroic_fantasy` uses `fantasy_crafting`. Every number below is a formula or a value in the module; the GM changes any of it with `rules_module_save`.

Content comes two ways, as with spells:
- **Generated.** `crafting_generate` makes ingredients and enchantment affixes. With `save`, it appends them to the system's items module. Generated entries are then ordinary content: frozen (never regenerated) and fully editable.
- **Authored.** The GM writes ingredients, potions (item bases with a `potion` block), recipes, and affixes by hand, or edits generated ones.

## No dead ends
Every crafting input must have at least `min_uses` uses (2 in `fantasy_crafting`). That way no ingredient or reagent, however rare or costly, leads to a single result. Inputs are ingredients and the enchanting reagent. A use is one of these:
- an effect the input brews, meaning one that `alchemy.shared` ingredients carry;
- a recipe the input belongs to;
- being the enchanting reagent.

Saving a crafting or items module refuses a dead end and names it. `crafting_audit` lists every input's uses. Generation keeps to the rule:
- `generate.effects_per` must start at `min_uses` or more.
- `generate.coverage` must be at least `shared`.

Every ingredient must also appear in at least `min_recipes` recipes (2 in `fantasy_crafting`; 0 turns the rule off). Saves refuse a shortfall and name the ingredient. `crafting_generate` with what=recipes fills shortfalls, and generated ingredients bring their own recipes.

`alchemy.recipe_generate` shapes generated recipes:

| Part | Means |
| --- | --- |
| `size` | [low, high] ingredients per recipe, within `alchemy.ingredients`. Each recipe joins ingredients that share an effect. |
| `skill`, `level` | The reference character: every skill at `skill`, attributes at 10. The recipe starts from that character's plain brew. |
| `magnitude`, `duration` | Reshape each effect. Names: `magnitude`, `duration` (the plain brew's). Default 1.5 times: a recipe beats improvising. |
| `value` | Name `value` (the plain brew's). |
| `name_format`, `first`, `potion_words`, `poison_words` | Names such as "Witch's Bane" and "Pilgrim's Cordial". |

Arcane Dust is the enchanting reagent and also an ingredient (Mana, Intellect). Removing an ingredient can strand another, so check `crafting_audit` after any removal.

## Ingredients
An ingredient is an item base of kind `ingredient`:
```json
{"id": "ghost_dust", "name": "Ghost Dust", "kind": "ingredient", "slot": "", "level": 3, "weight": 0.1, "value": 8, "rarity": 47,
 "tiers": ["common"], "stack": true,
 "ingredient": {"effects": [{"effect": "drain_mana", "potency": 0.8}, {"effect": "paralyze", "potency": 1.06}, {"effect": "restore_health", "potency": 1.39}],
                "source": "mineral", "biomes": ["mountain", "cave", "desert"]}}
```
Ingredients drop through loot tables (`"generate": {"kinds": ["ingredient"]}`); random gear never includes them.

`alchemy.generate` controls generation:

| Part | Means |
| --- | --- |
| `effects_per` | [low, high] effects per ingredient. |
| `coverage` | Each effect lands on at least this many ingredients, counting existing ones, so every effect can be brewed. |
| `potency` | [low, high] potency per effect. |
| `exclude`, `exclude_applies` | Effects, or effect kinds (`special`, `event`), left off ingredients. |
| `level`, `rarity`, `weight`, `value` | Ranges and a formula (names `potency`, `effects`). |
| `first`, `themes` | First words of names; `themes` picks them by the ingredient's first effect (fire: Cinder, Ember). |
| `sources` | {id, words, biomes, weight, art?}: herbs, creature parts, minerals. The second word of the name comes from here. |

## Brewing
Two or three different ingredients (`alchemy.ingredients`). An effect enters the brew when `shared` ingredients carry it. Strongest effects come first, up to `max_effects`. If the first effect is harmful, the brew is a poison.

| Part | Means |
| --- | --- |
| `station` | The service a nearby resident must offer (`""`: brew anywhere). |
| `chance` | Percent to succeed. A spoiled brew still uses the ingredients. |
| `fail_consumes` | Whether ingredients that share nothing are used up. |
| `count` | Potions per brew. |
| `magnitude`, `duration` | Per effect. Names: `potency` (the mean of the carriers), `potency_max`, `carriers`, `base_cost`, plus attributes, skills, and `level`. Only effect kinds in `lasting` take a duration. |
| `effects` | Per-effect overrides of `magnitude` and `duration`. |
| `value` | Names `effects`, `base_cost_total`, `magnitude_total`, `duration_total`. |
| `names`, `effect_names` | "Potion of {effects}" and "Poison of {effects}"; display names per effect ("Healing"). |
| `recipes` | {id, name, ingredients, effects: [{effect, magnitude, duration}], value}. Those exact ingredients always brew this result. |

Potions of the same make stack. Drinking a potion applies each effect, including heals, lasting buffs, conditions, and damage. Every brew and enchantment counts as practice for its skill (`gain.craft` in the progression module).

**Knowledge.** A character knows the first `knowledge.known` effects of every ingredient (by default, half the alchemy skill). Eating an ingredient applies a weak dose of its first effect (`eat`) and reveals `eat_reveals` unknown effects. Brewing reveals the effects that came out. The alchemy screen shows only what the player knows.

**Poisons.** A poison coats the main-hand weapon for `poison.hits` hits.

## Enchanting
At an enchanter (`station`: a resident offering `enchanting`), a character binds an effect it knows to a carried item.
- **Known effects.** Effects come from disenchanting, and from the character's spells when `known_from_spells` is true.

| Part | Means |
| --- | --- |
| `kinds` | Item kind to {trigger: [effect kinds]}. Helpful effects work while `equipped`; harmful ones strike `on_hit`. Add a kind (tools) to enchant it. |
| `max_per_item` | Enchantments per item. |
| `magic_items` | Whether looted magic items take enchantments. |
| `magnitude`, `effects` | The magnitude formula, with per-effect overrides. Names: `base_cost`, `item_level`, `value`, attributes, skills, `level`. |
| `reagent` | {base, count}: what each enchantment costs. |
| `value` | The item's new value. |
| `name_format`, `names` | "{item} of {enchantment}", applied to an item's first magic; "Embers" for fire. |
| `disenchant` | Destroy a magic item: learn its effects (`learns`) and gain `yield` reagents. |
| `generate` | Affix ladders for loot (`crafting_generate` what=affixes). Each rank has {id, name, level, scale, rarity}. The ladder covers effects that no existing affix carries. |

## Infusing
`alchemy.infuse` binds a potion's effects to gear, the way enchanting binds one effect. The potion is used up. It has its own `kinds`, `max_per_item`, `magic_items`, `magnitude` (names `potion_magnitude`, `potion_duration`, and the enchanting names), `value`, and `name_format`.
- **Both on one item.** Infusions and enchantments count separately, so one item carries both.
- **Lasting effects on hit.** A blade infused with poison strikes with it: lasting effects hold the target for `crafting.on_hit_duration` seconds.

## Stacking
With `stacking.enabled`, putting a crafted effect the item already carries makes it stronger. This works by enchanting, infusing, or fusing.

| Part | Means |
| --- | --- |
| `value` | The new magnitude. Names: `current`, `added`, `layers`. |
| `max_layers` | The most layers one effect reaches. |
| `fuse` | At `station`, a marked item's crafted effects move onto another. Effects the target already carries stack; the rest join it within the limits, and the source is destroyed. `loot` lets looted affixes move too. `value` uses names `value` and `source_value`. |

Looted affixes never stack.

## Playing
| Default key | Does |
| --- | --- |
| H | Alchemy: carried ingredients with known effects (? for unknown), picks, what they are known to share, the chance; Brew, Eat, Coat weapon. |
| N | Enchanting and infusing: carried gear with its magic and layers, known effects, carried potions; a preview of each result; Enchant, Infuse, Disenchant, Mark to fuse, Fuse marked into this. |

**Agents.** The actions are `brew`, `coat`, `enchant`, `infuse`, `disenchant`, and `fuse`; eating uses `use_item`. Their state shows `crafting`: carried ingredients and what they know of each, known enchantments, and whether a station is near.

## GM tools
| Tool | Does |
| --- | --- |
| `crafting_generate` | Preview or save generated ingredients, recipes, or affixes. |
| `brew_preview` | What ingredients brew into, for a character or a skill level. |
| `enchant_preview` | What enchanting a base with an effect, or infusing it with a brew, makes. |
| `crafting_teach` | Teach a live character enchantments and ingredient effects. |
| `crafting_audit` | Every crafting input and its uses; dead ends (fewer than `min_uses`); recipe counts against `min_recipes`. |
| `item_give` | Give any item, including a potion with exact effects (`potion` block) or a pre-enchanted item. |
| `rules_module_save` | Edit anything: formulas, recipes, ingredients, affixes. |

Brewing, enchanting, infusing, and fusing match between Python and Godot: `tests/fixtures/crafting_vectors.json`.

## Limits
- Brewing is instant. Ingredients are not yet placed in the world as harvestable plants; they come from loot, the GM, and agents.
- No item kind is named "tool" yet. A GM who adds one lists it under `kinds`.
